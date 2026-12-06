"""
Bridges the GUI's command bar to a real Claude agent turn: shells out to the
`claude` CLI in headless mode with only the deckforge MCP tools allow-listed.
Since those tools read/write the same ~/.deckforge JSON files the rest of
this app uses, any deck mutation Claude makes is picked up on the next
GET /api/decks/{name} — no separate sync needed.

Runs as a background job rather than a single long-held HTTP request:
substantial commands (importing/building a large deck) can take well past
typical request/connection timeouts, so the frontend starts a job, polls it,
and can cancel it — instead of one fetch() sitting open for minutes.
"""

import json
import re
import shutil
import subprocess
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException

from ..schemas import ClaudeCommandIn, ClaudeCommandStartOut, ClaudeCommandStatusOut

router = APIRouter()

CLAUDE_BIN = shutil.which("claude")
MAX_BUDGET_USD = "3.00"
JOB_MAX_AGE_SECONDS = 3600  # prune completed jobs older than this on each new submit

# Appended to every prompt so the GUI can show a small image gallery of
# whatever cards Claude actually discussed, without guessing card names out
# of free text.
CARDS_MENTIONED_SUFFIX = (
    "\n\n(You are responding through the DeckForge web GUI's command bar. "
    "If this reply mentions specific Magic: the Gathering cards by name, end "
    "it with one final line in exactly this format: "
    "CARDS_MENTIONED: Name One | Name Two | Name Three -- each card's exact "
    "real name, separated by a vertical bar, nothing else on that line. Use a "
    "vertical bar and not a comma, because card names contain commas "
    "(\"Atraxa, Praetors' Voice\"). Omit the line entirely if you didn't "
    "reference any specific cards.)"
)

CARDS_MENTIONED_RE = re.compile(r"^CARDS_MENTIONED:\s*(.*)$", re.IGNORECASE)

JOBS: dict[str, dict] = {}


def _split_card_names(raw: str) -> list[str]:
    """Splits the name list off a CARDS_MENTIONED line, de-duplicated and
    order-preserving. Vertical bar is the asked-for separator because real
    card names contain commas; commas are still accepted as a fallback for
    when the model ignores that, which is only lossless for names without
    one."""
    separator = "|" if "|" in raw else ","
    names: list[str] = []
    seen: set[str] = set()
    for part in raw.split(separator):
        name = part.strip()
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    return names


def _extract_cards_mentioned(text: str) -> tuple[str, list[str]]:
    """Pulls a trailing 'CARDS_MENTIONED: ...' line off the reply, if present
    as the last line exactly -- otherwise leaves the text untouched (safer
    than truncating real content if the model doesn't follow the format)."""
    lines = text.rstrip().split("\n")
    if not lines:
        return text, []
    m = CARDS_MENTIONED_RE.match(lines[-1].strip())
    if not m:
        return text, []
    names = _split_card_names(m.group(1))
    cleaned = "\n".join(lines[:-1]).rstrip()
    return cleaned, names


def _prune_old_jobs() -> None:
    now = time.monotonic()
    stale = [
        jid
        for jid, job in JOBS.items()
        if job["status"] != "running" and now - job["started_at"] > JOB_MAX_AGE_SECONDS
    ]
    for jid in stale:
        JOBS.pop(jid, None)


def _run_job(job_id: str, args: list[str]) -> None:
    start = time.monotonic()
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        JOBS[job_id]["proc"] = proc
        stdout, stderr = proc.communicate()
    except Exception as e:
        if JOBS.get(job_id, {}).get("status") != "cancelled":
            JOBS[job_id].update(status="done", result=str(e), is_error=True)
        return

    if JOBS.get(job_id, {}).get("status") == "cancelled":
        return  # cancel already recorded the outcome; don't overwrite it

    try:
        data = json.loads(stdout)
        # `result` can be JSON null on some error subtypes; `or ""` keeps the
        # worker thread from dying and leaving the job stuck on "running".
        result_text, cards_mentioned = _extract_cards_mentioned(data.get("result") or "")
        JOBS[job_id].update(
            status="done",
            result=result_text,
            cards_mentioned=cards_mentioned,
            session_id=data.get("session_id"),
            cost_usd=data.get("total_cost_usd"),
            duration_ms=data.get("duration_ms", int((time.monotonic() - start) * 1000)),
            is_error=bool(data.get("is_error")),
        )
    except json.JSONDecodeError:
        JOBS[job_id].update(
            status="done",
            result=stderr.strip() or stdout.strip() or "Command produced no output.",
            is_error=True,
        )


@router.post("/command", response_model=ClaudeCommandStartOut, status_code=202)
def start_command(payload: ClaudeCommandIn) -> ClaudeCommandStartOut:
    if not CLAUDE_BIN:
        raise HTTPException(
            status_code=503,
            detail="`claude` CLI not found on PATH for the backend process.",
        )

    _prune_old_jobs()

    args = [
        CLAUDE_BIN,
        "-p",
        payload.prompt + CARDS_MENTIONED_SUFFIX,
        "--allowedTools",
        "mcp__deckforge__*",
        "--output-format",
        "json",
        "--permission-mode",
        "acceptEdits",
        "--max-budget-usd",
        MAX_BUDGET_USD,
    ]
    if payload.session_id:
        args += ["--resume", payload.session_id]

    job_id = uuid.uuid4().hex
    JOBS[job_id] = {"status": "running", "started_at": time.monotonic(), "proc": None}
    thread = threading.Thread(target=_run_job, args=(job_id, args), daemon=True)
    thread.start()

    return ClaudeCommandStartOut(job_id=job_id)


@router.get("/command/{job_id}", response_model=ClaudeCommandStatusOut)
def get_command_status(job_id: str) -> ClaudeCommandStatusOut:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such command job.")

    if job["status"] == "running":
        return ClaudeCommandStatusOut(
            status="running", elapsed_seconds=time.monotonic() - job["started_at"]
        )

    return ClaudeCommandStatusOut(
        status=job["status"],
        result=job.get("result"),
        cards_mentioned=job.get("cards_mentioned", []),
        session_id=job.get("session_id"),
        cost_usd=job.get("cost_usd"),
        duration_ms=job.get("duration_ms"),
        is_error=job.get("is_error", False),
    )


@router.delete("/command/{job_id}")
def cancel_command(job_id: str) -> dict:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such command job.")

    if job["status"] == "running":
        proc: subprocess.Popen | None = job.get("proc")
        if proc is not None:
            proc.kill()
        job.update(status="cancelled", result="Cancelled.", is_error=True)

    return {"cancelled": True}

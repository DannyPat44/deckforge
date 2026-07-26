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

JOBS: dict[str, dict] = {}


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
        JOBS[job_id].update(
            status="done",
            result=data.get("result", ""),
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
def start_command(payload: ClaudeCommandIn):
    if not CLAUDE_BIN:
        raise HTTPException(
            status_code=503,
            detail="`claude` CLI not found on PATH for the backend process.",
        )

    _prune_old_jobs()

    args = [
        CLAUDE_BIN,
        "-p",
        payload.prompt,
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
def get_command_status(job_id: str):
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
        session_id=job.get("session_id"),
        cost_usd=job.get("cost_usd"),
        duration_ms=job.get("duration_ms"),
        is_error=job.get("is_error", False),
    )


@router.delete("/command/{job_id}")
def cancel_command(job_id: str):
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such command job.")

    if job["status"] == "running":
        proc: subprocess.Popen | None = job.get("proc")
        if proc is not None:
            proc.kill()
        job.update(status="cancelled", result="Cancelled.", is_error=True)

    return {"cancelled": True}

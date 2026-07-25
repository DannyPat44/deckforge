"""
Bridges the GUI's command bar to a real Claude agent turn: shells out to the
`claude` CLI in headless mode with only the deckforge MCP tools allow-listed.
Since those tools read/write the same ~/.deckforge JSON files the rest of
this app uses, any deck mutation Claude makes is picked up on the next
GET /api/decks/{name} — no separate sync needed.
"""

import json
import shutil
import subprocess

from fastapi import APIRouter, HTTPException

from ..schemas import ClaudeCommandIn, ClaudeCommandOut

router = APIRouter()

CLAUDE_BIN = shutil.which("claude")
MAX_BUDGET_USD = "1.00"
SUBPROCESS_TIMEOUT_SECONDS = 120


@router.post("/command", response_model=ClaudeCommandOut)
def run_command(payload: ClaudeCommandIn):
    if not CLAUDE_BIN:
        raise HTTPException(
            status_code=503,
            detail="`claude` CLI not found on PATH for the backend process.",
        )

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

    try:
        proc = subprocess.run(
            args, capture_output=True, text=True, timeout=SUBPROCESS_TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="Command timed out.")

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return ClaudeCommandOut(
            result=proc.stderr.strip() or proc.stdout.strip() or "Command produced no output.",
            is_error=True,
        )

    return ClaudeCommandOut(
        result=data.get("result", ""),
        session_id=data.get("session_id"),
        cost_usd=data.get("total_cost_usd"),
        duration_ms=data.get("duration_ms"),
        is_error=bool(data.get("is_error")),
    )

#!/usr/bin/env bash
#
# Runs the whole DeckForge test suite.
#
#   tests/run.sh              # everything
#   tests/run.sh -m "not prefix_proof"   # skip the slow git-export proofs
#   tests/run.sh -k purchase             # anything else is passed to pytest
#
# The suite has to run under BOTH venvs. deckforge_mcp/venv has `mcp` but not
# `fastapi`; deckforge_web/backend/venv has `fastapi` but not `mcp`. Each set
# of tests importorskips what it needs, so under one interpreter alone part of
# the suite silently skips. Running both is what makes the coverage real.
#
# Neither pass touches ~/.deckforge: tests/conftest.py redirects HOME to a
# throwaway directory before importing anything from the project, and refuses
# to run if the deck box did not move with it.

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

MCP_PY="deckforge_mcp/venv/bin/python3"
WEB_PY="deckforge_web/backend/venv/bin/python3"

status=0
ran=0

run_pass() {
  local label="$1" py="$2" reqs="$3"
  shift 3
  if [[ ! -x "$py" ]]; then
    echo "SKIP $label: no interpreter at $py"
    echo "     create it per the README, then: $py -m pip install -r $reqs"
    return
  fi
  echo
  echo "=============================================================="
  echo "  $label  ($py)"
  echo "=============================================================="
  "$py" -m pytest "$@"
  local rc=$?
  ran=1
  # 5 = "no tests collected", which a -k/-m filter can legitimately cause in
  # one pass while the other pass still has work to do.
  if [[ $rc -ne 0 && $rc -ne 5 ]]; then
    status=$rc
  fi
}

run_pass "MCP server + shared modules" "$MCP_PY" "deckforge_mcp/requirements.txt" "$@"
run_pass "Web backend"                 "$WEB_PY" "deckforge_web/backend/requirements.txt" "$@"

if [[ $ran -eq 0 ]]; then
  echo
  echo "No venv found. The suite needs at least one; see the README." >&2
  exit 1
fi

echo
if [[ $status -eq 0 ]]; then
  echo "All passes green."
else
  echo "FAILURES above (exit $status)." >&2
fi
exit $status

#!/usr/bin/env bash
# Serves a fresh build against a throwaway HOME, so a test run never reads or
# writes the real deck box (DATA_DIR and CACHE_DIR both follow HOME).
set -euo pipefail

FRONTEND="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$FRONTEND/../backend"
PORT="${1:?usage: serve.sh PORT}"

npm --prefix "$FRONTEND" run --silent build >/dev/null

SANDBOX="$(mktemp -d -t deckforge-e2e)"
export HOME="$SANDBOX"
unset DECKFORGE_HOME

cd "$BACKEND"
venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PORT" &
SERVER=$!
trap 'kill "$SERVER" 2>/dev/null; rm -rf "$SANDBOX"' EXIT INT TERM
wait "$SERVER"

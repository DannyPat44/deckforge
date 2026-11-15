# DeckForge

MCP server (`deckforge_mcp/`), shared library (`deckforge_shared/`) and a
FastAPI + React web GUI (`deckforge_web/`). Each Python component has its own
venv and `requirements.txt`; the README covers setup.

Before committing: `make check` (ruff, pyright in both venvs, and the test
suite under both venvs). `tests/run.sh -m "not prefix_proof"` skips the slow
git-export proofs while iterating.

Tests never touch `~/.deckforge`: `tests/conftest.py` redirects HOME first.

# Each component has its own venv (see README); pyright runs once per venv
# so imports resolve against the packages that component really has.
MCP_PY := deckforge_mcp/venv/bin/python3
WEB_PY := deckforge_web/backend/venv/bin/python3

.PHONY: check lint types test e2e

check: lint types test e2e

lint:
	uvx ruff check .

types:
	uvx pyright --pythonpath $(MCP_PY) deckforge_mcp deckforge_shared tests
	uvx pyright --pythonpath $(WEB_PY) deckforge_web/backend deckforge_shared

test:
	bash tests/run.sh -q

# Clicks through the real GUI in Chromium against a throwaway data folder.
e2e:
	cd deckforge_web/frontend && npx playwright test

"""
Keeps the web GUI's surface honest about the MCP server's.

The two halves of DeckForge grow at different speeds. Tools land on the MCP
server because that is where Claude reaches, and the GUI catches up later --
or does not. That is a legitimate choice, but only while it is a choice: the
failure this guards against is a tool quietly existing for months with nobody
aware the GUI never grew a way to reach it.

So every MCP tool must either have a route behind it, or be named in
UI_INTENTIONALLY_OMITS with a reason. Adding a tool and forgetting both
fails this file, which forces the decision to be made rather than defaulted.

This is a bookkeeping check, not a behavioural one. It reads the source; it
does not prove any route works. The cross-writer tests in test_web_backend.py
are what prove the two sides agree on what they write.
"""

import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SERVER = REPO / "deckforge_mcp" / "server.py"
ROUTERS = REPO / "deckforge_web" / "backend" / "app" / "routers"


# Every MCP tool the GUI deliberately does not expose, and why. A reason is
# mandatory: "no route" is a decision, and an undated decision with no reason
# is indistinguishable from an oversight.
UI_INTENTIONALLY_OMITS = {
    # --- collections: MCP-only by design ---
    "collection_import_csv": "collections are managed through Claude; the GUI is a deck editor",
    "collection_get": "same",
    "collection_list": "same",
    "collection_delete": "same",
    "moxfield_fetch_collection": "same",
    # --- purchasing: MCP-only by design ---
    "purchase_list": "purchase planning is a conversation, not a form; output is a CSV and a clipboard paste",
    "purchase_plan": "same",
    "format_tcgplayer_mass_entry": "pure formatting helper, not a user-facing action",
    # --- order tracking: MCP-only by decision (2026-09-26) ---
    "order_import_tcgplayer": ("orders arrive as TCGplayer page text read through Claude; "
                               "chosen MCP-only when the feature was built"),
    "order_status": "same; the report (arrived / waiting / unmatched gains) is read in conversation",
    "order_list": "same",
    "order_delete": "same",
    "deck_tokens": "a report whose output is a CSV checklist and a TCGplayer link; chosen MCP-only (2026-09-26)",
    # --- sync ---
    "moxfield_sync": "long-running and multi-step; belongs in a conversation that can report per-deck results",
    # moxfield_fetch_deck is deliberately NOT listed. This test found that the
    # GUI could not import from a URL at all, and the answer was to build it
    # (POST /decks/import-moxfield, PUT /decks/{name}/import-moxfield) rather
    # than write down an excuse. If those routes are ever removed, this file
    # goes back to failing, which is the point.
    # --- helpers with no meaningful UI ---
    "open_web_gui": "opens the GUI itself; a button for it inside the GUI would be circular",
    "scryfall_card": "the GUI reads cards through its own cached /cards/{name} route",
    "scryfall_search": "the GUI has its own /cards/search backed by the local cache",
    "deck_context": "the GUI shows it in the Deck context panel",
    "deck_get": "the GUI has GET /decks/{name}",
    "deck_list": "the GUI has GET /decks",
}


def _mcp_tools() -> set:
    """Names of every function decorated with @mcp.tool() in server.py."""
    tree = ast.parse(SERVER.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        for dec in node.decorator_list:
            target = dec.func if isinstance(dec, ast.Call) else dec
            if isinstance(target, ast.Attribute) and target.attr == "tool":
                names.add(node.name)
    return names


def _web_routes() -> set:
    """Every "METHOD /path" the web backend registers."""
    routes = set()
    for path in ROUTERS.glob("*.py"):
        for method, route in re.findall(
            r'@router\.(get|post|put|delete)\(\s*"([^"]+)"', path.read_text(encoding="utf-8")
        ):
            routes.add(f"{method.upper()} {route}")
    return routes


def test_server_and_routers_are_readable():
    """If these paths ever move, every other test here would vacuously pass."""
    assert SERVER.is_file(), f"missing {SERVER}"
    assert ROUTERS.is_dir(), f"missing {ROUTERS}"
    assert _mcp_tools(), "found no @mcp.tool() functions -- the parser is broken, not the code"
    assert _web_routes(), "found no @router routes -- the parser is broken, not the code"


@pytest.mark.parametrize("tool", sorted(_mcp_tools()))
def test_every_mcp_tool_is_exposed_or_explicitly_omitted(tool):
    """
    The actual guard. A new MCP tool fails here until someone either gives it
    a route or writes down why the GUI does not need one.
    """
    if tool in UI_INTENTIONALLY_OMITS:
        assert UI_INTENTIONALLY_OMITS[tool].strip(), (
            f"{tool} is listed as intentionally omitted but carries no reason"
        )
        return

    # A tool is "exposed" if some route name plausibly covers it. Deliberately
    # loose: this is a prompt to think, not a naming convention to enforce.
    stem = tool.split("_")[0].rstrip("s")
    routes = " ".join(_web_routes()).lower()
    assert stem in routes, (
        f"MCP tool '{tool}' has no web route and is not in UI_INTENTIONALLY_OMITS.\n"
        f"Either add a route, or add it to that dict with a reason."
    )


def test_omission_list_has_no_stale_entries():
    """
    A tool that was deleted or renamed must not linger in the omit list, or it
    silently excuses a tool that no longer exists and hides the next one.
    """
    stale = sorted(set(UI_INTENTIONALLY_OMITS) - _mcp_tools())
    assert not stale, (
        f"UI_INTENTIONALLY_OMITS names tools that no longer exist: {stale}. "
        "Remove them."
    )


def test_deck_crud_really_is_reachable_from_the_gui():
    """
    The deck editor is the GUI's whole purpose, so these are not a matter of
    taste -- if any disappears, the GUI is broken regardless of what the omit
    list says.
    """
    routes = _web_routes()
    for required in (
        "GET /decks",
        "GET /decks/{name}",
        "POST /decks",
        "PUT /decks/{name}",
        "DELETE /decks/{name}",
    ):
        assert required in routes, f"the GUI lost a core deck route: {required}"

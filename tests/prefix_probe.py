"""
Runs one scenario against whatever DeckForge tree is handed to it, and prints
the outcome as JSON. Used by test_prefix_proof.py to run the same probe
against the code as it stood BEFORE each fix landed.

This is a subprocess rather than an import because the pre-fix trees contain
modules with the same names as the working tree's (deckforge_shared.storage
and friends), and a process boundary is the only way to keep the two from
contaminating each other.

usage: prefix_probe.py <tree_root> <scenario>
env:   HOME        -- a throwaway home, asserted to be under DF_TMPROOT
       DF_TMPROOT  -- the root every write must stay inside
       DF_FIXTURE  -- path to the cached Moxfield deck response

Every scenario calls only arguments that exist in BOTH the old and new code
where it can, so a scenario can never "fail" against the old code merely
because it was handed a keyword that version had never heard of. Where the
fix ADDED the entry point (moxfield_fetch_collection) or the argument
(csv_path), the absence itself is the finding, and it is reported as such
rather than crashing.
"""

import json
import os
import random
import sys
from pathlib import Path
from typing import Any

TREE = sys.argv[1]
SCENARIO = sys.argv[2]

# --- hard safety gate -----------------------------------------------------
home = Path(os.environ["HOME"]).resolve()
tmproot = Path(os.environ["DF_TMPROOT"]).resolve()
assert str(home).startswith(str(tmproot)), f"HOME escaped: {home}"
assert "/Users/" not in str(home) or str(home).startswith(str(tmproot))

sys.path.insert(0, TREE)

FIXTURE = json.loads(Path(os.environ["DF_FIXTURE"]).read_text())


# --- no network -----------------------------------------------------------
class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.ok = status_code < 400

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def install_stubs(payload):
    import requests

    def fake_get(url, *a, **kw):
        assert "moxfield.com" in url, f"unexpected network call: {url}"
        return FakeResponse(payload)

    def refuse(*a, **kw):
        raise AssertionError("no network in tests")

    requests.get = fake_get
    requests.post = refuse
    # Monkeypatch: every request in the probed code goes through fake_get.
    requests.sessions.Session.request = lambda self, method, url, *a, **kw: fake_get(url)  # pyright: ignore[reportAttributeAccessIssue]


from deckforge_shared import storage  # noqa: E402

decks_dir = storage.DECKS_DIR.resolve()
assert str(decks_dir).startswith(str(home)), f"DECKS_DIR escaped: {decks_dir}"
assert "/Users/dpatterson/.deckforge" not in str(decks_dir), decks_dir


def load_server(payload=None):
    install_stubs(payload if payload is not None else FIXTURE)
    sys.path.insert(0, str(Path(TREE) / "deckforge_mcp"))
    import server

    return server


def call(fn, *args, **kwargs) -> Any:
    """Calls a tool, reporting a missing entry point or argument as data."""
    if fn is None:
        return {"_absent": "tool does not exist in this tree"}
    try:
        return fn(*args, **kwargs)
    except TypeError as exc:
        return {"_absent": f"TypeError: {exc}"}


def own(name):
    return "own:" + name.lower()  # storage lowercases tags on save


def board_names(board):
    return [e["card"]["name"] for e in (FIXTURE.get(board) or {}).values()]


def entries(deck):
    return list(deck.get("main") or []) + list(deck.get("side") or [])


def read_deck(name):
    path = storage._deck_path(name)
    return json.loads(path.read_text()) if path.exists() else None


COMMANDER_DECK = {
    "name": "Greed",
    "commander": "Smaug the Magnificent",
    "main": [{"name": "Smaug the Magnificent", "qty": 1, "tags": ["commander"]}]
    + [{"name": f"Filler Card {i}", "qty": 1} for i in range(99)],
    "side": [],
    "theme": "",
}

out = {}

# ==========================================================================
if SCENARIO == "export_commander":
    # 9c9e791: does the Moxfield export emit a Commander section?
    server = load_server()
    storage._save_deck_raw("Greed", COMMANDER_DECK)
    text = call(getattr(server, "deck_export_arena", None), "Greed")
    out["text_head"] = text[:120] if isinstance(text, str) else text
    out["has_commander_section"] = isinstance(text, str) and text.startswith("Commander\n")
    if isinstance(text, str):
        deck_lines = [
            line for line in text.splitlines()
            if line and line[0].isdigit() and "Commander" not in line
        ]
        block = text.split("Deck\n", 1)[-1]
        out["deck_block_qty"] = sum(
            int(line.split()[0]) for line in block.splitlines()
            if line.strip() and line.split()[0].isdigit()
        )

elif SCENARIO == "deck_save_omits_commander":
    # 5b0077b: does a tags-only deck_save keep a web-set commander?
    server = load_server()
    storage._save_deck_raw("Baral", {
        "name": "Baral", "main": [{"name": "Island", "qty": 30}], "side": [],
        "theme": "webtheme", "commander": "Baral, Chief of Compliance",
    })
    call(server.deck_save, "Baral", [{"name": "Island", "qty": 30, "tags": ["land"]}])
    saved = read_deck("Baral")
    out["commander"] = saved.get("commander")
    out["theme"] = saved.get("theme")

elif SCENARIO == "mox_commander":
    # f1b0850: is the commanders board imported?
    server = load_server()
    result = call(server.moxfield_fetch_deck, "CqATqMS440GHm68mz0pGqw")
    out["main_count"] = result.get("main_count")
    out["commander"] = result.get("commander", "<no such key>")
    out["names_include_commander"] = "Smaug the Magnificent" in {
        c["name"] for c in result.get("main", [])
    }

elif SCENARIO == "csv_path":
    # ff426bc: is there a csv_path argument, and is a BOM handled?
    server = load_server()
    csv_file = Path(os.environ["HOME"]) / "coll.csv"
    csv_file.write_text("Count,Name,Edition,Foil\n4,Lightning Bolt,m11,\n3,Ponder,lrw,\n")
    out["csv_path"] = call(server.collection_import_csv, csv_path=str(csv_file),
                           collection_name="m")
    bom = "﻿Count,Name,Edition,Foil\n4,Lightning Bolt,m11,\n3,Ponder,lrw,\n"
    out["bom_text"] = call(server.collection_import_csv, csv_text=bom, collection_name="m2")

elif SCENARIO == "mox_collection":
    # 206accc: does the paginated collection fetch exist at all?
    server = load_server()
    out["tool_present"] = hasattr(server, "moxfield_fetch_collection")
    out["page_size_constant"] = getattr(server, "MOXFIELD_COLLECTION_PAGE_SIZE", None)

elif SCENARIO == "assembled_omitted":
    # 2faef17: does an omitting deck_save keep the assembled flag?
    server = load_server()
    storage._save_deck_raw("Nelly", {
        "name": "Nelly", "main": [{"name": "Sol Ring", "qty": 1}], "side": [],
        "theme": "aggro", "assembled": True,
    })
    call(server.deck_save, "Nelly", [{"name": "Sol Ring", "qty": 1}])
    out["assembled"] = read_deck("Nelly").get("assembled")
    out["theme"] = read_deck("Nelly").get("theme")

elif SCENARIO == "purchase_assembled":
    # 2faef17: is a card sleeved in another built deck counted as free?
    server = load_server()
    storage._save_deck_raw("Built", {
        "name": "Built", "main": [{"name": "Rogue's Passage", "qty": 1}], "side": [],
        "theme": "", "assembled": True,
    })
    storage._save_deck_raw("Plan", {
        "name": "Plan", "main": [{"name": "Rogue's Passage", "qty": 1}], "side": [],
        "theme": "",
    })
    storage._save_collection([{"name": "Rogue's Passage", "qty": 1}], "default")
    result = call(server.purchase_list, "Plan", include_prices=False)
    out["missing_count"] = result.get("missing_count")
    out["committed_elsewhere"] = result.get("committed_elsewhere", "<no such key>")

elif SCENARIO == "reimport_tags":
    # e686eba: does a re-import keep theme, assembled and per-card tags,
    # matched by NAME across a reordered mainboard?
    payload = json.loads(json.dumps(FIXTURE))
    items = list(payload["mainboard"].items())
    random.Random(1234).shuffle(items)
    payload["mainboard"] = dict(items)
    server = load_server(payload)

    commanders, main, side = board_names("commanders"), board_names("mainboard"), board_names("sideboard")
    storage._save_deck_raw("Greed", {
        "name": "Greed",
        "main": [{"name": n, "qty": 1, "tags": [own(n)]} for n in commanders + main],
        "side": [{"name": n, "qty": 1, "tags": [own(n)]} for n in side],
        "theme": "aristocrats treasure",
        "commander": commanders[0],
        "assembled": True,
    })
    result = call(server.moxfield_fetch_deck, "CqATqMS440GHm68mz0pGqw", save_as="Greed")
    saved = read_deck("Greed")
    cards = entries(saved)
    out["theme"] = saved.get("theme")
    out["assembled"] = saved.get("assembled")
    out["total_cards"] = len(cards)
    out["cards_with_own_tag"] = sum(1 for c in cards if own(c["name"]) in (c.get("tags") or []))
    out["cards_wearing_another_cards_tag"] = sum(
        1 for c in cards
        if [t for t in (c.get("tags") or []) if t.startswith("own:")]
        not in ([], [own(c["name"])])
    )
    out["report_keys_present"] = sorted(
        k for k in ("tagged_cards_preserved", "tagged_cards_dropped", "new_cards_untagged")
        if k in result
    )

elif SCENARIO == "plan_shape":
    # 1d328b6: does purchase_plan write a friend CSV and use the clipboard?
    server = load_server()
    storage._save_deck_raw("Plan", {
        "name": "Plan", "main": [{"name": "Sol Ring", "qty": 1}], "side": [], "theme": "",
    })
    storage._save_collection([{"name": "Sol Ring", "qty": 1}], "friend_chad")
    result = call(server.purchase_plan, "Plan", friend_collection="friend_chad",
                  include_prices=False)
    out["keys"] = sorted(result) if isinstance(result, dict) else result
    out["from_friend"] = result.get("from_friend") if isinstance(result, dict) else None

elif SCENARIO == "share_url":
    # 5f035b7: is there a product-id link and a non-ASCII warning?
    server = load_server()
    out["has_tcgplayer_share_url"] = hasattr(server, "_tcgplayer_share_url")
    out["has_non_ascii_names"] = hasattr(server, "_non_ascii_names")

elif SCENARIO == "sideboard_default":
    # 113f413: is the sideboard priced in by default?
    server = load_server()
    storage._save_deck_raw("Plan", {
        "name": "Plan", "main": [{"name": "Sol Ring", "qty": 1}],
        "side": [{"name": "Black Lotus", "qty": 1}], "theme": "",
    })
    result = call(server.purchase_list, "Plan", include_prices=False)
    out["missing_names"] = sorted(m["name"] for m in result.get("missing", []))
    import inspect

    params = inspect.signature(server.purchase_list).parameters
    out["has_include_sideboard"] = "include_sideboard" in params
    out["include_sideboard_default"] = (
        params["include_sideboard"].default if "include_sideboard" in params else None
    )

else:
    raise SystemExit(f"unknown scenario {SCENARIO}")

print(json.dumps(out, default=str))

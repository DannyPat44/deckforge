"""
Moxfield's unofficial api2, shared by the MCP server and the web backend.

This lived in deckforge_mcp/server.py, which meant the web backend could not
reach Moxfield at all without importing the whole MCP server -- so the GUI
could only import a deck as pasted text, never from a URL. It sits here for
the same reason storage.py and decklist_text.py do: both writers have to
agree, and the way they stop agreeing is by keeping their own copy.

Nothing here writes to disk or knows what a saved deck looks like. Callers
own persistence; this module owns talking to Moxfield and reading its shapes.
"""

import requests

from .decklist_text import _normalize_commander
from .scryfall_common import REQUEST_HEADERS

MOXFIELD_API_BASE = "https://api2.moxfield.com"
MOXFIELD_DECK_TIMEOUT = 15


def _moxfield_id_from(url_or_id: str) -> str:
    """The id at the end of a Moxfield URL, or a bare id handed back as-is."""
    return (
        str(url_or_id or "").strip().rstrip("/").split("?")[0].split("#")[0].split("/")[-1]
    )


def _fetch_moxfield_deck(deck_id: str, session: requests.Session | None = None,
                         timeout: float = MOXFIELD_DECK_TIMEOUT) -> dict:
    """One GET of one deck. Raises for any non-2xx, and never retries: the
    API is unofficial, and a retry loop against someone else's service is how
    a personal tool turns into a problem for them."""
    getter = session.get if session is not None else requests.get
    res = getter(
        f"{MOXFIELD_API_BASE}/v2/decks/all/{deck_id}",
        timeout=timeout,
        headers=REQUEST_HEADERS,
    )
    res.raise_for_status()
    return res.json()


def _moxfield_deck_result(data: dict, deck_id: str = "") -> dict:
    """
    Turns an api2 deck payload into the {"name", "main", "side", "commander",
    counts, "moxfield_id"} shape both moxfield_fetch_deck and moxfield_sync
    hand around. Pure: it reads the payload and writes nothing.
    """

    def to_list(board: dict | None, tags: list[str] | None = None) -> list[dict]:
        out = []
        for entry in (board or {}).values():
            card = entry.get("card", {})
            item = {"name": card.get("name"), "qty": entry.get("quantity", 1)}
            if tags:
                # Only tagged entries carry a "tags" key, so an ordinary card
                # keeps the {name, qty} shape the rest of the repo already
                # reads with .get("tags") or [].
                item["tags"] = list(tags)
            out.append(item)
        return out

    def key(card: dict) -> str:
        return str(card.get("name") or "").strip().casefold()

    # The export (_commander_names) falls back to the mainboard entry tagged
    # "commander" when the field is missing, and asserts it appears once.
    commanders = to_list(data.get("commanders"), tags=["commander"])
    commander_keys = {key(c) for c in commanders if key(c)}

    main = to_list(data.get("mainboard"))
    if commander_keys:
        # Moxfield keeps the boards separate, so this should never fire --
        # but if a commander did also sit in the mainboard, emitting it twice
        # would give a 101-card deck that Moxfield refuses to re-import.
        main = [c for c in main if key(c) not in commander_keys]
    main = commanders + main

    side = to_list(data.get("sideboard"))
    side_keys = {key(c) for c in side}
    for companion in to_list(data.get("companions")):
        if key(companion) not in side_keys:
            side_keys.add(key(companion))
            side.append(companion)

    commander = _normalize_commander([c["name"] for c in commanders if c.get("name")])
    return {
        "name": data.get("name", "Moxfield Import"),
        "main": main,
        "side": side,
        "commander": commander,
        "main_count": sum(c["qty"] for c in main),
        "side_count": sum(c["qty"] for c in side),
        "commander_count": len(commanders),
        # publicId is the id a share link carries and the one the deck search
        # lists, so it is the id a sync can match on. Falling back to the id
        # asked for keeps a payload that omits it from being unlinkable.
        "moxfield_id": str(data.get("publicId") or deck_id or "").strip(),
    }


def _deck_from_moxfield_result(result: dict, name: str) -> dict:
    """The saved-deck dict for an imported Moxfield deck, in the key order the
    deck files already use: main, side, theme, name, then commander."""
    deck = {"main": result["main"], "side": result["side"], "theme": "", "name": name}
    if result.get("commander") is not None:
        # A deck with no commanders board gets no such field, keeping the
        # shape of every non-Commander deck exactly as it was.
        deck["commander"] = result["commander"]
    return deck

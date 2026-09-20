"""
Shared deck/collection JSON storage, used by both the MCP server
(deckforge_mcp/server.py) and the web backend (deckforge_web/backend).
Keeping this in one place means both always agree on file locations
and filename sanitizing, so a deck saved from one is visible to the other --
and, for a deck being re-imported over, on what a re-import KEEPS.
"""

import json
import re
from pathlib import Path

from deckforge_shared.decklist_text import _primary_face

DATA_DIR = Path.home() / ".deckforge"
DECKS_DIR = DATA_DIR / "decks"
COLLECTIONS_DIR = DATA_DIR / "collections"
DEFAULT_COLLECTION = "default"

DECKS_DIR.mkdir(parents=True, exist_ok=True)
COLLECTIONS_DIR.mkdir(parents=True, exist_ok=True)


def _deck_path(name: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_\-]+", "_", name.strip())
    return DECKS_DIR / f"{safe}.json"


def _load_deck_raw(name: str) -> dict:
    path = _deck_path(name)
    if not path.exists():
        raise FileNotFoundError(f"No deck named '{name}'. Use deck_list() to see saved decks.")
    return json.loads(path.read_text())


def _save_deck_raw(name: str, deck: dict) -> None:
    deck.setdefault("name", name)
    _deck_path(name).write_text(json.dumps(deck, indent=2))


def _card_key(name) -> str:
    """
    The key a card is matched by when one list of cards is lined up against
    another: front face only (for split/MDFC cards), lowercased. The same
    key purchase_list and the assembled-deck accounting already match on, so
    a card is one card everywhere and "Treasure Map" finds
    "Treasure Map // Treasure Cove".
    """
    return _primary_face(str(name or "")).strip().lower()


def _tagged_cards(deck: dict) -> dict:
    """
    {card key: {"name", "tags"}} for every tagged card in a saved deck,
    across both boards. Two entries for the same card (a split between
    boards) have their tags unioned rather than one silently winning.
    """
    out = {}
    for c in list(deck.get("main") or []) + list(deck.get("side") or []):
        key = _card_key(c.get("name"))
        tags = [str(t) for t in (c.get("tags") or []) if str(t).strip()]
        if not key or not tags:
            continue
        info = out.setdefault(key, {"name": str(c.get("name") or ""), "tags": []})
        for t in tags:
            if t not in info["tags"]:
                info["tags"].append(t)
    return out


def carry_forward_on_import(existing: dict, deck: dict) -> dict:
    """
    Carries a saved deck's hand-made metadata onto a freshly imported deck,
    modifying `deck` in place, and returns a report of what moved.

    An import rebuilds a deck from a source that knows nothing about the
    work done here: the theme, the per-card tags, whether the deck is
    physically assembled. Re-importing to pick up changes made on Moxfield
    is the ordinary way to refresh a deck, so without this that work is
    destroyed on every refresh, silently and with a success message.

    Tags are matched by CARD NAME (_card_key), never by list position.
    Moxfield returns cards in its own order, so an index-based match would
    scatter one card's tags onto another -- a deck where Sol Ring reads
    "wincon" is worse than a deck with no tags at all. A card still in the
    deck keeps its tags, a card that left the deck loses them, and a card
    that just arrived comes in untagged. Tags the import supplies itself
    (moxfield_fetch_deck tags its commander) are kept and merged with the
    saved ones, so neither side is dropped.

    theme, commander and assembled follow deck_save's rule that what the
    caller doesn't supply is KEPT, not blanked: each is carried over only
    where the imported deck doesn't already give one. An import that knows
    the commander therefore wins, and one that doesn't keeps the saved one.

    The counts describe what the re-import did to the deck that was already
    there. A first-time import has no such deck, so they are all zero and
    overwrote_existing_deck is False.
    """
    report = {
        "overwrote_existing_deck": bool(existing),
        "tagged_cards_preserved": 0,
        "tagged_cards_dropped": 0,
        "dropped_tagged_cards": [],
        "new_cards_untagged": 0,
    }
    if not existing:
        return report

    if not deck.get("theme"):
        deck["theme"] = existing.get("theme", "")
    if deck.get("commander") is None and existing.get("commander") is not None:
        deck["commander"] = existing["commander"]
    if "assembled" not in deck and existing.get("assembled"):
        # True is the only value stored; absence is how "not assembled" is
        # spelled, matching deck_save.
        deck["assembled"] = existing["assembled"]

    saved = _tagged_cards(existing)
    existing_keys = {
        _card_key(c.get("name"))
        for c in list(existing.get("main") or []) + list(existing.get("side") or [])
    }
    matched = set()
    for c in list(deck.get("main") or []) + list(deck.get("side") or []):
        key = _card_key(c.get("name"))
        carried = saved[key]["tags"] if key in saved else []
        if carried:
            matched.add(key)
            tags = [str(t) for t in (c.get("tags") or [])]
            for t in carried:
                if t not in tags:
                    tags.append(t)
            c["tags"] = tags
            report["tagged_cards_preserved"] += 1
        if key and key not in existing_keys and not (c.get("tags") or []):
            report["new_cards_untagged"] += 1

    dropped = sorted(info["name"] for key, info in saved.items() if key not in matched)
    report["tagged_cards_dropped"] = len(dropped)
    report["dropped_tagged_cards"] = dropped
    return report


def _collection_path(collection_name: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_\-]+", "_", collection_name.strip()) or DEFAULT_COLLECTION
    return COLLECTIONS_DIR / f"{safe}.json"


def _load_collection(collection_name: str = DEFAULT_COLLECTION) -> list:
    path = _collection_path(collection_name)
    if not path.exists():
        return []
    return json.loads(path.read_text())


def _save_collection(entries: list, collection_name: str = DEFAULT_COLLECTION) -> None:
    _collection_path(collection_name).write_text(json.dumps(entries, indent=2))

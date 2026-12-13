"""
Shared deck/collection JSON storage, used by both the MCP server
(deckforge_mcp/server.py) and the web backend (deckforge_web/backend).
Keeping this in one place means both always agree on file locations
and filename sanitizing, so a deck saved from one is visible to the other --
and, for a deck being re-imported over, on what a re-import KEEPS.
"""

import hashlib
import json
import re
from dataclasses import dataclass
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


def deck_revision(name: str) -> str | None:
    """Identifies a saved deck's exact contents, to spot a save based on an older copy."""
    path = _deck_path(name)
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.exists() else None


def _save_deck_raw(name: str, deck: dict) -> None:
    """
    Writes a deck. "swaps" is kept from the saved copy unless the deck brings
    its own, so imports and card edits that don't know about it can't drop it.
    """
    deck.setdefault("name", name)
    if "swaps" not in deck and _deck_path(name).exists():
        saved = _load_deck_raw(name).get("swaps")
        if saved:
            deck["swaps"] = saved
    elif not deck.get("swaps"):
        deck.pop("swaps", None)
    for board in ("main", "side"):
        for card in deck.get(board) or []:
            if "tags" in card:
                card["tags"] = _normalize_tags(card["tags"])
    _deck_path(name).write_text(json.dumps(deck, indent=2))


def _normalize_tags(tags: list | None) -> list[str]:
    """Lowercase and trim each tag, dropping blanks and repeats, keeping first-seen order."""
    out: list[str] = []
    for tag in tags or []:
        clean = str(tag).strip().lower()
        if clean and clean not in out:
            out.append(clean)
    return out


def _card_key(name: object) -> str:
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
    are kept and merged with the saved ones, so neither side is dropped.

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


@dataclass(frozen=True)
class OwnedPrinting:
    scryfall_id: str
    foil: bool  # every owned copy of this printing is foil


def owned_printings(entries: list) -> dict[str, OwnedPrinting]:
    """
    {card key: the printing to show for it}: the one with the most copies,
    or the first listed on a tie.
    """
    out = {}
    for entry in entries:
        copies: dict[str, int] = {}
        nonfoil = set()
        for p in entry.get("printings") or []:
            scryfall_id = p.get("scryfall_id")
            if not scryfall_id or p.get("is_token"):
                continue
            copies[scryfall_id] = copies.get(scryfall_id, 0) + p.get("qty", 1)
            if not p.get("foil"):
                nonfoil.add(scryfall_id)
        if copies:
            best = max(copies, key=lambda i: copies[i])
            out[_card_key(entry.get("name"))] = OwnedPrinting(best, best not in nonfoil)
    return out


def _save_collection(entries: list, collection_name: str = DEFAULT_COLLECTION) -> None:
    _collection_path(collection_name).write_text(json.dumps(entries, indent=2))


# ---------------------------------------------------------------------
# Moxfield links: the stable key a sync matches on
# ---------------------------------------------------------------------
# A local deck stores only what a deck IS (name, cards, theme, commander,
# assembled) -- nothing that says which Moxfield deck it came from. Name is
# not a usable key for a sync: Moxfield has 'You sure about that? ' where
# this box has 'You Sure about that?', and either side can be renamed at any
# time. So the Moxfield publicId is recorded here, once, at import.
#
# It lives in a side index rather than inside the deck's own JSON on purpose:
#
#   * the deck file's shape is a contract several things read back
#     (deck_export_arena/_commander_names, the web GUI's DeckOut, the tests'
#     saved-key-shape check), and an unexpected key in it is a change to that
#     contract for a value none of them want;
#   * the web GUI's deck save rebuilds the deck dict from the fields it knows
#     and writes it back, so an id kept INSIDE the deck would be silently
#     dropped the first time someone edited that deck in the browser. The
#     index is keyed by the deck's FILE, which every writer goes through
#     unchanged.
#
# Losing this file is not a disaster: a sync falls back to matching by
# normalized name once and re-links what it finds.
LINKS_PATH = DATA_DIR / "moxfield_links.json"


def _empty_links() -> dict:
    return {"decks": {}, "collections": {}}


def _load_links() -> dict:
    """The whole link index. A missing or corrupt file reads as empty."""
    try:
        raw = json.loads(LINKS_PATH.read_text())
    except (OSError, ValueError):
        return _empty_links()
    if not isinstance(raw, dict):
        return _empty_links()
    links = _empty_links()
    for section in ("decks", "collections"):
        value = raw.get(section)
        if isinstance(value, dict):
            links[section] = {
                str(k): dict(v) for k, v in value.items() if isinstance(v, dict)
            }
    return links


def _save_links(links: dict) -> None:
    # Written via a temp file and replaced, so an interrupted write can't
    # leave a half-written index that reads as "nothing is linked" and sends
    # the next sync back to matching decks by name.
    tmp = LINKS_PATH.with_name(LINKS_PATH.name + ".tmp")
    tmp.write_text(json.dumps(links, indent=2, sort_keys=True))
    tmp.replace(LINKS_PATH)


def _deck_key(name: str) -> str:
    """The index key for a deck: its file stem, so the same sanitizing that
    decides which file a name reads decides which link it carries."""
    return _deck_path(name).stem


def _collection_key(collection_name: str) -> str:
    return _collection_path(collection_name).stem


def deck_links() -> dict:
    """{deck file stem: {"moxfield_id": ..., ...}} for every linked deck."""
    return _load_links()["decks"]


def deck_moxfield_id(name: str) -> str | None:
    """The Moxfield publicId recorded for a saved deck, or None."""
    entry = _load_links()["decks"].get(_deck_key(name)) or {}
    value = entry.get("moxfield_id")
    return str(value) if value else None


def set_deck_moxfield_id(name: str, moxfield_id: str, **extra) -> None:
    """Records which Moxfield deck a saved deck came from."""
    moxfield_id = str(moxfield_id or "").strip()
    if not moxfield_id:
        return
    links = _load_links()
    entry = dict(links["decks"].get(_deck_key(name)) or {})
    entry["moxfield_id"] = moxfield_id
    entry["deck_name"] = name
    entry.update({k: v for k, v in extra.items() if v is not None})
    links["decks"][_deck_key(name)] = entry
    _save_links(links)


def forget_deck_link(name: str) -> bool:
    """Drops a deck's link (it was deleted). True if there was one."""
    links = _load_links()
    if links["decks"].pop(_deck_key(name), None) is None:
        return False
    _save_links(links)
    return True


def collection_links() -> dict:
    """{collection file stem: {"source": ..., "moxfield_id": ...}}."""
    return _load_links()["collections"]


def collection_source(collection_name: str) -> dict | None:
    """Where a stored collection was fetched from, or None if it was
    imported from a CSV (or stored before sources were recorded) and so
    cannot be re-pulled without being told the link."""
    entry = _load_links()["collections"].get(_collection_key(collection_name))
    return dict(entry) if entry else None


def set_collection_source(collection_name: str, source: str, moxfield_id: str | None = None) -> None:
    links = _load_links()
    entry = {"source": str(source), "collection_name": collection_name}
    if moxfield_id:
        entry["moxfield_id"] = str(moxfield_id)
    links["collections"][_collection_key(collection_name)] = entry
    _save_links(links)


def forget_collection_link(collection_name: str) -> bool:
    links = _load_links()
    if links["collections"].pop(_collection_key(collection_name), None) is None:
        return False
    _save_links(links)
    return True


def rename_deck(old_name: str, new_name: str) -> dict:
    """
    Renames a saved deck, carrying its Moxfield link to the new file.

    The deck's stored "name" is what the rest of the repo reads, and its file
    name is derived from that, so a rename is a write of the deck under the
    new name plus removal of the file it used to live in -- and only that
    file, only when it really is a different file. On a case-insensitive
    filesystem 'You Sure about that?' and 'You sure about that?' sanitize to
    the same file, so writing the new one has already rewritten the old one;
    unlinking then would delete the deck that was just saved. samefile() is
    what tells those two cases apart.
    """
    old_path = _deck_path(old_name)
    new_path = _deck_path(new_name)
    deck = _load_deck_raw(old_name)
    deck["name"] = new_name
    _save_deck_raw(new_name, deck)

    same_file = False
    if old_path.exists() and new_path.exists():
        try:
            same_file = old_path.samefile(new_path)
        except OSError:
            same_file = False

    removed_old_file = False
    if same_file:
        if old_path.name != new_path.name:
            # Same file, different spelling: a case-insensitive filesystem.
            # Renaming through a temporary name is what actually makes the
            # file on disk take the new capitalisation, so the link index
            # (keyed by file stem) and the file agree afterwards.
            staging = old_path.with_name(old_path.name + ".renaming")
            old_path.rename(staging)
            staging.rename(new_path)
    elif old_path.exists():
        old_path.unlink()
        removed_old_file = True

    links = _load_links()
    entry = links["decks"].pop(_deck_key(old_name), None)
    if entry is not None:
        entry = dict(entry)
        entry["deck_name"] = new_name
        links["decks"][_deck_key(new_name)] = entry
        _save_links(links)

    return {
        "from": old_name,
        "to": new_name,
        "old_path": str(old_path),
        "new_path": str(new_path),
        "removed_old_file": removed_old_file,
        "same_file": same_file,
    }

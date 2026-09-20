"""
DeckForge MCP Server
---------------------
Exposes Magic: the Gathering deck-building tools to Claude via MCP:
  - Scryfall card search / lookup
  - Moxfield deck import (live API, or pasted text export)
  - Arena / MTGO text import + export
  - Local deck storage (JSON files under ~/.deckforge)
  - Collection import (Moxfield CSV export) + purchase-list diffing

Design principle: this server only handles DATA ACCESS AND STORAGE.
Reasoning tasks (translating natural language into a Scryfall query,
tagging cards by theme, deciding what to import) are left to Claude,
which calls these tools as building blocks.
"""

import csv
import io
import json
import subprocess
import urllib.parse
import sys
import time
from pathlib import Path
from typing import Optional, Union

import requests
from mcp.server.fastmcp import FastMCP

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from deckforge_shared.storage import (
    DATA_DIR,
    DECKS_DIR,
    COLLECTIONS_DIR,
    DEFAULT_COLLECTION,
    _deck_path,
    _load_deck_raw,
    _save_deck_raw,
    _collection_path,
    _load_collection,
    _save_collection,
    carry_forward_on_import,
)
from deckforge_shared.scryfall_common import SCRYFALL_BASE, REQUEST_HEADERS, _simplify_card
from deckforge_shared.decklist_text import parse_decklist_text, deck_to_arena_text, _primary_face

mcp = FastMCP("deckforge")


# ---------------------------------------------------------------------
# Scryfall
# ---------------------------------------------------------------------
@mcp.tool()
def scryfall_search(query: str, max_results: int = 20) -> dict:
    """
    Search Scryfall using Scryfall's query syntax (e.g. "c:g t:creature cmc<=3 pow>=4").
    Translating a natural-language request into this syntax is the caller's job.
    Returns up to max_results simplified card objects (name, mana cost, oracle text,
    type, price, image URL, etc).
    """
    res = requests.get(f"{SCRYFALL_BASE}/cards/search", params={"q": query}, headers=REQUEST_HEADERS)
    if res.status_code == 404:
        return {"count": 0, "cards": []}
    res.raise_for_status()
    data = res.json()
    cards = [_simplify_card(c) for c in data.get("data", [])[:max_results]]
    return {"count": data.get("total_cards", len(cards)), "cards": cards}


@mcp.tool()
def scryfall_card(name: str) -> dict:
    """Look up a single card by (fuzzy) name and return full detail including oracle text, price, and image URL."""
    res = requests.get(f"{SCRYFALL_BASE}/cards/named", params={"fuzzy": name}, headers=REQUEST_HEADERS)
    if res.status_code == 404:
        return {"error": f"No card found matching '{name}'."}
    res.raise_for_status()
    return _simplify_card(res.json())


def _scryfall_collection(names: list) -> dict:
    """Batched lookup of many cards by exact name. Returns {lowercase_name: simplified_card}."""
    out = {}
    unique = list({n for n in names if n})
    for i in range(0, len(unique), 75):
        batch = unique[i : i + 75]
        res = requests.post(
            f"{SCRYFALL_BASE}/cards/collection",
            json={"identifiers": [{"name": n} for n in batch]},
            headers=REQUEST_HEADERS,
        )
        if res.ok:
            for c in res.json().get("data", []):
                out[c["name"].lower()] = _simplify_card(c)
    return out


# ---------------------------------------------------------------------
# Deck imports
# ---------------------------------------------------------------------
def _carry_forward_onto_import(save_as: str, deck: dict) -> dict:
    """
    Carries the deck already saved under save_as -- if there is one -- onto
    a freshly imported deck, and returns the report the import tool hands
    back to the caller.

    Every import path goes through this. An import builds its deck dict from
    scratch out of an external source, so without it, re-importing a deck to
    pick up changes made on Moxfield wipes the theme, every per-card tag and
    the assembled flag, and reports success. See carry_forward_on_import.
    """
    try:
        existing = _load_deck_raw(save_as)
    except FileNotFoundError:
        existing = {}
    return carry_forward_on_import(existing, deck)


# ---------------------------------------------------------------------
# Moxfield
# ---------------------------------------------------------------------
@mcp.tool()
def moxfield_fetch_deck(url_or_id: str, save_as: Optional[str] = None) -> dict:
    """
    Fetches a public deck directly from Moxfield's API by URL or deck ID.

    Moxfield keeps a Commander deck's commander in its own "commanders"
    board, separate from the mainboard, so the commander has to be pulled in
    explicitly or a 100-card deck imports as 99 cards with no commander.
    The commander(s) are prepended to "main" tagged "commander", and also set
    as the deck's top-level "commander" field (a name, or a list of names for
    partners — the same shapes deck_save and the export read).

    A "companions" board is imported into the sideboard, which is where a
    Companion lives in a decklist. The maybeboard is deliberately NOT
    imported: it isn't part of the deck.

    Returns {"name", "main", "side", "commander", "main_count", "side_count",
    "commander_count"} — check main_count against what Moxfield shows (100
    for a Commander deck) to be sure nothing was dropped.
    If save_as is given, also saves it as a local deck under that name.
    If Moxfield is unreachable, raises an error — fall back to pasting the
    deck's text export into import_decklist instead.

    Re-importing over a deck that already exists KEEPS the work done here
    that Moxfield knows nothing about: the deck's theme, its assembled flag,
    and every per-card tag, matched by card name (never by position, so
    Moxfield's ordering can't scatter one card's tags onto another). A card
    that has left the deck loses its tags and a new card arrives untagged.
    Moxfield's own commander wins; a deck with no commanders board keeps the
    saved one rather than clearing it. The save reports what happened:
    "overwrote_existing_deck", "tagged_cards_preserved",
    "tagged_cards_dropped", "dropped_tagged_cards", "new_cards_untagged",
    and the saved "theme"/"commander"/"assembled" — so a refresh that
    dropped tags is visible instead of silent. Say so when it's non-zero.
    """
    deck_id = url_or_id.strip().rstrip("/").split("/")[-1]
    res = requests.get(f"https://api2.moxfield.com/v2/decks/all/{deck_id}", timeout=15, headers=REQUEST_HEADERS)
    res.raise_for_status()
    data = res.json()

    def to_list(board, tags=None):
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

    def key(card):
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
    result = {
        "name": data.get("name", "Moxfield Import"),
        "main": main,
        "side": side,
        "commander": commander,
        "main_count": sum(c["qty"] for c in main),
        "side_count": sum(c["qty"] for c in side),
        "commander_count": len(commanders),
    }
    if save_as:
        deck = {"main": main, "side": side, "theme": "", "name": save_as}
        if commander is not None:
            # A deck with no commanders board gets no such field, keeping the
            # shape of every non-Commander deck exactly as it was.
            deck["commander"] = commander
        result.update(_carry_forward_onto_import(save_as, deck))
        _save_deck_raw(save_as, deck)
        result["saved"] = save_as
        result["theme"] = deck.get("theme", "")
        result["commander"] = deck.get("commander")
        result["assembled"] = bool(deck.get("assembled"))
    return result


# Moxfield's collection endpoint pages its results and silently caps pageSize
# at 100 however large a value you ask for, so a full collection has to be
# walked page by page. MAX_PAGES only exists so a malformed totalPages can't
# turn the walk into an unbounded request loop against someone else's API.
MOXFIELD_COLLECTION_PAGE_SIZE = 100
MOXFIELD_COLLECTION_MAX_PAGES = 500


@mcp.tool()
def moxfield_fetch_collection(url_or_id: str, collection_name: str) -> dict:
    """
    Fetches a PUBLIC (shared) Moxfield collection by URL or collection ID and
    stores it locally under collection_name, in the same shape
    collection_import_csv produces — so purchase_list and purchase_plan can
    use it directly. Replaces any existing collection with that name.

    collection_name is REQUIRED and has no default on purpose. NEVER import
    someone else's collection as "default": "default" is the person's OWN
    collection and overwriting it silently destroys it. Use a distinct,
    human-readable name like "friend_alex". If it's ambiguous whose
    collection a link belongs to, ask rather than guess.

    Accepts a share link ("https://moxfield.com/collection/<id>") or a bare
    ID. Walks every page of the collection, so the counts it returns cover
    the whole thing rather than the first page.

    Returns unique_cards, total_copies and rows_fetched (one row per distinct
    printing) alongside rows_reported / copies_reported, which are Moxfield's
    own totals for that collection. Check the fetched numbers against the
    reported ones before building a purchase list; a mismatch is reported in
    "warning" and means the import is short.

    Only works for collections the owner has shared publicly. A private
    collection returns an error — ask the owner for a CSV export and use
    collection_import_csv instead. Never attempts to log in.
    """
    if not (collection_name or "").strip():
        raise ValueError(
            "collection_name is required. Use a distinct name like 'friend_alex' — "
            "never 'default', which is your own collection."
        )

    collection_id = url_or_id.strip().rstrip("/").split("?")[0].split("#")[0].split("/")[-1]
    if not collection_id:
        raise ValueError(f"Could not read a collection ID out of '{url_or_id}'.")

    session = requests.Session()
    url = f"https://api2.moxfield.com/v1/collections/{collection_id}"

    def fetch_page(page_number: int) -> dict:
        res = session.get(
            url,
            params={"pageNumber": page_number, "pageSize": MOXFIELD_COLLECTION_PAGE_SIZE},
            timeout=30,
            headers=REQUEST_HEADERS,
        )
        if res.status_code in (401, 403, 404):
            raise ValueError(
                f"Moxfield returned {res.status_code} for collection '{collection_id}'. "
                "It is probably private or not shared. Ask its owner to export a CSV "
                "from Moxfield and import that with collection_import_csv instead."
            )
        res.raise_for_status()
        return res.json()

    first = fetch_page(1)
    total_pages = int(first.get("totalPages") or 1)
    rows_reported = first.get("totalResults")
    copies_reported = first.get("totalOverall")
    owner = (first.get("user") or {}).get("userName")

    if total_pages > MOXFIELD_COLLECTION_MAX_PAGES:
        raise ValueError(
            f"Moxfield reports {total_pages} pages for this collection, past the "
            f"{MOXFIELD_COLLECTION_MAX_PAGES}-page safety limit. Refusing to walk it; "
            "ask the owner for a CSV export instead."
        )

    # Keyed by Moxfield's per-row id so a row served on two pages (the API
    # paginates a live collection, so rows can shift while we walk) is counted
    # once instead of double-counting that card's quantity.
    rows = {}
    for page in range(1, total_pages + 1):
        data = first if page == 1 else fetch_page(page)
        page_rows = data.get("data") or []
        if not page_rows:
            break
        for row in page_rows:
            rows[row.get("id") or f"_anon{len(rows)}"] = row
        if page < total_pages:
            time.sleep(0.25)  # Moxfield's API is unofficial; don't hammer it.

    totals = {}
    printings = {}
    for row in rows.values():
        card = row.get("card") or {}
        name = (card.get("name") or "").strip()
        if not name:
            continue
        try:
            qty = int(row.get("quantity") or 1)
        except (TypeError, ValueError):
            qty = 1
        key = _primary_face(name).lower()
        totals[key] = totals.get(key, 0) + qty
        printings.setdefault(key, {"name": _primary_face(name), "sets": []})
        printings[key]["sets"].append({
            "set": card.get("set", "") or "",
            "qty": qty,
            "foil": bool(row.get("isFoil")) or (row.get("finish") or "nonFoil") != "nonFoil",
            "condition": row.get("condition", "") or "",
        })

    entries = [
        {"name": printings[k]["name"], "qty": total, "printings": printings[k]["sets"]}
        for k, total in totals.items()
    ]
    _save_collection(entries, collection_name)

    total_copies = sum(e["qty"] for e in entries)
    result = {
        "collection": collection_name,
        "source": url,
        "owner": owner,
        "unique_cards": len(entries),
        "total_copies": total_copies,
        "rows_fetched": len(rows),
        "rows_reported": rows_reported,
        "copies_reported": copies_reported,
        "pages_fetched": total_pages,
    }
    mismatches = []
    if isinstance(rows_reported, int) and len(rows) != rows_reported:
        mismatches.append(f"fetched {len(rows)} rows but Moxfield reports {rows_reported}")
    if isinstance(copies_reported, int) and total_copies != copies_reported:
        mismatches.append(f"counted {total_copies} copies but Moxfield reports {copies_reported}")
    if mismatches:
        result["warning"] = (
            "Import may be incomplete: " + "; ".join(mismatches) + ". "
            "Say so before building a purchase list on it."
        )
    return result


@mcp.tool()
def import_decklist(text: str, save_as: str) -> dict:
    """
    Parses a pasted decklist and saves it as a local deck. Accepts Arena export
    format, Moxfield text/MTGO export format ("1 Card Name (SET) 123 *F*"), or a
    plain "qty name" list — with or without Deck/Sideboard headers.

    Re-importing over a deck that already exists KEEPS what the decklist text
    can't carry: the deck's theme, its commander (a pasted list has none —
    a "Commander" header just routes those cards into the mainboard), its
    assembled flag, and every per-card tag, matched by card name rather than
    by position. A card that has left the deck loses its tags and a new card
    arrives untagged. The return reports "overwrote_existing_deck",
    "tagged_cards_preserved", "tagged_cards_dropped", "dropped_tagged_cards",
    "new_cards_untagged" and the saved "theme"/"commander"/"assembled", so a
    refresh that dropped tags is visible instead of silent. Say so when it's
    non-zero.
    """
    parsed = parse_decklist_text(text)
    deck = {**parsed, "theme": "", "name": save_as}
    report = _carry_forward_onto_import(save_as, deck)
    _save_deck_raw(save_as, deck)
    return {"name": save_as, "main_count": sum(c["qty"] for c in parsed["main"]),
            "side_count": sum(c["qty"] for c in parsed["side"]),
            **report,
            "theme": deck.get("theme", ""),
            "commander": deck.get("commander"),
            "assembled": bool(deck.get("assembled"))}


# ---------------------------------------------------------------------
# Deck management
# ---------------------------------------------------------------------
@mcp.tool()
def deck_list() -> list:
    """Lists all locally saved decks with their name, theme, and mainboard card count."""
    out = []
    for path in sorted(DECKS_DIR.glob("*.json")):
        d = json.loads(path.read_text())
        out.append({
            "name": d.get("name", path.stem),
            "theme": d.get("theme", ""),
            "main_count": sum(c["qty"] for c in d.get("main", [])),
            "assembled": bool(d.get("assembled")),
        })
    return out


@mcp.tool()
def deck_get(name: str) -> dict:
    """Returns the full saved deck: mainboard, sideboard, theme, and any per-card tags."""
    return _load_deck_raw(name)


def _normalize_commander(commander):
    """
    Normalizes a commander argument into the value stored on the deck.

    Accepts the same shapes _commander_names() reads back: a single card
    name, or a list of names for partner commanders. Returns None when the
    argument names no commander at all (an empty string or empty list),
    which deck_save treats as "clear this deck's commander".
    """
    if isinstance(commander, str):
        return commander.strip() or None
    if isinstance(commander, (list, tuple)):
        names = [n.strip() for n in commander if isinstance(n, str) and n.strip()]
        if not names:
            return None
        # A one-name list is stored as a plain string, which is the shape the
        # web backend's schema (DeckOut.commander: Optional[str]) reads back.
        return names[0] if len(names) == 1 else names
    raise ValueError(
        "commander must be a card name, or a list of names for partner commanders."
    )


@mcp.tool()
def deck_save(
    name: str,
    mainboard: list,
    sideboard: Optional[list] = None,
    theme: Optional[str] = None,
    commander: Optional[Union[str, list]] = None,
    assembled: Optional[bool] = None,
) -> dict:
    """
    Creates or overwrites a deck. mainboard/sideboard are lists of
    {"name": str, "qty": int, "tags": [str, ...] (optional)}.
    Use this to save a newly built deck, or to write back per-card tags
    after deciding on a deck's theme (put tags in each card's "tags" list).

    commander is the deck's commander: a card name, or a list of two names
    for partner commanders. Like sideboard and theme, LEAVING IT OUT KEEPS
    the deck's saved commander -- including one set in the web GUI -- so a
    tags-only save never silently wipes it. Pass "" to clear it. A deck that
    has never had a commander keeps no such field, and deck_export_arena
    still falls back to the mainboard card tagged "commander".

    assembled marks a deck as physically built -- its cards are sleeved up
    and not available for another deck. purchase_list/purchase_plan deduct
    those copies from your own collection so planning a new deck stops
    counting cards that are already spoken for. Like commander, LEAVING IT
    OUT KEEPS the saved value, so a tags-only save never silently unbuilds
    a deck. Pass False to mark it taken apart again (which, like a deck that
    was never marked, simply carries no "assembled" field).
    """
    existing = {}
    try:
        existing = _load_deck_raw(name)
    except FileNotFoundError:
        pass
    deck = {
        "name": name,
        "main": mainboard,
        "side": sideboard if sideboard is not None else existing.get("side", []),
        "theme": theme if theme is not None else existing.get("theme", ""),
    }
    if commander is not None:
        resolved = _normalize_commander(commander)
        if resolved is not None:
            deck["commander"] = resolved
        # An empty commander argument means "clear it": leave the field off.
    elif "commander" in existing:
        # Not supplied -- carry the saved value over untouched, exactly as
        # side and theme do, rather than dropping it on the floor.
        deck["commander"] = existing["commander"]
    if assembled is not None:
        if assembled:
            deck["assembled"] = True
        # False means "not assembled": leave the field off, the same shape a
        # deck that was never marked has. Absence is the "no" value, so there
        # is exactly one way to say it.
    elif "assembled" in existing:
        # Not supplied -- carry the saved value over untouched, same as
        # commander, so a tags-only save can't quietly unbuild a deck.
        deck["assembled"] = existing["assembled"]
    _save_deck_raw(name, deck)
    return {
        "saved": name,
        "main_count": sum(c["qty"] for c in deck["main"]),
        "commander": deck.get("commander"),
        "assembled": bool(deck.get("assembled")),
    }


@mcp.tool()
def deck_delete(name: str) -> dict:
    """Deletes a saved deck permanently."""
    path = _deck_path(name)
    if path.exists():
        path.unlink()
        return {"deleted": name}
    return {"error": f"No deck named '{name}'."}


@mcp.tool()
def deck_export_arena(name: str, fmt: str = "moxfield") -> str:
    """
    Exports a saved deck as pasteable decklist text.

    Defaults to Moxfield format (fmt="moxfield"): a commander deck gets a
    proper "Commander" section and the commander is left out of the "Deck"
    block, so Moxfield's importer assigns the commander instead of dumping
    all 100 cards into the maindeck. This same text also works in MTG
    Arena's import box. Pass fmt="arena" for the bare Deck/Sideboard blocks
    with no Commander section.
    """
    deck = _load_deck_raw(name)
    return deck_to_arena_text(deck, fmt=fmt)


# ---------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------
@mcp.tool()
def collection_import_csv(
    csv_text: Optional[str] = None,
    collection_name: str = DEFAULT_COLLECTION,
    csv_path: Optional[str] = None,
) -> dict:
    """
    Imports a Moxfield collection CSV export (columns include Count, Name, Edition,
    Foil, ...). Sums quantities across different printings of the same card name
    and saves it under collection_name (defaults to "default" — your own collection).
    Use a distinct name (e.g. "friend_alex") to store someone else's collection
    without touching your own. Replaces any existing collection with that name.

    PREFER csv_path: pass the path to the .csv file on disk (e.g.
    "~/Downloads/moxfield_haves.csv") and the server reads it directly. NEVER
    paste a large collection export into csv_text — retyping thousands of rows
    into a tool call silently drops rows and corrupts the imported counts.
    csv_text exists only for small, hand-written CSV snippets.

    Provide exactly one of csv_text or csv_path. Returns rows_parsed (the number
    of non-blank data rows read) so you can check it against the source file's
    line count.
    """
    if csv_text is None and csv_path is None:
        raise ValueError(
            "Provide either csv_path (preferred: path to the CSV file on disk) "
            "or csv_text (a small inline CSV snippet)."
        )
    if csv_text is not None and csv_path is not None:
        raise ValueError(
            "Provide only one of csv_path or csv_text, not both. "
            "Use csv_path for real collection exports."
        )

    if csv_path is not None:
        path = Path(csv_path).expanduser()
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        if not path.exists():
            raise ValueError(f"CSV file not found: {path}")
        if not path.is_file():
            raise ValueError(f"CSV path is not a file: {path}")
        # utf-8-sig transparently strips a UTF-8 BOM, which Moxfield exports
        # sometimes carry; left in place it would turn the "Count" header into
        # "\ufeffCount" and silently default every quantity to 1.
        csv_text = path.read_text(encoding="utf-8-sig")
    else:
        # Inline text can carry a BOM too (e.g. copied out of a BOM'd file).
        csv_text = csv_text.lstrip("\ufeff")

    reader = csv.DictReader(io.StringIO(csv_text))
    totals = {}
    printings = {}
    rows_parsed = 0
    for row in reader:
        if row is None:
            continue
        # Skip blank / whitespace-only rows without counting them.
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        name = (row.get("Name") or "").strip()
        if not name:
            continue
        raw_qty = row.get("Count")
        if raw_qty is None:
            # Defensive: a stray BOM (or other whitespace) on the header key.
            for key, value in row.items():
                if isinstance(key, str) and key.strip().lstrip("\ufeff") == "Count":
                    raw_qty = value
                    break
        try:
            qty = int(str(raw_qty or "1").strip() or "1")
        except ValueError:
            qty = 1
        rows_parsed += 1
        key = _primary_face(name).lower()
        totals[key] = totals.get(key, 0) + qty
        printings.setdefault(key, {"name": _primary_face(name), "sets": []})
        printings[key]["sets"].append({
            "set": row.get("Edition", ""),
            "qty": qty,
            "foil": bool(row.get("Foil", "")),
            "condition": row.get("Condition", ""),
        })

    entries = [
        {"name": printings[k]["name"], "qty": total, "printings": printings[k]["sets"]}
        for k, total in totals.items()
    ]
    _save_collection(entries, collection_name)
    return {
        "collection": collection_name,
        "unique_cards": len(entries),
        "total_copies": sum(e["qty"] for e in entries),
        "rows_parsed": rows_parsed,
    }


@mcp.tool()
def collection_get(collection_name: str = DEFAULT_COLLECTION) -> list:
    """Returns a stored collection (by name; defaults to your own) as a list of {name, qty, printings}."""
    return _load_collection(collection_name)


@mcp.tool()
def collection_list() -> list:
    """Lists all stored collection names (e.g. your own plus any friends' collections you've imported) with unique-card and total-copy counts."""
    out = []
    for path in sorted(COLLECTIONS_DIR.glob("*.json")):
        entries = json.loads(path.read_text())
        out.append({
            "collection": path.stem,
            "unique_cards": len(entries),
            "total_copies": sum(e.get("qty", 0) for e in entries),
        })
    return out


@mcp.tool()
def collection_delete(collection_name: str) -> dict:
    """Deletes a stored collection by name. Use with care — this can't be undone."""
    path = _collection_path(collection_name)
    if path.exists():
        path.unlink()
        return {"deleted": collection_name}
    return {"error": f"No collection named '{collection_name}'."}


# ---------------------------------------------------------------------
# Purchase list
# ---------------------------------------------------------------------

# Basic lands are never treated as tied up in an assembled deck: nobody
# tracks which physical Island is sleeved where, and a collection's basic
# count is not a real constraint on building another deck.
BASIC_LAND_NAMES = frozenset(
    name.lower()
    for base in ("Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes")
    for name in (base, f"Snow-Covered {base}")
)


def _is_own_collection(collection_name: str) -> bool:
    """
    Whether a collection name refers to the person's own collection.

    Only their own collection is reduced by their own assembled decks -- a
    friend's collection is untouched by what this person has sleeved up.
    Compared through _collection_path so the same sanitizing that decides
    which file is read decides this too.
    """
    return _collection_path(collection_name) == _collection_path(DEFAULT_COLLECTION)


def _assembled_commitments(exclude_deck_name: str) -> dict:
    """
    Cards tied up in physically assembled decks, keyed by lowercase primary
    face name: {"name", "qty" (total copies committed), "decks": {name: qty}}.

    The deck being planned is excluded -- a deck must never count against
    itself, or marking a built deck assembled would make every card in it
    look missing. Exclusion is by deck file path, so it holds regardless of
    how the caller spelled the deck name. Basic lands are skipped.
    """
    exclude_path = _deck_path(exclude_deck_name)
    out = {}
    for path in sorted(DECKS_DIR.glob("*.json")):
        if path == exclude_path:
            continue
        try:
            deck = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not deck.get("assembled"):
            continue
        deck_name = deck.get("name", path.stem)
        for c in deck.get("main", []) + deck.get("side", []):
            name = _primary_face(str(c.get("name", "")))
            key = name.lower()
            if not key or key in BASIC_LAND_NAMES:
                continue
            qty = int(c.get("qty", 0) or 0)
            if qty <= 0:
                continue
            info = out.setdefault(key, {"name": name, "qty": 0, "decks": {}})
            info["qty"] += qty
            info["decks"][deck_name] = info["decks"].get(deck_name, 0) + qty
    return out


def _apply_commitments(needed: dict, have: dict, commitments: dict):
    """
    Returns (available, committed_elsewhere): how many copies of each needed
    card are actually free to use, and a report of the ones that aren't.

    A card can only be tied up to the extent it's owned -- three assembled
    decks listing a card the person owns one of deducts one copy, not three
    -- but the report keeps the full picture so "you own 1, four decks want
    it" is visible rather than rounded away.
    """
    available, report = {}, []
    for key, info in needed.items():
        owned = have.get(key, 0)
        commitment = commitments.get(key)
        committed = min(owned, commitment["qty"]) if commitment else 0
        available[key] = owned - committed
        if committed > 0:
            report.append({
                "name": info["name"],
                "owned": owned,
                "committed": committed,
                "committed_total": commitment["qty"],
                "decks": [
                    {"deck": d, "qty": q}
                    for d, q in sorted(commitment["decks"].items())
                ],
            })
    return available, sorted(report, key=lambda r: (-r["committed"], r["name"]))


@mcp.tool()
def purchase_list(
    deck_name: str,
    collection_name: str = DEFAULT_COLLECTION,
    include_prices: bool = True,
    account_for_assembled: bool = True,
    include_sideboard: bool = False,
) -> dict:
    """
    Compares a saved deck's mainboard + sideboard against a stored collection
    (defaults to your own; pass a different collection_name to build a list
    for someone else, e.g. a friend's imported collection) and returns cards
    still needed, with quantities owned vs needed. If include_prices is true,
    fetches current USD prices from Scryfall and totals the estimated cost.

    By default, copies sleeved up in your OTHER decks marked assembled (see
    deck_save) don't count as available: owning one Rogue's Passage that's
    in a built deck doesn't cover a second deck that wants one. Those show
    up under "committed_elsewhere", naming which built decks hold them, as
    well as in "missing" -- knowing the copy is in a specific deck is
    actionable in a way "buy one" isn't. The deck being planned never counts
    against itself, and basic lands are never treated as committed. Only
    your own collection is reduced this way; a friend's collection is
    unaffected by what you've built. Pass account_for_assembled=False for
    the plain collection-only comparison.
    """
    deck = _load_deck_raw(deck_name)
    needed = {}
    cards = list(deck.get("main", []))
    if include_sideboard:
        cards += deck.get("side", [])
    for c in cards:
        key = _primary_face(c["name"]).lower()
        needed[key] = needed.get(key, {"name": _primary_face(c["name"]), "qty": 0})
        needed[key]["qty"] += c["qty"]

    have = {_primary_face(e["name"]).lower(): e["qty"] for e in _load_collection(collection_name)}

    applied = account_for_assembled and _is_own_collection(collection_name)
    if applied:
        available, committed_elsewhere = _apply_commitments(
            needed, have, _assembled_commitments(deck_name)
        )
    else:
        available, committed_elsewhere = have, []

    missing = []
    for key, info in needed.items():
        owned = have.get(key, 0)
        free = available.get(key, 0)
        gap = info["qty"] - free
        if gap > 0:
            entry = {"name": info["name"], "need": gap, "owned": owned, "deck_qty": info["qty"]}
            if free != owned:
                # Some of what's owned is sleeved in a built deck. Keep "owned"
                # meaning "copies in the collection" and say separately how many
                # of those are actually free, rather than quietly restating one
                # as the other.
                entry["available"] = free
            missing.append(entry)

    total_cost = None
    if include_prices and missing:
        priced = _scryfall_collection([m["name"] for m in missing])
        total_cost = 0.0
        for m in missing:
            card = priced.get(m["name"].lower())
            price = float(card["price_usd"]) if card and card.get("price_usd") else None
            m["price_usd"] = price
            if price:
                total_cost += price * m["need"]
        total_cost = round(total_cost, 2)

    return {
        "deck": deck_name,
        "collection": collection_name,
        "missing_count": len(missing),
        "missing": sorted(missing, key=lambda m: -m["need"]),
        "estimated_total_usd": total_cost,
        "accounted_for_assembled": applied,
        "committed_elsewhere": committed_elsewhere,
    }


TCGPLAYER_MASS_ENTRY_URL = "https://www.tcgplayer.com/massentry?productline=Magic"


def _copy_to_clipboard(text: str) -> bool:
    """
    Puts text on the system clipboard. Returns True if it landed.

    Best-effort by design: the MCP server may be running headless or on a
    box with no clipboard, and a purchase plan is still perfectly useful
    without one. Never raises -- the caller reports what happened instead.
    """
    if not text:
        return False
    candidates = (
        ["pbcopy"],                                   # macOS
        ["wl-copy"],                                  # Wayland
        ["xclip", "-selection", "clipboard"],         # X11
        ["clip.exe"],                                 # WSL / Windows
    )
    for cmd in candidates:
        try:
            proc = subprocess.run(
                cmd, input=text.encode("utf-8"), timeout=5,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if proc.returncode == 0:
            return True
    return False


def _non_ascii_names(rows: list) -> list:
    """
    Card names carrying characters outside ASCII. TCGplayer's Mass Entry
    matches on the typed name, and a name like "Mjolnir, Hammer of Thor"
    can fail to match its own accented spelling -- so the caller gets told
    which lines to watch rather than discovering it after pasting.
    """
    return sorted({r["name"] for r in rows if any(ord(ch) > 127 for ch in r["name"])})


def _tcgplayer_share_url(rows: list, priced: dict) -> tuple:
    """
    Builds a Mass Entry link that prefills the cart by TCGplayer product id
    ("c=1-596998||4-712659"), and returns (url, names_it_could_not_include).

    Worth knowing when to reach for this: product ids name one specific
    printing, so a link pins the cart to whatever printing Scryfall
    resolved and gives up TCGplayer's cheapest-seller optimisation. The
    name paste is the better default. The link earns its keep when the
    paste is rejected -- a very recent set missing from the name index, or
    an accented name -- because ids skip name matching entirely.
    """
    parts, missing = [], []
    for r in rows:
        card = priced.get(r["name"].lower()) or {}
        tid = card.get("tcgplayer_id")
        if tid:
            parts.append(f"{r['qty']}-{tid}")
        else:
            missing.append(r["name"])
    if not parts:
        return None, sorted(missing)
    url = TCGPLAYER_MASS_ENTRY_URL + "&c=" + urllib.parse.quote("||".join(parts), safe="")
    return url, sorted(missing)


def _write_friend_csv(rows: list, deck_name: str, friend_collection: str, out_dir: Optional[str] = None) -> Optional[str]:
    """
    Writes the from_friend list to a CSV the person can hand to their friend,
    and returns the path. A friend needs a file they can read, sort and tick
    off -- not a paste string -- which is why this is the default shape for
    that half of the plan.

    Returns None when there is nothing to ask for.
    """
    if not rows:
        return None
    target = Path(out_dir).expanduser() if out_dir else Path.home() / "Downloads"
    target.mkdir(parents=True, exist_ok=True)
    safe_deck = "".join(ch if ch.isalnum() or ch in "-_ " else "" for ch in deck_name).strip().replace(" ", "_")
    safe_friend = "".join(ch if ch.isalnum() or ch in "-_" else "" for ch in (friend_collection or "friend"))
    path = target / f"{safe_friend}_wants_{safe_deck}_{time.strftime('%Y%m%d')}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["Count", "Name", "Market Price USD"])
        w.writeheader()
        for r in rows:
            price = r.get("price_usd")
            w.writerow({
                "Count": r["qty"],
                "Name": r["name"],
                "Market Price USD": f"{float(price):.2f}" if price else "",
            })
    return str(path)


@mcp.tool()
def purchase_plan(
    deck_name: str,
    my_collection: str = DEFAULT_COLLECTION,
    friend_collection: Optional[str] = None,
    include_prices: bool = True,
    account_for_assembled: bool = True,
    include_sideboard: bool = False,
    write_friend_csv: bool = True,
    copy_tcgplayer_to_clipboard: bool = True,
    out_dir: Optional[str] = None,
) -> dict:
    """
    Full purchasing workflow for a deck in one call. Compares the deck against
    your own collection (my_collection) and, if given, a friend's collection
    (friend_collection — the name you imported it under). Splits the gap into:
      - "own": cards you already have, nothing needed
      - "from_friend": cards you don't own but the friend does — buy from them
      - "to_buy": cards neither of you own — needs to be purchased elsewhere
      - "committed_elsewhere": cards you own but have sleeved into another
        deck marked assembled, with the decks holding them named. These
        aren't free for this deck, so they also appear under from_friend or
        to_buy — but "your Rogue's Passage is in Nelly Borca" is something
        you can act on by unbuilding a deck instead of buying a card.
    The deck being planned never counts against itself, basic lands are
    never treated as committed, and only YOUR collection is reduced this way
    — the friend's is unaffected by what you've built. Pass
    account_for_assembled=False for the plain collection-only comparison.
    The two halves come out in the shape each one is actually used in:

      - from_friend is written to a CSV (default: ~/Downloads, override
        with out_dir) and its path returned as "friend_csv_path". A friend
        needs a file they can open, sort and tick off, not a paste blob.
        Pass write_friend_csv=False to skip it.
      - to_buy is copied to the system clipboard, ready to paste straight
        into TCGPlayer's Mass Entry tool at "tcgplayer_url".
        "clipboard_copied" says whether that worked. It is best-effort and
        fails quietly on a headless box, so ALWAYS show the person
        "tcgplayer_paste" as well when it comes back false. Pass
        copy_tcgplayer_to_clipboard=False to leave their clipboard alone.

    "tcgplayer_paste" is still returned either way. TCGPlayer's own pricing
    optimizer picks the lowest-cost/fewest-seller combination once pasted.
    Does not place any order: purchasing is always a manual step the person
    does themselves.
    """
    deck = _load_deck_raw(deck_name)
    needed = {}
    cards = list(deck.get("main", []))
    if include_sideboard:
        cards += deck.get("side", [])
    for c in cards:
        key = _primary_face(c["name"]).lower()
        needed[key] = needed.get(key, {"name": _primary_face(c["name"]), "qty": 0})
        needed[key]["qty"] += c["qty"]

    have_mine = {_primary_face(e["name"]).lower(): e["qty"] for e in _load_collection(my_collection)}
    have_friend = {}
    if friend_collection:
        have_friend = {_primary_face(e["name"]).lower(): e["qty"] for e in _load_collection(friend_collection)}

    applied = account_for_assembled and _is_own_collection(my_collection)
    if applied:
        # Only my own collection shrinks: the friend's copies are theirs, and
        # what I've sleeved up says nothing about what they have on hand.
        available_mine, committed_elsewhere = _apply_commitments(
            needed, have_mine, _assembled_commitments(deck_name)
        )
    else:
        available_mine, committed_elsewhere = have_mine, []

    from_friend, to_buy = [], []
    for key, info in needed.items():
        owned = available_mine.get(key, 0)
        gap = info["qty"] - owned
        if gap <= 0:
            continue
        friend_has = have_friend.get(key, 0)
        take_from_friend = min(gap, friend_has)
        still_short = gap - take_from_friend
        if take_from_friend > 0:
            from_friend.append({"name": info["name"], "qty": take_from_friend})
        if still_short > 0:
            to_buy.append({"name": info["name"], "qty": still_short})

    estimated_total_usd = None
    priced = {}
    if include_prices and (to_buy or from_friend):
        # One batched lookup covers both halves: the friend CSV wants prices
        # too, so the person can see what they are asking for.
        priced.update(_scryfall_collection([m["name"] for m in to_buy + from_friend]))

        def _apply_price(rows):
            subtotal = 0.0
            for m in rows:
                card = priced.get(m["name"].lower())
                price = float(card["price_usd"]) if card and card.get("price_usd") else None
                m["price_usd"] = price
                if price:
                    subtotal += price * m["qty"]
            return round(subtotal, 2)

        buy_total = _apply_price(to_buy)
        _apply_price(from_friend)
        if to_buy:
            estimated_total_usd = buy_total

    tcgplayer_paste = "\n".join(f"{m['qty']} {m['name']}" for m in to_buy)

    from_friend_sorted = sorted(from_friend, key=lambda m: m["name"])

    friend_csv_path = None
    if write_friend_csv:
        friend_csv_path = _write_friend_csv(
            from_friend_sorted, deck_name, friend_collection or "friend", out_dir
        )

    clipboard_copied = False
    if copy_tcgplayer_to_clipboard:
        clipboard_copied = _copy_to_clipboard(tcgplayer_paste)

    # The id-based link needs product ids, which only come back with prices.
    share_url, share_omitted = (None, [])
    if to_buy and priced:
        share_url, share_omitted = _tcgplayer_share_url(to_buy, priced)

    return {
        "deck": deck_name,
        "from_friend": from_friend_sorted,
        "friend_csv_path": friend_csv_path,
        "to_buy": sorted(to_buy, key=lambda m: -m["qty"]),
        "estimated_total_usd": estimated_total_usd,
        "tcgplayer_paste": tcgplayer_paste,
        "tcgplayer_url": TCGPLAYER_MASS_ENTRY_URL,
        "tcgplayer_share_url": share_url,
        "tcgplayer_share_omitted": share_omitted,
        "non_ascii_names": _non_ascii_names(to_buy),
        "clipboard_copied": clipboard_copied,
        "accounted_for_assembled": applied,
        "committed_elsewhere": committed_elsewhere,
    }


@mcp.tool()
def format_tcgplayer_mass_entry(cards: list) -> str:
    """
    Formats a list of {"name": str, "qty": int} into TCGPlayer's Mass Entry
    paste format ("qty Name" per line), ready to paste into TCGPlayer's Mass
    Entry / buylist tool so its own pricing optimizer can find the lowest
    total cost across the fewest sellers.
    """
    return "\n".join(f"{c['qty']} {c['name']}" for c in cards)


# ---------------------------------------------------------------------
# Web GUI
# ---------------------------------------------------------------------
WEB_BACKEND_DIR = Path(__file__).resolve().parent.parent / "deckforge_web" / "backend"
WEB_BACKEND_VENV_PYTHON = WEB_BACKEND_DIR / "venv" / "bin" / "python3"
WEB_GUI_HOST = "127.0.0.1"
WEB_GUI_PORT = 8420
WEB_GUI_URL = f"http://{WEB_GUI_HOST}:{WEB_GUI_PORT}"
WEB_GUI_LOG = DATA_DIR / "web_gui.log"


def _web_gui_healthy() -> bool:
    try:
        res = requests.get(f"{WEB_GUI_URL}/api/health", timeout=1)
        return res.ok
    except requests.RequestException:
        return False


@mcp.tool()
def open_web_gui() -> dict:
    """
    Opens the DeckForge web GUI in the default browser. Starts the local
    FastAPI backend first if it isn't already running (it keeps running in
    the background afterward, independent of this MCP server process).
    """
    started_backend = False
    if not _web_gui_healthy():
        if not WEB_BACKEND_VENV_PYTHON.exists():
            return {
                "error": (
                    f"Web GUI backend venv not found at {WEB_BACKEND_VENV_PYTHON}. "
                    "It needs to be set up first (venv + pip install -r requirements.txt)."
                )
            }
        with open(WEB_GUI_LOG, "a") as log:
            subprocess.Popen(
                [str(WEB_BACKEND_VENV_PYTHON), "-m", "uvicorn", "app.main:app",
                 "--host", WEB_GUI_HOST, "--port", str(WEB_GUI_PORT)],
                cwd=str(WEB_BACKEND_DIR),
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        started_backend = True
        for _ in range(30):
            if _web_gui_healthy():
                break
            time.sleep(0.5)
        else:
            return {"error": f"Backend didn't come up in time. Check {WEB_GUI_LOG} for details."}

    subprocess.run(["open", WEB_GUI_URL])
    return {"url": WEB_GUI_URL, "started_backend": started_backend}


if __name__ == "__main__":
    mcp.run()

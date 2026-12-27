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
import sys
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests
from mcp.server.fastmcp import FastMCP

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from deckforge_shared import history, swaps
from deckforge_shared import orders as order_store
from deckforge_shared import tokens as token_tools
from deckforge_shared.availability import _assembled_commitments
from deckforge_shared.deck_context import summarize_context
from deckforge_shared.decklist_text import (
    _normalize_commander,
    _primary_face,
    deck_to_arena_text,
    parse_decklist_text,
)
from deckforge_shared.game_changers import check_deck
from deckforge_shared.mana_curve import curve_stats
from deckforge_shared.moxfield import (
    MOXFIELD_API_BASE,
    _deck_from_moxfield_result,
    _fetch_moxfield_deck,
    _moxfield_deck_result,
    _moxfield_id_from,
)
from deckforge_shared.scryfall_common import REQUEST_HEADERS, SCRYFALL_BASE, _simplify_card
from deckforge_shared.storage import (
    CACHE_DIR,
    COLLECTIONS_DIR,
    DECKS_DIR,
    DEFAULT_COLLECTION,
    _collection_key,
    _collection_path,
    _deck_path,
    _load_collection,
    _load_deck_raw,
    _save_collection,
    _save_deck_raw,
    carry_forward_on_import,
    collection_links,
    collection_source,
    deck_links,
    delete_deck,
    forget_collection_link,
    rename_deck,
    set_collection_source,
    set_deck_moxfield_id,
)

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
def moxfield_fetch_deck(url_or_id: str, save_as: str | None = None) -> dict:
    """
    Fetches a public deck directly from Moxfield's API by URL or deck ID.

    Moxfield keeps a Commander deck's commander in its own "commanders"
    board, separate from the mainboard, so the commander has to be pulled in
    explicitly or a 100-card deck imports as 99 cards with no commander.
    The commander(s) are prepended to "main" untagged, and also set
    as the deck's top-level "commander" field (a name, or a list of names for
    partners — the same shapes deck_save and the export read).

    A "companions" board is imported into the sideboard, which is where a
    Companion lives in a decklist. The maybeboard is deliberately NOT
    imported: it isn't part of the deck.

    Returns {"name", "main", "side", "commander", "main_count", "side_count",
    "commander_count", "moxfield_id"} — check main_count against what Moxfield
    shows (100 for a Commander deck) to be sure nothing was dropped.
    If save_as is given, also saves it as a local deck under that name, and
    records that deck's Moxfield publicId so moxfield_sync can find it again
    by id after either side is renamed. Importing a deck that the deck search
    does not list (Moxfield's listing is not reliably complete) is how that
    deck gets linked, after which a sync fetches it by id regardless.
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
    deck_id = _moxfield_id_from(url_or_id)
    data = _fetch_moxfield_deck(deck_id)
    result = _moxfield_deck_result(data, deck_id)
    if save_as:
        deck = _deck_from_moxfield_result(result, save_as)
        result.update(_carry_forward_onto_import(save_as, deck))
        _save_deck_raw(save_as, deck, source="import")
        # The stable key a later moxfield_sync matches on, recorded at the one
        # moment we are certain which Moxfield deck this local deck is. Kept
        # beside the deck rather than inside it -- see deckforge_shared.storage.
        if result["moxfield_id"]:
            set_deck_moxfield_id(save_as, result["moxfield_id"], moxfield_name=result["name"])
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
            # Which exact printing: a name alone can't tell a 1/1 Spirit token
            # from a 3/1 one, or the Starscape Cleric token from the card.
            "cn": card.get("cn", "") or "",
            "scryfall_id": card.get("scryfall_id") or None,
            "is_token": bool(card.get("isToken")),
        })

    entries = [
        {"name": printings[k]["name"], "qty": total, "printings": printings[k]["sets"]}
        for k, total in totals.items()
    ]
    _save_collection(entries, collection_name)
    # A stored collection is a bare list of cards: nothing in it says where it
    # came from, so without this a re-pull would have to be told the link
    # again every time -- and moxfield_sync could not re-pull it at all.
    set_collection_source(collection_name, url_or_id.strip(), moxfield_id=collection_id)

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


# ---------------------------------------------------------------------
# Moxfield sync
# ---------------------------------------------------------------------
# What a sync has to survive, and why it is built the way it is:
#
#   * THE DECK LISTING IS NOT COMPLETE. api2's deck search with
#     authorUserNames returns this account's public decks -- but at least one
#     public deck ("Mishra Eminent One", NL_uTFT9IUyYxgs2y6rSNg) is
#     reproducibly absent from it while a direct fetch of that id returns 200
#     and visibility "public". A sync that treated the listing as the truth
#     would call that deck deleted. So the listing is only ever a source of
#     CANDIDATES, never of absences, and nothing here deletes anything.
#   * authorUserNames IS the filter that works. `owner=` is silently ignored
#     and hands back Moxfield's global search (totalResults ~10000), so every
#     listed row is checked against the requested user before it is touched:
#     a filter that stops working must not import 100 strangers' decks.
#   * NAMES ARE NOT KEYS. Moxfield holds 'You sure about that? ' (trailing
#     space) where this box holds 'You Sure about that?', and either side can
#     be renamed at any time. Decks are matched on the Moxfield publicId
#     recorded at import; a name match is used ONCE, to backfill an id onto a
#     deck imported before ids were recorded.
MOXFIELD_SEARCH_URL = f"{MOXFIELD_API_BASE}/v2/decks/search"
MOXFIELD_SYNC_DELAY = 1.0          # seconds between requests
MOXFIELD_SYNC_LIST_TIMEOUT = 20
MOXFIELD_SYNC_LIST_PAGE_SIZE = 100
MOXFIELD_SYNC_LIST_MAX_PAGES = 5   # 500 decks; a stop, not an expectation


def _deck_name_key(name: object) -> str:
    """The key two deck names are compared by: case-folded, with leading,
    trailing and repeated whitespace collapsed. Used only for the one-time
    backfill of an id onto a deck imported before ids were recorded."""
    return " ".join(str(name or "").split()).casefold()


def _http_error_text(exc: Exception) -> str:
    """A one-line reason for a per-item failure report.

    A private or deleted deck is a status code, not a puzzle: it is reported
    and skipped. Nothing here logs in, retries or works around a block.
    """
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status in (401, 403):
        return f"HTTP {status}: not public (private or unlisted) — skipped, nothing changed locally"
    if status == 404:
        return f"HTTP {status}: no such deck on Moxfield — skipped, the local deck is left untouched"
    if status is not None:
        return f"HTTP {status} from Moxfield — skipped, the local deck is left untouched"
    return f"{type(exc).__name__}: {exc}"


def _moxfield_list_user_decks(user: str, session: requests.Session, pace: Callable[[], None]) -> dict:
    """
    One page (or a few) of a user's public decks: [{"moxfield_id", "name"}].

    Rows whose author is not the requested user are dropped and counted. That
    is the guard against the failure mode where the filter stops being
    honoured and the endpoint answers with its global search instead.
    """
    rows, rejected, pages_fetched, total_results, total_pages = [], 0, 0, None, 1
    for page in range(1, MOXFIELD_SYNC_LIST_MAX_PAGES + 1):
        pace()
        res = session.get(
            MOXFIELD_SEARCH_URL,
            params={
                "authorUserNames": user,
                "pageNumber": page,
                "pageSize": MOXFIELD_SYNC_LIST_PAGE_SIZE,
                "sortType": "updated",
                "sortDirection": "descending",
            },
            timeout=MOXFIELD_SYNC_LIST_TIMEOUT,
            headers=REQUEST_HEADERS,
        )
        res.raise_for_status()
        data = res.json()
        pages_fetched += 1
        if page == 1:
            total_results = data.get("totalResults")
            try:
                total_pages = max(1, int(data.get("totalPages") or 1))
            except (TypeError, ValueError):
                total_pages = 1
        page_rows = data.get("data") or []
        if not page_rows:
            break
        for row in page_rows:
            public_id = str(row.get("publicId") or "").strip()
            if not public_id:
                continue
            author = str((row.get("createdByUser") or {}).get("userName") or "")
            if author and author.casefold() != user.casefold():
                rejected += 1
                continue
            rows.append({
                "moxfield_id": public_id,
                "name": str(row.get("name") or ""),
                "author": author,
            })
        if page >= total_pages:
            break
    seen, unique = set(), []
    for row in rows:
        if row["moxfield_id"] in seen:
            continue
        seen.add(row["moxfield_id"])
        unique.append(row)
    return {
        "decks": unique,
        "rejected_not_this_user": rejected,
        "pages_fetched": pages_fetched,
        "pages_reported": total_pages,
        "total_results_reported": total_results,
        "truncated": total_pages > pages_fetched,
    }


def _local_deck_index() -> tuple:
    """Every saved deck, with the Moxfield id recorded for it (or None)."""
    links = deck_links()
    decks, errors = [], []
    for path in sorted(DECKS_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            errors.append({"deck_file": path.name, "error": f"unreadable, skipped: {exc}"})
            continue
        decks.append({
            "name": data.get("name") or path.stem,
            "path": path,
            "deck": data,
            "moxfield_id": (links.get(path.stem) or {}).get("moxfield_id") or None,
            "seen": False,
        })
    return decks, errors


def _same_deck(a: dict, b: dict) -> bool:
    """
    Whether two saved-deck dicts hold the same deck, ignoring card order.

    Moxfield returns a deck's cards in a different order from one request to
    the next, so comparing the lists as lists called every deck "changed" on
    every sync -- 9 of 10 in a sync run minutes after one of them had been
    imported. Each card is compared as (name, qty, tags), so a change in
    count or tagging still counts.
    """
    def normalized(deck: dict) -> dict:
        out = dict(deck)
        for board in ("main", "side"):
            out[board] = sorted(
                (str(c.get("name")), c.get("qty"), tuple(c.get("tags") or ()))
                for c in deck.get(board) or []
            )
        return out

    return normalized(a) == normalized(b)


def _sync_one_deck(cand: dict, local: dict | None, session: requests.Session,
                   pace: Callable[[], None], dry_run: bool) -> dict:
    """
    Fetches one Moxfield deck and writes it over the local deck it belongs to
    (or saves it as a new one). Returns the report entry for it.

    Raises nothing the caller has to handle: a failure comes back as an entry
    with status "failed", so one unreachable deck never ends the run.
    """
    mox_id = cand["moxfield_id"]
    entry = {
        "moxfield_id": mox_id,
        "moxfield_name": None,
        "local_name": local["name"] if local else None,
        "status": "failed",
        "matched_by": cand.get("matched_by") or ("id" if local else "new"),
        "candidate_source": cand.get("source"),
    }
    try:
        pace()
        payload = _fetch_moxfield_deck(mox_id, session=session)
    except Exception as exc:  # noqa: BLE001 -- one deck must not end the run
        entry["error"] = _http_error_text(exc)
        return entry

    result = _moxfield_deck_result(payload, mox_id)
    entry["moxfield_name"] = result["name"]
    # Moxfield's name wins, but only after stripping: 'You sure about that? '
    # would otherwise carry a trailing space into a filename.
    target = str(result["name"] or "").strip() or (local["name"] if local else "")
    if not target:
        entry["error"] = "Moxfield gave this deck no usable name — skipped"
        return entry

    if local is None and _deck_path(target).exists():
        # Some other local deck already owns that file. Overwriting it would
        # destroy a deck this sync was never asked to touch.
        entry["local_name"] = target
        entry["error"] = (
            f"a different local deck is already saved as '{target}' — not overwritten. "
            "Rename one of them, or import this deck with moxfield_fetch_deck(save_as=...)."
        )
        return entry

    rename_blocked = None
    if local is not None and local["name"] != target:
        # Renaming onto a filename some OTHER local deck owns would write this
        # deck over that one and then unlink the file it came from -- a silent
        # loss of a deck this sync was never asked to touch. Moxfield's name
        # wins, but not at that price: the contents are still updated, the
        # local name is kept, and the clash is reported.
        own_path, target_path = _deck_path(local["name"]), _deck_path(target)
        clash = target_path.exists() and target_path != own_path
        if clash and own_path.exists():
            try:
                clash = not target_path.samefile(own_path)
            except OSError:
                clash = True
        if clash:
            rename_blocked = (
                f"Moxfield calls this deck '{target}', but a different local deck is already "
                f"saved under that name — kept as '{local['name']}' and updated in place. "
                "Rename one of them to let the sync follow Moxfield."
            )
            target = local["name"]

    existing = local["deck"] if local else {}
    deck = _deck_from_moxfield_result(result, target)
    carried = carry_forward_on_import(existing, deck)

    renamed_from = local["name"] if (local and local["name"] != target) else None
    unchanged = bool(existing) and not renamed_from and _same_deck(deck, existing)

    if not dry_run and not unchanged:
        if renamed_from:
            rename_deck(renamed_from, target)
        _save_deck_raw(target, deck, source="moxfield-sync")
        set_deck_moxfield_id(target, mox_id, moxfield_name=result["name"])
    elif not dry_run and unchanged:
        # Nothing to write, but a deck matched by name still needs its id
        # recorded or the next sync would have to match by name all over again.
        set_deck_moxfield_id(target, mox_id, moxfield_name=result["name"])

    entry.update({
        "local_name": target,
        "status": (
            "added" if local is None
            else "renamed" if renamed_from
            else "unchanged" if unchanged
            else "updated"
        ),
        "content_changed": not unchanged,
        "main_count": result["main_count"],
        "side_count": result["side_count"],
        "commander": deck.get("commander"),
        "theme": deck.get("theme", ""),
        "assembled": bool(deck.get("assembled")),
        "tagged_cards_preserved": carried["tagged_cards_preserved"],
        "tagged_cards_dropped": carried["tagged_cards_dropped"],
        "dropped_tagged_cards": carried["dropped_tagged_cards"],
        "new_cards_untagged": carried["new_cards_untagged"],
    })
    if renamed_from:
        entry["renamed_from"] = renamed_from
    if rename_blocked:
        entry["rename_blocked"] = rename_blocked
    return entry


def _sync_decks(user: str, session: requests.Session, pace: Callable[[], None], dry_run: bool,
                extra_deck_ids: list[str] | None) -> dict:
    decks, errors = _local_deck_index()
    by_id = {d["moxfield_id"]: d for d in decks if d["moxfield_id"]}
    by_name = {}
    for d in decks:
        by_name.setdefault(_deck_name_key(d["name"]), []).append(d)

    listing = {"decks": [], "rejected_not_this_user": 0, "pages_fetched": 0,
               "pages_reported": 0, "total_results_reported": None, "truncated": False}
    listing_error = None
    if user:
        try:
            listing = _moxfield_list_user_decks(user, session, pace)
        except Exception as exc:  # noqa: BLE001
            listing_error = _http_error_text(exc)
            errors.append({"listing": user, "error": listing_error})

    # Candidates, in order: what the listing named, then every local deck that
    # carries an id (the listing is not to be trusted for absences), then
    # anything the caller asked for by hand.
    candidates, seen_ids = [], set()

    def add_candidate(mox_id: object, name: str | None = None, source: str = "listing") -> None:
        mox_id = str(mox_id or "").strip()
        if not mox_id or mox_id in seen_ids:
            return
        seen_ids.add(mox_id)
        candidates.append({"moxfield_id": mox_id, "name": name, "source": source})

    for row in listing["decks"]:
        add_candidate(row["moxfield_id"], row["name"], "listing")
    for d in decks:
        if d["moxfield_id"]:
            add_candidate(d["moxfield_id"], None, "local link (not in the listing)")
    for raw in (extra_deck_ids or []):
        add_candidate(_moxfield_id_from(raw), None, "requested by hand")

    buckets = {"added": [], "updated": [], "renamed": [], "unchanged": [], "failed": []}
    backfilled = []
    for cand in candidates:
        local = by_id.get(cand["moxfield_id"])
        if local is not None:
            cand["matched_by"] = "id"
        elif cand.get("name"):
            # The one place a name is used as a key: adopting an id onto a
            # deck imported before ids were recorded. Only decks that carry no
            # id are eligible, and only an unambiguous single match counts.
            pool = [d for d in by_name.get(_deck_name_key(cand["name"]), []) if not d["moxfield_id"]]
            if len(pool) == 1:
                local = pool[0]
                cand["matched_by"] = "name (id backfilled)"
                backfilled.append({"local_name": local["name"],
                                   "moxfield_id": cand["moxfield_id"],
                                   "moxfield_name": cand["name"]})
            elif len(pool) > 1:
                buckets["failed"].append({
                    "moxfield_id": cand["moxfield_id"],
                    "moxfield_name": cand["name"],
                    "local_name": None,
                    "status": "failed",
                    "matched_by": "ambiguous",
                    "error": (
                        f"{len(pool)} local decks are named '{cand['name']}' and none carries a "
                        "Moxfield id — refusing to guess. Import one with "
                        "moxfield_fetch_deck(save_as=...) to link it."
                    ),
                })
                continue
        if local is not None:
            local["seen"] = True
            by_id[cand["moxfield_id"]] = local

        entry = _sync_one_deck(cand, local, session, pace, dry_run)
        if entry["status"] == "added" and not dry_run:
            # A newly added deck exists from here on, so a second candidate
            # with the same name can't quietly overwrite it.
            decks.append({"name": entry["local_name"], "path": _deck_path(entry["local_name"]),
                          "deck": {}, "moxfield_id": cand["moxfield_id"], "seen": True})
        buckets[entry["status"]].append(entry)

    local_only = []
    for d in decks:
        if d["seen"]:
            continue
        local_only.append({
            "name": d["name"],
            "moxfield_id": d["moxfield_id"],
            "reason": (
                "no Moxfield id recorded and no deck of that name in the listing"
                if not d["moxfield_id"] else "not reached this run"
            ),
            "left_untouched": True,
        })

    return {
        "listed_on_moxfield": len(listing["decks"]),
        "listing_total_results_reported": listing["total_results_reported"],
        "listing_pages_fetched": listing["pages_fetched"],
        "listing_pages_reported": listing["pages_reported"],
        "listing_rows_rejected_wrong_author": listing["rejected_not_this_user"],
        "listing_truncated": listing["truncated"],
        "listing_error": listing_error,
        "candidates_tried": len(candidates),
        "ids_backfilled_by_name": backfilled,
        "added": buckets["added"],
        "updated": buckets["updated"],
        "renamed": buckets["renamed"],
        "unchanged": buckets["unchanged"],
        "failed": buckets["failed"],
        "local_only": local_only,
        "errors": errors,
    }


def _moxfield_collection_probe(collection_id: str, session: requests.Session) -> Any:
    """Page 1 of a collection: enough to prove it is reachable and to read
    Moxfield's own totals, without walking (and without writing) anything.
    That is all a dry run needs, and it costs one request instead of ~63."""
    res = session.get(
        f"{MOXFIELD_API_BASE}/v1/collections/{collection_id}",
        params={"pageNumber": 1, "pageSize": MOXFIELD_COLLECTION_PAGE_SIZE},
        timeout=30,
        headers=REQUEST_HEADERS,
    )
    if res.status_code in (401, 403, 404):
        raise ValueError(
            f"Moxfield returned {res.status_code} for collection '{collection_id}'. "
            "It is probably private or no longer shared."
        )
    res.raise_for_status()
    return res.json()


MOXFIELD_USER_URL = f"{MOXFIELD_API_BASE}/v1/users"


def _moxfield_own_collection_id(user: str, session: requests.Session | None = None,
                                timeout: float = 15) -> tuple[str | None, str | None]:
    """
    The user's own collection id, read off their public profile.

    Moxfield's UI keeps your collection at /collection with no id in it, and
    the endpoint that lists a collection by username answers 401 -- it wants
    a logged-in session, which this tool does not have and will not try to
    get. But the public profile at /v1/users/<name> carries
    `collectionPublicId` alongside `collectionVisibility`, and that id works
    against the same public endpoint a friend's shared link uses.

    Returns (collection_id, note). collection_id is None when the profile
    cannot be read or the collection is not public -- in which case the note
    says which, because "make your collection public" and "Moxfield is down"
    need different responses from the person.
    """
    user = str(user or "").strip()
    if not user:
        return None, "no username given"
    getter = session.get if session is not None else requests.get
    try:
        res = getter(f"{MOXFIELD_USER_URL}/{user}", timeout=timeout, headers=REQUEST_HEADERS)
    except Exception as exc:
        return None, f"could not read the Moxfield profile for '{user}': {exc}"
    if res.status_code == 404:
        return None, f"no Moxfield profile named '{user}'"
    if not res.ok:
        return None, f"Moxfield returned {res.status_code} for the profile of '{user}'"
    try:
        data = res.json()
    except ValueError:
        return None, f"unreadable profile payload for '{user}'"
    visibility = str(data.get("collectionVisibility") or "").lower()
    collection_id = str(data.get("collectionPublicId") or "").strip()
    if not collection_id:
        return None, f"'{user}' has no collectionPublicId on their public profile"
    if visibility and visibility != "public":
        return None, (
            f"'{user}' has their collection set to '{visibility}'. Only a public "
            "collection can be read without logging in; change it in Moxfield's "
            "collection settings, or export a CSV and import that instead."
        )
    return collection_id, None


def _sync_collections(session: requests.Session, pace: Callable[[], None], dry_run: bool,
                      collection_sources: dict | None, user: str | None = None) -> dict:
    overrides = {}
    for name, source in (collection_sources or {}).items():
        if str(source or "").strip():
            overrides[_collection_key(str(name))] = {"name": str(name), "source": str(source).strip()}

    links = collection_links()
    stored = {path.stem: path for path in sorted(COLLECTIONS_DIR.glob("*.json"))}

    targets = []
    for stem in stored:
        override = overrides.get(stem)
        link = links.get(stem) or {}
        source = (override or {}).get("source") or link.get("source")
        targets.append({"name": (override or {}).get("name") or link.get("collection_name") or stem,
                        "source": source, "stored": True})
    for stem, override in overrides.items():
        if stem not in stored:
            targets.append({"name": override["name"], "source": override["source"], "stored": False})

    own_collection_id, own_collection_note = (None, None)
    if user:
        own_collection_id, own_collection_note = _moxfield_own_collection_id(user, session)

    synced, skipped, failed = [], [], []
    for target in sorted(targets, key=lambda t: t["name"]):
        name, source = target["name"], target["source"]
        if not source and own_collection_id and _collection_key(name) == _collection_key(DEFAULT_COLLECTION):
            # Your own collection has no share link to paste -- Moxfield's UI
            # keeps it at /collection with no id. The public profile has the
            # id, so resolve it rather than making you hunt for one.
            source = f"{MOXFIELD_API_BASE}/v1/collections/{own_collection_id}"
            target["resolved_from_profile"] = True
        if not source:
            skipped.append({
                "collection": name,
                "reason": (
                    f"{own_collection_note}. " if own_collection_note and
                    _collection_key(name) == _collection_key(DEFAULT_COLLECTION) else ""
                ) + (
                    "no Moxfield source recorded — it was imported from a CSV, or stored before "
                    "sources were recorded. Re-run moxfield_fetch_collection(<share link>, "
                    f"'{name}') once to link it, or pass collection_sources={{'{name}': '<link>'}}."
                ),
                "local_unique_cards": len(_load_collection(name)),
                "left_untouched": True,
            })
            continue
        collection_id = _moxfield_id_from(source)
        local_entries = _load_collection(name)
        try:
            if dry_run:
                pace()
                page = _moxfield_collection_probe(collection_id, session)
                synced.append({
                    "collection": name,
                    "moxfield_id": collection_id,
                    "source": source,
                    "would_replace": True,
                    "local_unique_cards": len(local_entries),
                    "local_total_copies": sum(e.get("qty", 0) for e in local_entries),
                    "rows_reported": page.get("totalResults"),
                    "copies_reported": page.get("totalOverall"),
                    "pages_to_walk": page.get("totalPages"),
                    "note": "dry run: read page 1 only, wrote nothing",
                })
            else:
                pace()
                result = moxfield_fetch_collection(source, name)
                result["previous_unique_cards"] = len(local_entries)
                result["source"] = source
                synced.append(result)
        except Exception as exc:  # noqa: BLE001 -- one collection must not end the run
            failed.append({
                "collection": name,
                "source": source,
                "error": _http_error_text(exc),
                "left_untouched": True,
            })
    return {"synced": synced, "skipped": skipped, "failed": failed}


@mcp.tool()
def moxfield_sync(
    user: str,
    dry_run: bool = False,
    include_decks: bool = True,
    include_collections: bool = True,
    extra_deck_ids: list | None = None,
    collection_sources: dict | None = None,
    request_delay: float = MOXFIELD_SYNC_DELAY,
) -> dict:
    """
    Pulls a Moxfield account's public decks, and every stored collection that
    knows where it came from, down onto the local deck box in one pass.

    NOTHING IS EVER DELETED. A sync only adds and updates. A local deck that
    Moxfield does not offer comes back under "local_only" and is not touched
    at all — Moxfield's own deck listing is demonstrably incomplete (a public
    deck of this account's is reproducibly missing from it while a direct
    fetch of its id returns 200), so "absent from the listing" is never taken
    to mean "deleted".

    Decks are matched on the Moxfield publicId recorded when they were
    imported, NOT on name, so a rename on either side is followed rather than
    creating a duplicate. A deck imported before ids were recorded is linked
    once by name (case- and whitespace-insensitive, unambiguous matches only)
    and matched by id from then on. A local deck that carries an id is
    re-fetched by that id every run whether or not the listing mentions it,
    which is what keeps an unlisted-but-public deck in sync.

    Moxfield's name wins on a conflict, with leading/trailing whitespace
    stripped — Moxfield holds 'You sure about that? ' where this box holds
    'You Sure about that?', and that trailing space must not become part of a
    filename. Every rename is reported under "renamed" with "renamed_from".
    Theme, per-card tags and the assembled flag survive a sync exactly as
    they do a re-import (see moxfield_fetch_deck), and each deck's entry
    reports tagged_cards_preserved / tagged_cards_dropped.

    dry_run=True reports precisely what would change and WRITES NOTHING: no
    deck file, no collection file, not even a recorded id. For collections it
    reads only page 1 of each, enough to report reachability and Moxfield's
    own row counts without walking a 60-page collection to throw the result
    away.

    user is the Moxfield username whose public decks to sync (the listing
    filter that works is authorUserNames; `owner=` is silently ignored and
    answers with Moxfield's global search, so every row returned is checked
    against this name before it is touched).

    extra_deck_ids pulls specific decks in by id or URL even if the listing
    omits them — the way to bring an unlisted public deck under sync the
    first time. collection_sources is {collection_name: share link}, for
    collections stored before sources were recorded or imported from a CSV;
    a collection with no source is reported under "skipped", never guessed.

    Requests are paced (request_delay seconds apart, one listing request plus
    one per deck, and a collection walk is one request per 100 rows), never
    retried in a loop, and always time-limited. A failure on one deck or one
    collection is reported in place and the run carries on. A private deck is
    a reported skip; this never authenticates as anyone or works around a
    block.
    """
    user = str(user or "").strip()
    if include_decks and not user:
        raise ValueError(
            "user is required: the Moxfield username whose public decks to sync "
            "(e.g. moxfield_sync('DannyPat44')). Pass include_decks=False to sync "
            "collections only."
        )
    try:
        delay = max(0.0, float(request_delay))
    except (TypeError, ValueError):
        delay = MOXFIELD_SYNC_DELAY

    session = requests.Session()
    counter = {"requests": 0}

    def pace() -> None:
        """Spaces requests out. Moxfield's API is unofficial and this is
        someone else's service: the pause comes before every request after
        the first, whatever the outcome of the last one."""
        if counter["requests"]:
            time.sleep(delay)
        counter["requests"] += 1

    report = {
        "user": user,
        "dry_run": bool(dry_run),
        "request_delay_seconds": delay,
    }
    if include_decks:
        report["decks"] = _sync_decks(user, session, pace, dry_run, extra_deck_ids)
    if include_collections:
        report["collections"] = _sync_collections(session, pace, dry_run, collection_sources, user)
    report["requests_made"] = counter["requests"]

    decks = report.get("decks") or {}
    collections = report.get("collections") or {}
    if include_collections and not dry_run:
        # The collection walk pages internally; count what it actually did.
        for row in collections.get("synced", []):
            pages = row.get("pages_fetched")
            if isinstance(pages, int) and pages > 1:
                report["requests_made"] += pages - 1
    parts = []
    if include_decks:
        parts.append(
            f"{len(decks.get('added', []))} added, {len(decks.get('updated', []))} updated, "
            f"{len(decks.get('renamed', []))} renamed, {len(decks.get('unchanged', []))} unchanged, "
            f"{len(decks.get('failed', []))} failed, {len(decks.get('local_only', []))} local-only "
            "(untouched)"
        )
    if include_collections:
        parts.append(
            f"collections: {len(collections.get('synced', []))} synced, "
            f"{len(collections.get('skipped', []))} un-syncable, "
            f"{len(collections.get('failed', []))} failed"
        )
    report["summary"] = ("DRY RUN — nothing written. " if dry_run else "") + "; ".join(parts)
    return report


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
    _save_deck_raw(save_as, deck, source="import")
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
    """
    Lists all locally saved decks with their name, a one-line summary of their
    deck context, and mainboard card count. Use deck_context for the full text.
    """
    out = []
    for path in sorted(DECKS_DIR.glob("*.json")):
        d = json.loads(path.read_text())
        out.append({
            "name": d.get("name", path.stem),
            "summary": summarize_context(d.get("theme") or ""),
            "main_count": sum(c["qty"] for c in d.get("main", [])),
            "assembled": bool(d.get("assembled")),
        })
    return out


def _context_report(deck: dict) -> dict:
    issues = check_deck(deck)
    return {"context_issues": issues} if issues else {}


def _mana_curve(deck: dict) -> dict:
    # By front face: Scryfall's batch lookup doesn't match "A // B" names.
    names = [_primary_face(c["name"]) for c in deck.get("main", [])]
    try:
        cards = _scryfall_collection(names)
    except requests.RequestException:
        return {}
    stats = curve_stats(deck, {_primary_face(name).lower(): card for name, card in cards.items()})
    return {"mana_curve": stats} if stats else {}


@mcp.tool()
def deck_context(name: str) -> dict:
    """
    Returns a deck's full context (plan, wincons, rules) without its card list.
    This is the text deck_get and deck_save call "theme". context_issues, when
    present, lists what needs fixing: tell the person, and offer to update it.
    mana_curve is computed from the current cards.
    """
    deck = _load_deck_raw(name)
    return {"name": name, "context": deck.get("theme") or "", **_context_report(deck), **_mana_curve(deck)}


@mcp.tool()
def deck_get(name: str) -> dict:
    """
    Returns the full saved deck: mainboard, sideboard, theme, and any per-card tags.
    swaps, when present, lists suggested card swaps and why, including ones the
    person rejected: don't suggest those again.
    context_issues, when present, lists what its theme needs fixed.
    """
    deck = _load_deck_raw(name)
    return {**deck, **_context_report(deck)}


@mcp.tool()
def deck_save(
    name: str,
    mainboard: list,
    sideboard: list | None = None,
    theme: str | None = None,
    commander: str | list | None = None,
    assembled: bool | None = None,
    tag_groups: dict | None = None,
    allow_invalid_context: bool = False,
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

    tag_groups files the deck's tags under a few headings, which the
    editor's tag view shows as sections: {"amplifier": ["blink"], "payoff":
    ["removal", "card-draw"]}. Leaving it out keeps the saved groups; pass {}
    to clear them. A tag goes under one group; tags in none are listed last.

    theme is the deck's context. A new or changed one must follow the deck
    context format (one-sentence summary, then optional WINCONS, COMBOS,
    RULES, SYNERGIES, CURVE, IMPROVEMENTS and LIMITS lists); otherwise nothing is saved and the
    error lists what to fix. Look up every card it names before writing it.
    Fix the text and retry. Pass
    allow_invalid_context=True only when the person asks to skip the check.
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
    if tag_groups is not None:
        deck["tag_groups"] = tag_groups
    if deck["theme"] != existing.get("theme", "") and not allow_invalid_context:
        issues = check_deck(deck)
        if issues:
            raise ValueError("Deck not saved: its context needs fixing.\n- " + "\n- ".join(issues))
    _save_deck_raw(name, deck, source="claude")
    return {
        "saved": name,
        "main_count": sum(c["qty"] for c in deck["main"]),
        "commander": deck.get("commander"),
        "assembled": bool(deck.get("assembled")),
        "tag_groups": deck.get("tag_groups", {}),
        **_context_report(deck),
    }


@mcp.tool()
def deck_swap(
    name: str,
    action: str,
    out: str,
    in_card: str | None = None,
    reason: str = "",
    reconsider: bool = False,
) -> dict:
    """
    Suggests or decides a card swap, without changing the mainboard (except
    "make"). The web GUI shows these in its Considering panel.

    action is one of:
      "propose": suggest replacing mainboard card `out` with `in_card`, with a
                 short reason. Tags `out` with swap-out and adds in_card
                 to the sideboard. Replaces any earlier suggestion for `out`.
      "keep":    the person agreed to it.
      "reject":  the person turned it down; saved with the reason so it isn't
                 suggested again. Leave out in_card when they want to keep
                 `out` in the deck.
      "forget":  unpair the two cards without rejecting the swap, or drop a
                 rejection.
      "make":    carry it out. This changes the mainboard, so only use it when
                 the person explicitly asks for that swap to be made.

    Proposing something the person rejected fails; pass reconsider=True only
    if they ask to look at it again.
    """
    deck = _load_deck_raw(name)
    swaps.apply_action(deck, action, out, in_card, reason, reconsider)
    _save_deck_raw(name, deck, source="claude")
    return {"deck": name, "swaps": swaps.current_swaps(deck)}


@mcp.tool()
def deck_delete(name: str) -> dict:
    """
    Deletes a saved deck. Its version history is kept, so deck_restore can
    bring it back (see deck_history).
    """
    if delete_deck(name):
        return {"deleted": name, "restorable": True}
    return {"error": f"No deck named '{name}'."}


# ---------------------------------------------------------------------
# Version history
# ---------------------------------------------------------------------
def _history_error(exc: history.HistoryError) -> dict:
    return {"error": str(exc)}


@mcp.tool()
def deck_history(name: str) -> dict:
    """
    Lists a deck's saved versions, newest first: version number, when, who
    wrote it (source: "web" = the GUI, "claude" = deck_save/deck_swap,
    "import", "moxfield-sync", "restore", "rename", "checkpoint",
    "before-history" = how it looked before history was kept), any label,
    and card counts. Every save makes or extends a version; a burst of edits
    from the GUI or from you within a few minutes is folded into one.

    Also works for a deleted deck (deleted=True): its history is kept so it
    can be restored. Use deck_diff to see what changed between versions.
    """
    try:
        return history.list_versions(name)
    except history.HistoryError as e:
        return _history_error(e)


@mcp.tool()
def deck_diff(name: str, from_version: int, to_version: int | None = None) -> dict:
    """
    What changed in a deck between two versions from deck_history: cards
    added, cut and re-counted per board, tag changes, and whether the deck
    context, commander or built-in-paper flag changed. to_version left out
    means the deck as it is now. "summary" is a one-line version to tell the
    person; list the actual cards when they ask what changed.
    """
    try:
        return history.diff_versions(name, from_version, to_version)
    except history.HistoryError as e:
        return _history_error(e)


@mcp.tool()
def deck_restore(name: str, version: int) -> dict:
    """
    Puts a deck back the way it was at `version` (from deck_history). The
    restore is saved as a new version, so it can itself be undone, and works
    on a deleted deck too, recreating it. Suggested swaps (including
    rejections) and the Moxfield link stay as they are now.

    This replaces the deck's current cards: show the person deck_diff from
    the current version to `version` and get their go-ahead first, unless
    they asked for that exact restore.
    """
    try:
        return history.restore_version(name, version)
    except history.HistoryError as e:
        return _history_error(e)


@mcp.tool()
def deck_checkpoint(name: str, label: str) -> dict:
    """
    Names the deck's current state ("before cutting to 100", "pre-rebuild")
    so it is kept for good -- ordinary versions are pruned after 100. Make
    one before a large rework, or when the person asks to save where the
    deck is now.
    """
    try:
        return history.checkpoint(name, label)
    except FileNotFoundError as e:
        return {"error": str(e)}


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
    csv_text: str | None = None,
    collection_name: str = DEFAULT_COLLECTION,
    csv_path: str | None = None,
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
        assert csv_text is not None, "checked above"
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
            "cn": row.get("Collector Number", "") or "",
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
    """Lists all stored collection names (e.g. your own plus any friends' collections you've
    imported) with unique-card and total-copy counts."""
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
        forget_collection_link(collection_name)
        return {"deleted": collection_name}
    return {"error": f"No collection named '{collection_name}'."}


# ---------------------------------------------------------------------
# Purchase list
# ---------------------------------------------------------------------

def _is_own_collection(collection_name: str) -> bool:
    """
    Whether a collection name refers to the person's own collection.

    Only their own collection is reduced by their own assembled decks -- a
    friend's collection is untouched by what this person has sleeved up.
    Compared through _collection_path so the same sanitizing that decides
    which file is read decides this too.
    """
    return _collection_path(collection_name) == _collection_path(DEFAULT_COLLECTION)


def _apply_commitments(needed: dict, have: dict, commitments: dict) -> tuple[dict, list[dict]]:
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
        if commitment and committed > 0:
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


def _write_friend_csv(rows: list, deck_name: str, friend_collection: str, out_dir: str | None = None) -> str | None:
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
    friend_collection: str | None = None,
    include_prices: bool = True,
    account_for_assembled: bool = True,
    account_for_orders: bool = True,
    include_sideboard: bool = False,
    write_friend_csv: bool = True,
    copy_tcgplayer_to_clipboard: bool = True,
    out_dir: str | None = None,
) -> dict:
    """
    Full purchasing workflow for a deck in one call. Compares the deck against
    your own collection (my_collection) and, if given, a friend's collection
    (friend_collection — the name you imported it under). Splits the gap into:
      - "own": cards you already have, nothing needed
      - "on_order": cards you don't have yet but already ordered and are
        still waiting on (see order_import_tcgplayer), each naming the
        seller and order number. They are taken out of the gap before the
        friend or TCGplayer is asked, so a card already in the mail is
        never bought twice. Pass account_for_orders=False to ignore orders.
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

    # Orders only ever describe cards on their way to MY collection.
    orders_applied = account_for_orders and _is_own_collection(my_collection)
    pending = {}
    if orders_applied:
        pending = order_store.on_order(order_store.collection_counts(_load_collection(my_collection)))

    from_friend, to_buy, on_order = [], [], []
    for key, info in needed.items():
        owned = available_mine.get(key, 0)
        gap = info["qty"] - owned
        if gap <= 0:
            continue
        coming = pending.get(order_store.order_card_key(info["name"]))
        if coming:
            take = min(gap, coming["qty"])
            on_order.append({
                "name": info["name"],
                "qty": take,
                "orders": [{"seller": o["seller"], "number": o["number"]} for o in coming["orders"]],
            })
            gap -= take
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

        def _apply_price(rows: list[dict]) -> float:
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
        "on_order": sorted(on_order, key=lambda m: m["name"]),
        "accounted_for_orders": orders_applied,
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
# Tokens
# ---------------------------------------------------------------------
TOKEN_SECTION_ORDER = ["White", "Blue", "Black", "Red", "Green", "Multicolor", "Colorless", "Emblem", "Helper"]

# Seconds between Scryfall requests in the token lookups. Scryfall's search
# and collection endpoints are limited to a few requests a second; 100ms
# spacing earned a 429 here.
SCRYFALL_SEARCH_DELAY = 0.5


def _scryfall_raw(identifiers: list) -> tuple:
    """
    Batched /cards/collection lookup returning Scryfall's full card objects
    (all_parts included, which _simplify_card drops). Accepts any identifier
    shape Scryfall does: {"name"}, {"id"}, {"set", "collector_number"}.

    Returns (cards, not_found, failed_batches). A failed batch is counted,
    not raised, so one bad request doesn't sink a whole token report --
    but the caller says so rather than presenting a short list as complete.
    """
    cards, not_found, failed = [], [], 0
    for i in range(0, len(identifiers), 75):
        if i:
            time.sleep(SCRYFALL_SEARCH_DELAY)
        try:
            res = requests.post(
                f"{SCRYFALL_BASE}/cards/collection",
                json={"identifiers": identifiers[i : i + 75]},
                headers=REQUEST_HEADERS,
                timeout=30,
            )
        except requests.RequestException:
            failed += 1
            continue
        if res.status_code == 429:
            # Keep going and Scryfall blocks the address; count the rest as failed.
            failed += len(range(i, len(identifiers), 75))
            break
        if not res.ok:
            failed += 1
            continue
        body = res.json()
        cards.extend(body.get("data", []))
        not_found.extend(body.get("not_found", []))
    return cards, not_found, failed


SCRYFALL_TOKEN_SEARCH_BATCH = 20


def _cheapest_paper_printings(oracle_ids: list) -> tuple:
    """
    The cheapest paper printing TCGplayer sells of each token, as
    ({oracle_id: {"tcgplayer_id", "price_usd", "set"}}, rate_limited).

    all_parts points at ONE printing of a token -- often the newest
    Commander product's, which TCGplayer frequently doesn't list on its own.
    Any printing with the same oracle id is the same token at the table, so
    for a box of one-each the cheapest buyable copy is the right one.

    Searches 20 tokens per query ("oracleid:a or oracleid:b ...") rather than
    one each: Scryfall's search endpoint is rate-limited well below its
    card endpoints, and one search per token got this tool a 429 with a
    warning that ignoring it leads to a network block. A 429 therefore stops
    the lookup outright; the caller reports the list as incomplete.
    """
    best, rate_limited = {}, False
    ids = [i for i in dict.fromkeys(oracle_ids) if i]
    for start in range(0, len(ids), SCRYFALL_TOKEN_SEARCH_BATCH):
        batch = ids[start : start + SCRYFALL_TOKEN_SEARCH_BATCH]
        url = f"{SCRYFALL_BASE}/cards/search"
        params = {"q": "(" + " or ".join(f"oracleid:{i}" for i in batch) + ") -is:digital",
                  "unique": "prints", "include_extras": "true", "order": "usd", "dir": "asc"}
        while url:
            time.sleep(SCRYFALL_SEARCH_DELAY)
            try:
                res = requests.get(url, params=params, headers=REQUEST_HEADERS, timeout=30)
            except requests.RequestException:
                break
            if res.status_code == 429:
                return best, True
            if not res.ok:
                break
            body = res.json()
            for c in body.get("data", []):
                oid = c.get("oracle_id") or (c.get("card_faces") or [{}])[0].get("oracle_id")
                if oid in best or not c.get("tcgplayer_id"):
                    continue
                # Results are cheapest first, but unpriced printings sort
                # last, so the first one seen with an id is the one to buy.
                best[oid] = {"tcgplayer_id": c["tcgplayer_id"], "set": c.get("set"),
                             "price_usd": (c.get("prices") or {}).get("usd")}
            url, params = (body.get("next_page"), None) if body.get("has_more") else (None, None)
    return best, rate_limited


def _write_token_csv(rows: list, out_dir: str | None) -> str:
    target = Path(out_dir).expanduser() if out_dir else Path.home() / "Downloads"
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"token_box_{time.strftime('%Y%m%d')}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["Owned", "Status", "Section", "Token", "P/T", "Colors", "Text", "Made by"])
        w.writeheader()
        for r in rows:
            w.writerow({
                "Owned": r["owned"],
                "Status": r["status"],
                "Section": r["section"],
                "Token": r["name"],
                "P/T": r["pt"],
                "Colors": r["colors"],
                "Text": r["text"],
                "Made by": "; ".join(f"{d}: {', '.join(cs)}" for d, cs in r["made_by"].items()),
            })
    return str(path)


@mcp.tool()
def deck_tokens(
    deck_names: list | None = None,
    collection_name: str = DEFAULT_COLLECTION,
    include_sideboard: bool = False,
    write_csv: bool = True,
    out_dir: str | None = None,
) -> dict:
    """
    Every distinct token and emblem your decks can make, one row each, and
    which of them you already own -- the checklist for a shared token box.

    Covers every saved deck unless deck_names narrows it. Tokens come from
    Scryfall's all_parts for each card in the mainboard (commander included;
    include_sideboard adds the sideboard). Printings of the same token
    collapse to one row; tokens that share a name but differ in size, color
    or text stay separate, because they are different cards in the box.
    Each row names the cards and decks that make it ("made_by").

    Ownership is read from collection_name (your own by default), matched by
    exact printing -- Scryfall id, or set + collector number -- never by name
    alone, since "Spirit" is four different tokens here and "Starscape
    Cleric" is also a card. A row is:
      - "have": you own at least one copy of that exact token
      - "missing": you don't
      - "check": you own something by that name that couldn't be pinned to
        a printing (an old CSV import with no collector numbers) -- look in
        the box before ordering
    Scanned tokens reach this through the collection: scan them into your
    Moxfield collection, pull it (moxfield_sync or moxfield_fetch_collection),
    then run this.

    "to_get" is the missing tokens (not emblems or the Copy helper), and
    "tcgplayer_share_url" prefills a TCGplayer cart with one of each by
    product id. Some tokens only exist digitally or have no product id;
    those come back under "no_product_id". A CSV of the whole list goes to
    ~/Downloads (or out_dir) as "csv_path" unless write_csv is False.

    Makes Scryfall requests (about one per 75 distinct cards) and never
    changes any deck or collection.
    """
    if deck_names:
        decks = {name: _load_deck_raw(name) for name in deck_names}
    else:
        decks = {}
        for path in sorted(DECKS_DIR.glob("*.json")):
            deck = json.loads(path.read_text())
            decks[deck.get("name", path.stem)] = deck

    deck_cards = {}
    for name, deck in decks.items():
        cards = list(deck.get("main", []))
        if include_sideboard:
            cards += deck.get("side", [])
        deck_cards[name] = sorted({_primary_face(c["name"]) for c in cards if c.get("name")})

    all_names = sorted({n for names in deck_cards.values() for n in names})
    cards, not_found, failed = _scryfall_raw([{"name": n} for n in all_names])
    by_name = {}
    for c in cards:
        by_name[c["name"].lower()] = c
        by_name[_primary_face(c["name"]).lower()] = c

    # token printing id -> {deck: {card names that make it}}
    makers = {}
    for deck_name, names in deck_cards.items():
        for n in names:
            card = by_name.get(n.lower())
            if not card:
                continue
            for part in card.get("all_parts") or []:
                is_emblem = (part.get("type_line") or "").startswith("Emblem")
                if part.get("component") != "token" and not is_emblem:
                    continue
                if part.get("id") == card.get("id"):
                    continue
                makers.setdefault(part["id"], {}).setdefault(deck_name, set()).add(n)

    token_cards, _, token_failed = _scryfall_raw([{"id": i} for i in sorted(makers)])
    failed += token_failed

    groups = {}
    for t in token_cards:
        key = token_tools.identity(t)
        g = groups.setdefault(key, {
            "card": t, "made_by": {}, "tcgplayer_id": None,
            "oracle_id": t.get("oracle_id") or (t.get("card_faces") or [{}])[0].get("oracle_id"),
        })
        for deck_name, names in makers.get(t["id"], {}).items():
            g["made_by"].setdefault(deck_name, set()).update(names)
        if not g["tcgplayer_id"] and t.get("tcgplayer_id") and not t.get("digital"):
            g["tcgplayer_id"] = t["tcgplayer_id"]

    # --- ownership, by exact printing -----------------------------------
    wanted_names = {(g["card"].get("name") or "").lower() for g in groups.values()}
    wanted_names |= {_primary_face(n) for n in wanted_names}
    lookups, unresolved_names = [], set()
    for entry in _load_collection(collection_name):
        entry_name = (entry.get("name") or "").lower()
        if entry_name not in wanted_names:
            continue
        printings = entry.get("printings") or []
        if not printings:
            unresolved_names.add(entry_name)
        for p in printings:
            if "is_token" in p and not p["is_token"]:
                continue  # the card, not the token (Starscape Cleric)
            qty = int(p.get("qty", 0) or 0)
            if p.get("scryfall_id"):
                lookups.append(({"id": p["scryfall_id"]}, qty))
            elif p.get("set") and p.get("cn"):
                lookups.append(({"set": p["set"], "collector_number": str(p["cn"])}, qty))
            else:
                unresolved_names.add(entry_name)

    owned = {}
    if lookups:
        resolved, _, owned_failed = _scryfall_raw([ident for ident, _ in lookups])
        failed += owned_failed
        by_id = {c["id"]: c for c in resolved}
        by_set_cn = {(c.get("set", "").lower(), str(c.get("collector_number"))): c for c in resolved}
        for ident, qty in lookups:
            card = by_id.get(ident["id"]) if "id" in ident else by_set_cn.get(
                (ident["set"].lower(), ident["collector_number"]))
            if card and token_tools.is_token(card):
                key = token_tools.identity(card)
                owned[key] = owned.get(key, 0) + qty

    # --- report -----------------------------------------------------------
    rows = []
    for key, g in groups.items():
        info = token_tools.describe(g["card"])
        have = owned.get(key, 0)
        name = (info["name"] or "").lower()
        if have:
            status = "have"
        elif name in unresolved_names or _primary_face(name) in unresolved_names:
            status = "check"
        else:
            status = "missing"
        section = ({"emblem": "Emblem", "helper": "Helper"}.get(info["kind"])
                   or token_tools.color_section(info["colors"]))
        rows.append({
            **info,
            "section": section,
            "made_by": {d: sorted(cs) for d, cs in sorted(g["made_by"].items())},
            "owned": have,
            "status": status,
            "tcgplayer_id": g["tcgplayer_id"],
            "oracle_id": g["oracle_id"],
        })
    rows.sort(key=lambda r: (TOKEN_SECTION_ORDER.index(r["section"]), r["name"] or "", r["pt"]))

    to_get = [r for r in rows if r["status"] == "missing" and r["kind"] == "token"]
    # Only for what's being bought, not the whole list.
    cheapest, rate_limited = _cheapest_paper_printings([r["oracle_id"] for r in to_get])
    for r in to_get:
        found = cheapest.get(r["oracle_id"])
        if found:
            r["tcgplayer_id"] = found["tcgplayer_id"]
            r["price_usd"] = found["price_usd"]
            r["buy_set"] = found["set"]
    with_id = [r for r in to_get if r["tcgplayer_id"]]
    share_url = None
    if with_id:
        share_url = TCGPLAYER_MASS_ENTRY_URL + "&c=" + urllib.parse.quote(
            "||".join(f"1-{r['tcgplayer_id']}" for r in with_id), safe="")

    def _count(**match) -> int:
        return sum(all(r[k] == v for k, v in match.items()) for r in rows)

    result = {
        "decks": list(decks),
        "collection": collection_name,
        "distinct_tokens": _count(kind="token"),
        "emblems": _count(kind="emblem"),
        "helpers": _count(kind="helper"),
        "have": _count(status="have"),
        "missing": _count(status="missing"),
        "check": _count(status="check"),
        "tokens": rows,
        "to_get": [
            {"name": r["name"], "pt": r["pt"], "colors": r["colors"], "price_usd": r.get("price_usd")}
            for r in to_get
        ],
        "to_get_estimated_usd": round(sum(float(r.get("price_usd") or 0) for r in to_get), 2),
        "tcgplayer_share_url": share_url,
        "no_product_id": [f"{r['name']} {r['pt']}".strip() for r in to_get if not r["tcgplayer_id"]],
        "cards_not_found": sorted(x.get("name", "") for x in not_found if x.get("name")),
        "csv_path": _write_token_csv(rows, out_dir) if write_csv and rows else None,
    }
    warnings = []
    if failed:
        warnings.append(f"{failed} Scryfall request(s) failed, so the token list is incomplete.")
    if rate_limited:
        warnings.append("Scryfall rate-limited the price lookup, so some tokens lack a product "
                        "id. Wait a minute before running this again.")
    if warnings:
        result["warning"] = " ".join(warnings) + " Don't order from it until a clean run."
    return result


# ---------------------------------------------------------------------
# Order tracking
# ---------------------------------------------------------------------
# Arrival is read off the collection, not off carriers: most TCGplayer
# packages ship untracked, and the person logs cards in Moxfield as they
# open the mail anyway. See deckforge_shared/orders.py for why a batch keeps
# a baseline snapshot rather than looking at what is owned.

def _refresh_own_collection() -> dict:
    """
    Re-pulls the person's own collection from the Moxfield link it was last
    fetched from, so an order check reads what they logged a minute ago
    rather than whatever was on disk.

    Never raises: a failed pull leaves the stored collection in place and
    the caller reports that the check ran on it, with how old it is.
    """
    source = collection_source(DEFAULT_COLLECTION)
    if not source:
        return {
            "refreshed": False,
            "reason": "Your collection has no Moxfield link recorded. Run moxfield_sync "
                      "with your username once, or import a fresh CSV, then check again.",
        }
    try:
        result = moxfield_fetch_collection(source["source"], DEFAULT_COLLECTION)
    except (requests.RequestException, ValueError) as exc:
        return {
            "refreshed": False,
            "reason": f"Moxfield pull failed ({type(exc).__name__}: {exc}); checked against the stored copy.",
        }
    out = {"refreshed": True, "total_copies": result["total_copies"]}
    if result.get("warning"):
        out["warning"] = result["warning"]
    return out


def _collection_updated_at(collection_name: str) -> str | None:
    path = _collection_path(collection_name)
    if not path.exists():
        return None
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(path.stat().st_mtime))


@mcp.tool()
def order_import_tcgplayer(
    text: str | None = None,
    text_path: str | None = None,
    batch_name: str | None = None,
    refresh_collection: bool = True,
    baseline_collection: str | None = None,
) -> dict:
    """
    Records TCGplayer orders so their arrival can be tracked with
    order_status, and so purchase_plan stops listing cards already ordered.

    Give it the text of the order-history page
    (https://store.tcgplayer.com/myaccount/orderhistory), either as text or,
    for anything longer than a page, as text_path to a file holding it.
    Several pages pasted one after another are fine; an order that appears
    twice is read once. TCGplayer shows 10 orders per page (?PageNumber=2,
    3, ...), so a big cart needs every page -- compare "orders_added" to the
    "Viewing 1 - 10 of N" line on the page.

    batch_name defaults to the earliest order date (e.g. "2026-09-22").
    Importing into a batch that already exists ADDS any new orders to it and
    leaves its baseline alone, so a late order or a missed page can be
    added afterwards.

    A new batch snapshots your own collection as its baseline: arrival is
    measured as copies gained since then. That is why refresh_collection
    (default True) re-pulls the collection from Moxfield first -- a stale
    snapshot makes cards logged before the order look like arrivals. Record
    orders BEFORE logging any of them. If some have already been logged,
    pass baseline_collection naming a stored collection saved from before
    they arrived, and it is used as the baseline instead.

    Never logs in to TCGplayer and never contacts it.
    """
    if text_path:
        text = Path(text_path).expanduser().read_text(encoding="utf-8")
    if not text or not text.strip():
        raise ValueError("Pass the order-history page text as text or text_path.")

    parsed = order_store.parse_order_history(text)
    if not parsed["orders"]:
        return {
            "error": "No orders found in that text. It should be the order-history page, "
                     "including the ORDER DATE / ORDER NUMBER headings.",
            "warnings": parsed["warnings"],
        }

    batch_name = (batch_name or "").strip() or min(o["date"] for o in parsed["orders"])
    try:
        batch = order_store.load_batch(batch_name)
    except FileNotFoundError:
        batch = None
    created = batch is None

    refresh = None
    if batch is None:
        if baseline_collection:
            source_name = baseline_collection
            if not _collection_path(source_name).exists():
                raise ValueError(f"No stored collection named '{source_name}' to use as the baseline.")
        else:
            source_name = DEFAULT_COLLECTION
            if refresh_collection:
                refresh = _refresh_own_collection()
        batch = order_store.new_batch(batch_name, [], _load_collection(source_name))
        batch["baseline_from"] = source_name

    known = {o["number"] for o in batch["orders"]}
    added = [o for o in parsed["orders"] if o["number"] not in known]
    batch["orders"].extend(added)
    order_store.save_batch(batch)

    result = {
        "batch": batch["batch"],
        "created": created,
        "orders_added": len(added),
        "orders_already_recorded": len(parsed["orders"]) - len(added),
        "orders_in_batch": len(batch["orders"]),
        "cards_added": sum(i["qty"] for o in added for i in o["items"]),
        "added_with_tracking": sum(1 for o in added if o["tracking"]),
        "added_total_usd": round(sum(o["total"] or 0 for o in added), 2),
        "warnings": parsed["warnings"],
    }
    if created:
        result["baseline_from"] = batch["baseline_from"]
        result["baseline_collection_updated_at"] = _collection_updated_at(batch["baseline_from"])
        if refresh is not None:
            result["collection_refresh"] = refresh
    return result


@mcp.tool()
def order_status(batch_name: str | None = None, refresh_collection: bool = True) -> dict:
    """
    Which recorded orders have arrived. Checks one batch, or every batch
    when batch_name is omitted.

    Pulls your own collection from Moxfield first (refresh_collection), then
    matches every copy gained since the batch's baseline to an ordered card.
    Each order comes back "arrived", "partial" or "outstanding"; outstanding
    and partial ones list the cards still missing, with the seller and
    tracking number to chase. "newly_arrived" names the orders that arrived
    since the previous check, which is usually the headline.

    Two lists need a human look rather than an action:
      - "unmatched_gains": cards gained since the baseline that are in no
        order -- a friend's cards, a local buy, or a typo while logging.
      - "fewer_than_baseline": cards the collection now holds fewer of --
        almost always a row deleted by accident while logging.
    "shared_cards" names cards in more than one order; when only some
    copies have arrived, which package they came in is a guess.

    Batches are checked independently against their own baselines. With two
    open batches that ordered the same card, one arriving copy counts
    toward both.
    """
    refresh = _refresh_own_collection() if refresh_collection else {"refreshed": False, "reason": "not requested"}
    entries = _load_collection(DEFAULT_COLLECTION)
    current = order_store.collection_counts(entries)
    display = {order_store.order_card_key(e["name"]): e["name"] for e in entries}

    batches = [order_store.load_batch(batch_name)] if batch_name else order_store.list_batches()
    if not batches:
        return {"error": "No orders recorded yet. Use order_import_tcgplayer first."}

    reports = []
    for batch in batches:
        status = order_store.batch_status(batch, current)
        previous = batch.get("last_states") or {}
        newly = [
            o for o in status["orders"]
            if o["state"] == order_store.ARRIVED and previous.get(o["number"]) != order_store.ARRIVED
        ]
        counts = {s: sum(o["state"] == s for o in status["orders"])
                  for s in (order_store.ARRIVED, order_store.PARTIAL, order_store.OUTSTANDING)}
        ordered = sum(r["qty"] for o in status["orders"] for r in o["received"] + o["missing"])
        received = sum(r["qty"] for o in status["orders"] for r in o["received"])
        reports.append({
            "batch": batch["batch"],
            "previous_check": batch.get("last_checked_at"),
            "orders": len(status["orders"]),
            **counts,
            "cards_received": received,
            "cards_ordered": ordered,
            "newly_arrived": [{"seller": o["seller"], "number": o["number"]} for o in newly],
            "arrived_orders": [
                {"seller": o["seller"], "number": o["number"], "total": o["total"]}
                for o in status["orders"] if o["state"] == order_store.ARRIVED
            ],
            "waiting": sorted(
                (o for o in status["orders"] if o["state"] != order_store.ARRIVED),
                key=lambda o: -(o["total"] or 0),
            ),
            "unmatched_gains": [
                {"name": display.get(g["key"], g["key"]), "qty": g["qty"]} for g in status["unmatched_gains"]
            ],
            "fewer_than_baseline": [
                {"name": display.get(g["key"], g["key"]), "qty": g["qty"]} for g in status["fewer_than_baseline"]
            ],
            "shared_cards": status["shared_cards"],
        })
        batch["last_checked_at"] = order_store.now_iso()
        batch["last_states"] = {o["number"]: o["state"] for o in status["orders"]}
        order_store.save_batch(batch)

    return {
        "collection_refresh": refresh,
        "collection_updated_at": _collection_updated_at(DEFAULT_COLLECTION),
        "batches": reports,
    }


@mcp.tool()
def order_list() -> list:
    """Lists recorded order batches with order/card counts and, from the last order_status
    check, how many had arrived."""
    out = []
    for batch in order_store.list_batches():
        states = list((batch.get("last_states") or {}).values())
        out.append({
            "batch": batch["batch"],
            "created_at": batch.get("created_at"),
            "orders": len(batch["orders"]),
            "cards": sum(i["qty"] for o in batch["orders"] for i in o["items"]),
            "total_usd": round(sum(o.get("total") or 0 for o in batch["orders"]), 2),
            "last_checked_at": batch.get("last_checked_at"),
            "arrived_at_last_check": states.count(order_store.ARRIVED) if states else None,
        })
    return out


@mcp.tool()
def order_delete(batch_name: str) -> dict:
    """
    Deletes a recorded order batch, once everything in it has arrived or it
    no longer matters. Its baseline goes with it and can't be rebuilt, so
    only do this when the person asks.
    """
    if order_store.delete_batch(batch_name):
        return {"deleted": batch_name}
    return {"error": f"No order batch named '{batch_name}'."}


# ---------------------------------------------------------------------
# Web GUI
# ---------------------------------------------------------------------
WEB_BACKEND_DIR = Path(__file__).resolve().parent.parent / "deckforge_web" / "backend"
WEB_BACKEND_VENV_PYTHON = WEB_BACKEND_DIR / "venv" / "bin" / "python3"
WEB_GUI_HOST = "127.0.0.1"
WEB_GUI_PORT = 8420
WEB_GUI_URL = f"http://{WEB_GUI_HOST}:{WEB_GUI_PORT}"
WEB_GUI_LOG = CACHE_DIR / "web_gui.log"  # machine-local, not synced data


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

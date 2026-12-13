"""Where the cards in a deck would come from: owned, on order, a friend, or a shop."""

import json
from collections.abc import Callable

from deckforge_shared import orders
from deckforge_shared.decklist_text import _primary_face
from deckforge_shared.storage import (
    COLLECTIONS_DIR,
    DECKS_DIR,
    _deck_path,
    _load_collection,
    _load_deck_raw,
)

FRIEND_PREFIX = "friend_"

# Basic lands are never treated as tied up in an assembled deck: nobody
# tracks which physical Island is sleeved where, and a collection's basic
# count is not a real constraint on building another deck.
BASIC_LAND_NAMES = frozenset(
    name.lower()
    for base in ("Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes")
    for name in (base, f"Snow-Covered {base}")
)


def _assembled_commitments(exclude_deck_name: str, include_side: bool = True) -> dict:
    """
    Cards tied up in physically assembled decks, keyed by lowercase primary
    face name: {"name", "qty" (total copies committed), "decks": {name: qty}}.

    The deck being planned is excluded -- a deck must never count against
    itself, or marking a built deck assembled would make every card in it
    look missing. Exclusion is by deck file path, so it holds regardless of
    how the caller spelled the deck name. Basic lands are skipped.

    include_side=False leaves out sideboards, which for Commander decks are
    maybeboards whose cards aren't sleeved anywhere.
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
        for c in deck.get("main", []) + (deck.get("side", []) if include_side else []):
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


def _counts(entries: list) -> dict[str, int]:
    out: dict[str, int] = {}
    for e in entries:
        key = _primary_face(str(e.get("name", ""))).lower()
        out[key] = out.get(key, 0) + int(e.get("qty", 0) or 0)
    return out


def friend_name(collection_name: str) -> str:
    """How a friend's collection is shown: friend_mary_ann is Mary Ann."""
    return collection_name.removeprefix(FRIEND_PREFIX).replace("_", " ").title()


def _friend_counts() -> dict[str, dict[str, int]]:
    """{display name: {card key: copies}} for every friend's collection."""
    return {
        friend_name(path.stem): _counts(_load_collection(path.stem))
        for path in sorted(COLLECTIONS_DIR.glob(f"{FRIEND_PREFIX}*.json"))
    }


# Best first.
STATUSES = ("owned", "in_use", "ordered", "friend", "buy")


def card_sources(deck_name: str) -> Callable[[str, int, bool], dict[str, str]]:
    """
    A lookup of where copies of a card would come from for this deck, as
    {"status", "detail"}, given its name, the copies needed, and whether
    they're already sleeved in the deck.

    status, best source first: "owned" (a copy is free), "in_use" (all of
    them are in other built decks), "ordered", "friend", or "buy".
    """
    entries = _load_collection()
    mine = _counts(entries)
    friends = _friend_counts()
    commitments = _assembled_commitments(deck_name, include_side=False)
    pending = orders.on_order(orders.collection_counts(entries))

    def source(name: str, needed: int, sleeved_here: bool) -> dict[str, str]:
        key = _primary_face(name).lower()
        if key in BASIC_LAND_NAMES:
            return {"status": "owned", "detail": "Basic land"}
        owned = mine.get(key, 0)
        held = commitments.get(key)
        free = owned - min(owned, held["qty"]) if held and not sleeved_here else owned
        if free >= needed:
            return {"status": "owned", "detail": f"You own {owned}"}

        lenders = [f"{who} has {have[key]}" for who, have in friends.items() if have.get(key)]
        if held and owned >= needed:
            copies = "copy is" if owned == 1 else "copies are"
            detail = f"Your {copies} in {', '.join(sorted(held['decks']))}"
            return {"status": "in_use", "detail": ". ".join([detail, *lenders])}
        coming = pending.get(orders.order_card_key(name))
        if coming and free + coming["qty"] >= needed:
            sellers = ", ".join(sorted({o["seller"] for o in coming["orders"]}))
            return {"status": "ordered", "detail": f"On order from {sellers}"}
        short = [f"You own {owned} of {needed}"] if owned else []
        if any(free + have.get(key, 0) >= needed for have in friends.values()):
            return {"status": "friend", "detail": ". ".join([*short, *lenders])}
        return {
            "status": "buy",
            "detail": ". ".join(
                [*short, *lenders, "You'd need to buy more" if short or lenders else "You'd need to buy this"]
            ),
        }

    return source


def deck_availability(deck_name: str) -> dict[str, dict[str, dict[str, str]]]:
    """{"main" | "side": {card name: {"status", "detail"}}} for a saved deck."""
    deck = _load_deck_raw(deck_name)
    source = card_sources(deck_name)
    built = bool(deck.get("assembled"))
    in_main: dict[str, int] = {}
    out: dict[str, dict[str, dict[str, str]]] = {"main": {}, "side": {}}
    for card in deck.get("main") or []:
        in_main[card["name"]] = card["qty"]
        out["main"][card["name"]] = source(card["name"], card["qty"], built)
    for card in deck.get("side") or []:
        needed = card["qty"] + in_main.get(card["name"], 0)
        out["side"][card["name"]] = source(card["name"], needed, False)
    return out

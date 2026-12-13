"""
What to borrow from a friend: every card in any deck, or being considered for
one, that the person can't take from their own free copies and the friend owns.

Cards the person cuts from a friend's list are saved in
wishlists/<collection>.json as {"cut": [card names]}.
"""

import json
from pathlib import Path

from deckforge_shared.availability import FRIEND_PREFIX, _counts, deck_availability, friend_name
from deckforge_shared.decklist_text import _primary_face
from deckforge_shared.storage import COLLECTIONS_DIR, DATA_DIR, DECKS_DIR, _collection_path, _load_collection

WISHLISTS_DIR = DATA_DIR / "wishlists"
WISHLISTS_DIR.mkdir(parents=True, exist_ok=True)

# A copy of your own sleeved in another built deck counts: borrowing saves pulling it out.
BORROWABLE = ("friend", "in_use")


class UnknownFriend(LookupError):
    """There's no friend's collection by that name."""


def friends() -> list[dict[str, str]]:
    return [
        {"key": path.stem, "name": friend_name(path.stem)}
        for path in sorted(COLLECTIONS_DIR.glob(f"{FRIEND_PREFIX}*.json"))
    ]


def _key(name: str) -> str:
    return _primary_face(name).strip().lower()


def _cut_path(friend: str) -> Path:
    return WISHLISTS_DIR / _collection_path(friend).name


def _load_cut(friend: str) -> list[str]:
    path = _cut_path(friend)
    return json.loads(path.read_text()).get("cut", []) if path.exists() else []


def set_cut(friend: str, card: str, cut: bool) -> None:
    """Takes a card off a friend's list, or puts it back."""
    _check(friend)
    kept = [name for name in _load_cut(friend) if _key(name) != _key(card)]
    _cut_path(friend).write_text(json.dumps({"cut": kept + [card] if cut else kept}, indent=2))


def _check(friend: str) -> None:
    if not friend.startswith(FRIEND_PREFIX) or not _collection_path(friend).exists():
        raise UnknownFriend(f"No friend's collection named '{friend}'.")


def friend_wishlist(friend: str) -> dict:
    """
    {"friend", "cards", "cut"}: each card is {"name", "friend_copies", "wants"},
    with one want per deck board that needs it: {"deck", "board" ("main" or
    "side", the cards being considered), "qty", "built", "status", "detail"}.
    """
    _check(friend)
    lendable = _counts(_load_collection(friend))
    found: dict[str, dict] = {}
    for path in sorted(DECKS_DIR.glob("*.json")):
        deck = json.loads(path.read_text())
        name = deck.get("name", path.stem)
        sources = deck_availability(name)
        for board in ("main", "side"):
            for line in deck.get(board) or []:
                source = sources[board][line["name"]]
                key = _key(line["name"])
                if source["status"] not in BORROWABLE or not lendable.get(key):
                    continue
                card = found.setdefault(key, {"name": line["name"], "friend_copies": lendable[key], "wants": []})
                card["wants"].append(
                    {
                        "deck": name,
                        "board": board,
                        "qty": line["qty"],
                        "built": bool(deck.get("assembled")),
                        **source,
                    }
                )
    cut = {_key(name) for name in _load_cut(friend)}
    ordered = sorted(found.values(), key=lambda c: c["name"].lower())
    return {
        "friend": friend_name(friend),
        "cards": [c for c in ordered if _key(c["name"]) not in cut],
        "cut": [c for c in ordered if _key(c["name"]) in cut],
    }

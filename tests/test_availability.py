"""Where each card in a deck would come from: the symbols the deck editor shows."""

import pytest

from deckforge_shared import availability
from deckforge_shared.availability import deck_availability


@pytest.fixture(autouse=True)
def _clean(store):
    for directory in (store.DECKS_DIR, store.COLLECTIONS_DIR):
        for path in directory.glob("*.json"):
            path.unlink()


def cards(*pairs):
    return [{"name": n, "qty": q} for n, q in pairs]


def deck(store, name="D", main=(), side=(), assembled=False):
    data = {"name": name, "main": cards(*main), "side": cards(*side), "theme": ""}
    if assembled:
        data["assembled"] = True
    store._save_deck_raw(name, data)


def own(store, *pairs, collection="default"):
    store._save_collection(cards(*pairs), collection)


def main_card(name, deck_name="D"):
    return deck_availability(deck_name)["main"][name]


def test_owned(store):
    own(store, ("Sol Ring", 1))
    deck(store, main=[("Sol Ring", 1)])
    assert main_card("Sol Ring") == {"status": "owned", "detail": "You own 1"}


def test_matches_by_front_face(store):
    own(store, ("Front", 1))
    deck(store, main=[("Front // Back", 1)])
    assert main_card("Front // Back")["status"] == "owned"


def test_buy(store):
    deck(store, main=[("Sol Ring", 1)])
    assert main_card("Sol Ring") == {"status": "buy", "detail": "You'd need to buy this"}


def test_friend(store):
    own(store, ("Sol Ring", 2), collection="friend_chad")
    deck(store, main=[("Sol Ring", 1)])
    assert main_card("Sol Ring") == {"status": "friend", "detail": "Chad has 2"}


def test_copy_in_another_built_deck_also_names_friends(store):
    own(store, ("Sol Ring", 1))
    own(store, ("Sol Ring", 3), collection="friend_chad")
    deck(store, "Other", main=[("Sol Ring", 1)], assembled=True)
    deck(store, main=[("Sol Ring", 1)])
    assert main_card("Sol Ring") == {
        "status": "in_use",
        "detail": "Your copy is in Other. Chad has 3",
    }


def test_a_spare_copy_beats_one_in_another_deck(store):
    own(store, ("Sol Ring", 2))
    deck(store, "Other", main=[("Sol Ring", 1)], assembled=True)
    deck(store, main=[("Sol Ring", 1)])
    assert main_card("Sol Ring")["status"] == "owned"


def test_another_decks_maybeboard_does_not_hold_a_copy(store):
    own(store, ("Sol Ring", 1))
    deck(store, "Other", side=[("Sol Ring", 1)], assembled=True)
    deck(store, main=[("Sol Ring", 1)])
    assert main_card("Sol Ring")["status"] == "owned"


def test_a_built_decks_own_cards_are_owned_even_if_another_built_deck_wants_them(store):
    own(store, ("Sol Ring", 1))
    deck(store, "Other", main=[("Sol Ring", 1)], assembled=True)
    deck(store, main=[("Sol Ring", 1)], assembled=True)
    assert main_card("Sol Ring")["status"] == "owned"


def test_basic_lands_are_always_owned(store):
    deck(store, main=[("Swamp", 28)])
    assert main_card("Swamp") == {"status": "owned", "detail": "Basic land"}


def test_owning_too_few_copies(store):
    own(store, ("Rat", 1))
    deck(store, main=[("Rat", 3)])
    assert main_card("Rat") == {"status": "buy", "detail": "You own 1 of 3. You'd need to buy more"}


def test_a_friend_with_too_few_copies_is_still_named(store):
    own(store, ("Rat", 1), collection="friend_chad")
    deck(store, main=[("Rat", 3)])
    assert main_card("Rat")["detail"] == "Chad has 1. You'd need to buy more"


def test_every_friend_with_a_copy_is_named(store):
    own(store, ("Rat", 1), collection="friend_chad")
    own(store, ("Rat", 2), collection="friend_alex")
    deck(store, main=[("Rat", 1)])
    assert main_card("Rat") == {"status": "friend", "detail": "Alex has 2. Chad has 1"}


def test_sideboard_copy_is_on_top_of_the_mainboard_one(store):
    own(store, ("Rat", 1))
    deck(store, main=[("Rat", 1)], side=[("Rat", 1)])
    both = deck_availability("D")
    assert both["main"]["Rat"]["status"] == "owned"
    assert both["side"]["Rat"]["status"] == "buy"


def test_on_order(store, monkeypatch):
    monkeypatch.setattr(
        availability.orders,
        "on_order",
        lambda counts: {
            "sol ring": {"qty": 1, "orders": [{"seller": "CardShop"}]},
        },
    )
    deck(store, main=[("Sol Ring", 1)])
    assert main_card("Sol Ring") == {"status": "ordered", "detail": "On order from CardShop"}


def test_unknown_deck(store):
    with pytest.raises(FileNotFoundError):
        deck_availability("nope")

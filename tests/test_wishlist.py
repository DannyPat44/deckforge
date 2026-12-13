"""What to borrow from a friend: every card a deck wants that they can lend."""

import pytest

from deckforge_shared import wishlist


@pytest.fixture(autouse=True)
def _clean(store):
    for directory in (store.DECKS_DIR, store.COLLECTIONS_DIR, wishlist.WISHLISTS_DIR):
        for path in directory.glob("*.json"):
            path.unlink()


def cards(*pairs):
    return [{"name": n, "qty": q} for n, q in pairs]


def deck(store, name, main=(), side=(), assembled=True):
    data = {"name": name, "main": cards(*main), "side": cards(*side), "theme": ""}
    if assembled:
        data["assembled"] = True
    store._save_deck_raw(name, data)


def own(store, *pairs, collection="default"):
    store._save_collection(cards(*pairs), collection)


def wanted(friend="friend_chad"):
    return {c["name"]: c for c in wishlist.friend_wishlist(friend)["cards"]}


def test_lists_what_any_deck_or_considering_list_could_borrow(store):
    own(store, ("Sol Ring", 1), ("Owned", 1))
    own(store, ("Lent", 2), ("Maybe", 1), ("Sol Ring", 3), ("Owned", 1), ("Swamp", 9), collection="friend_chad")
    deck(store, "Built", main=[("Lent", 1), ("Sol Ring", 1), ("Owned", 1), ("Swamp", 9), ("Nobody", 1)])
    deck(store, "Loose", main=[("Lent", 1)], side=[("Maybe", 1)], assembled=False)
    deck(store, "Other", main=[("Sol Ring", 1)], assembled=False)

    cards_ = wanted()
    assert sorted(cards_) == ["Lent", "Maybe", "Sol Ring"]
    assert cards_["Lent"]["friend_copies"] == 2
    assert [(w["deck"], w["board"], w["built"]) for w in cards_["Lent"]["wants"]] == [
        ("Built", "main", True),
        ("Loose", "main", False),
    ]
    assert cards_["Maybe"]["wants"][0]["board"] == "side"
    assert [(w["deck"], w["status"]) for w in cards_["Sol Ring"]["wants"]] == [("Other", "in_use")]


def test_only_this_friends_cards(store):
    own(store, ("Lent", 1), collection="friend_chad")
    own(store, ("Other Lent", 1), collection="friend_alex")
    deck(store, "D", main=[("Lent", 1), ("Other Lent", 1)])
    assert sorted(wanted()) == ["Lent"]
    assert sorted(wanted("friend_alex")) == ["Other Lent"]


def test_matches_two_sided_cards_by_front_face(store):
    own(store, ("Front", 1), collection="friend_chad")
    deck(store, "D", main=[("Front // Back", 1)])
    assert sorted(wanted()) == ["Front // Back"]


def test_cut_cards_are_remembered_and_can_come_back(store):
    own(store, ("Lent", 1), ("Kept", 1), collection="friend_chad")
    deck(store, "D", main=[("Lent", 1), ("Kept", 1)])

    wishlist.set_cut("friend_chad", "Lent", True)
    result = wishlist.friend_wishlist("friend_chad")
    assert [c["name"] for c in result["cards"]] == ["Kept"]
    assert [c["name"] for c in result["cut"]] == ["Lent"]

    wishlist.set_cut("friend_chad", "lent", False)
    result = wishlist.friend_wishlist("friend_chad")
    assert [c["name"] for c in result["cards"]] == ["Kept", "Lent"]
    assert result["cut"] == []


def test_unknown_friend(store):
    with pytest.raises(wishlist.UnknownFriend):
        wishlist.friend_wishlist("friend_nobody")
    with pytest.raises(wishlist.UnknownFriend):
        wishlist.friend_wishlist("default")


def test_friends_are_named_from_their_collections(store):
    own(store, ("X", 1), collection="friend_chad")
    own(store, ("X", 1), collection="friend_mary_ann")
    own(store, ("X", 1))
    assert wishlist.friends() == [
        {"key": "friend_chad", "name": "Chad"},
        {"key": "friend_mary_ann", "name": "Mary Ann"},
    ]

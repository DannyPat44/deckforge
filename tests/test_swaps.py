"""Suggested swaps, and the guarantee that only "make" touches the mainboard."""

import copy

import pytest

from deckforge_shared import swaps
from deckforge_shared.swaps import SwapError


@pytest.fixture
def deck():
    return {
        "name": "D",
        "commander": "Boss",
        "main": [
            {"name": "Boss", "qty": 1},
            {"name": "Old", "qty": 1, "tags": ["ramp"]},
            {"name": "Older", "qty": 1},
            {"name": "Swamp", "qty": 10},
        ],
        "side": [{"name": "New", "qty": 1, "tags": ["draw"]}],
    }


def line(deck, board, name):
    return next((c for c in deck[board] if c["name"] == name), None)


def names(deck, board="main"):
    return {c["name"]: c["qty"] for c in deck[board]}


def test_propose_tags_the_cut_and_leaves_the_mainboard_alone(deck):
    before = names(deck)
    swaps.propose(deck, "Old", "Fresh", " cheaper ")
    assert names(deck) == before
    assert line(deck, "main", "Old")["tags"] == ["ramp", "swap-out"]
    assert line(deck, "side", "Fresh") == {"name": "Fresh", "qty": 1}
    assert swaps.current_swaps(deck) == [
        {"out": "Old", "in": "Fresh", "reason": "cheaper", "status": "proposed"}
    ]


def test_a_basic_land_needs_no_sideboard_copy(deck):
    swaps.propose(deck, "Old", "Swamp")
    assert line(deck, "side", "Swamp") is None
    swaps.make(deck, "Old", "Swamp")
    assert names(deck)["Swamp"] == 11
    assert "Old" not in names(deck)


@pytest.mark.parametrize("out, new", [("Missing", "New"), ("Boss", "New"), ("Old", "Older")])
def test_propose_refuses_impossible_swaps_and_changes_nothing(deck, out, new):
    before = copy.deepcopy(deck)
    with pytest.raises(SwapError):
        swaps.propose(deck, out, new)
    assert deck == before


def test_partner_commanders_cannot_be_cut(deck):
    deck["commander"] = ["Boss", "Older"]
    with pytest.raises(SwapError):
        swaps.propose(deck, "Older", "New")


def test_a_new_proposal_replaces_the_last_one_for_that_card(deck):
    swaps.propose(deck, "Old", "New")
    swaps.propose(deck, "Old", "Fresh")
    assert [s["in"] for s in swaps.current_swaps(deck)] == ["Fresh"]


def test_one_card_cannot_replace_two(deck):
    swaps.propose(deck, "Old", "New")
    with pytest.raises(SwapError, match="already replacing Old"):
        swaps.propose(deck, "Older", "New")


def test_rejecting_is_remembered(deck):
    swaps.propose(deck, "Old", "New")
    swaps.reject(deck, "Old", "New", "too slow")
    assert line(deck, "side", "New"), "still being considered"
    assert "swap-out" in line(deck, "main", "Old")["tags"], "the cut still needs a replacement"
    with pytest.raises(SwapError, match="too slow"):
        swaps.propose(deck, "Old", "New")
    swaps.propose(deck, "Old", "New", reconsider=True)
    assert [s["status"] for s in swaps.current_swaps(deck)] == ["proposed"]


def test_rejecting_a_cut_keeps_the_card(deck):
    swaps.propose(deck, "Old", "New")
    swaps.reject(deck, "Old", None, "pet card")
    assert line(deck, "main", "Old")["tags"] == ["ramp"]
    assert swaps.current_swaps(deck) == [
        {"out": "Old", "in": None, "reason": "pet card", "status": "rejected"}
    ]
    with pytest.raises(SwapError, match="pet card"):
        swaps.propose(deck, "Old", "Fresh")
    swaps.forget(deck, "Old", None)
    swaps.propose(deck, "Old", "Fresh")


def test_make_trades_the_cards_and_clears_the_swap(deck):
    swaps.propose(deck, "Old", "New")
    swaps.keep(deck, "Old", "New")
    total = sum(names(deck).values())
    swaps.make(deck, "Old", "New")
    assert sum(names(deck).values()) == total
    assert line(deck, "main", "New") == {"name": "New", "qty": 1, "tags": ["draw"]}
    assert line(deck, "side", "Old") == {"name": "Old", "qty": 1, "tags": ["ramp"]}
    assert deck["swaps"] == []


def test_make_twice_fails(deck):
    swaps.propose(deck, "Old", "New")
    swaps.make(deck, "Old", "New")
    with pytest.raises(SwapError):
        swaps.make(deck, "Old", "New")


def test_removing_a_tag_by_hand_ends_the_swap(deck):
    swaps.propose(deck, "Old", "New")
    line(deck, "main", "Old")["tags"] = []
    assert swaps.current_swaps(deck) == []


def test_dropping_the_replacement_ends_the_swap(deck):
    swaps.propose(deck, "Old", "New")
    deck["side"] = []
    assert swaps.current_swaps(deck) == []


def test_matches_double_faced_cards_by_front_face(deck):
    deck["side"].append({"name": "Front // Back", "qty": 1})
    swaps.propose(deck, "Old", "Front")
    assert swaps.current_swaps(deck)[0]["in"] == "Front // Back"


def test_swaps_survive_saves_that_do_not_mention_them(store, server, helpers, deck):
    swaps.propose(deck, "Old", "New", "why")
    store._save_deck_raw("D", deck)
    server.deck_save("D", deck["main"])
    assert helpers.read_deck("D")["swaps"][0]["reason"] == "why"
    server.import_decklist("1 Old", save_as="D")
    assert helpers.read_deck("D")["swaps"][0]["reason"] == "why"
    store._save_deck_raw("D", {**deck, "swaps": []})
    assert "swaps" not in helpers.read_deck("D")


def test_mcp_tool_saves_the_swap(store, server, helpers, deck):
    store._save_deck_raw("D", deck)
    result = server.deck_swap("D", "propose", "Old", "New", "better")
    assert result["swaps"] == helpers.read_deck("D")["swaps"]
    with pytest.raises(SwapError):
        server.deck_swap("D", "dance", "Old", "New")


def test_forget_unpairs_a_swap_without_rejecting_it(deck):
    swaps.propose(deck, "Old", "New")
    swaps.propose(deck, "Older", "Fresh")
    swaps.forget(deck, "Old", "New")
    assert [s["out"] for s in deck["swaps"]] == ["Older"]
    assert "swap-out" in line(deck, "main", "Old")["tags"]
    assert line(deck, "side", "New")
    swaps.propose(deck, "Old", "New")

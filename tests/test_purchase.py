"""
purchase_list: what is actually free to put in a deck.

REGRESSION 2faef17: cards sleeved into a deck already marked assembled were
counted as available. On one real deck that under-bought by 10 cards and
$104 -- the plan looked complete and the deck could not be built.

The rule the fix establishes: a card in ANOTHER of your own assembled decks
is not free. It is not deleted from the report either -- it appears under
committed_elsewhere naming the deck holding it, because "your Rogue's Passage
is in Nelly Borca" is something you can act on and "buy one" isn't.

Prices are stubbed throughout; see test_purchase_plan.py for the priced paths.
"""

import pytest


# ==========================================================================
# The regression
# ==========================================================================
def test_a_card_in_another_assembled_deck_is_not_free(server, helpers):
    """REGRESSION 2faef17: pre-fix, this reported nothing missing."""
    server.deck_save("Nelly Borca, Impulsive Accuser",
                     helpers.cards(("Rogue's Passage", 1), ("Sol Ring", 1)), assembled=True)
    server.deck_save("You Sure about that?",
                     helpers.cards(("Rogue's Passage", 1), ("Sol Ring", 1)))
    helpers.put_collection([("Rogue's Passage", 1), ("Sol Ring", 1)])

    result = server.purchase_list("You Sure about that?", include_prices=False)
    missing = {m["name"]: m for m in result["missing"]}

    assert missing["Rogue's Passage"]["need"] == 1
    assert result["accounted_for_assembled"] is True


def test_a_committed_card_is_reported_not_silently_dropped(server, helpers):
    server.deck_save("Nelly Borca, Impulsive Accuser",
                     helpers.cards(("Rogue's Passage", 1)), assembled=True)
    server.deck_save("Plan", helpers.cards(("Rogue's Passage", 1)))
    helpers.put_collection([("Rogue's Passage", 1)])

    result = server.purchase_list("Plan", include_prices=False)
    (committed,) = result["committed_elsewhere"]

    assert committed["name"] == "Rogue's Passage"
    assert committed["owned"] == 1
    assert committed["committed"] == 1
    assert committed["decks"] == [{"deck": "Nelly Borca, Impulsive Accuser", "qty": 1}]


def test_missing_distinguishes_owned_from_available(server, helpers):
    """owned stays "copies in the collection"; available says how many are free."""
    server.deck_save("Built", helpers.cards(("Sol Ring", 1)), assembled=True)
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)))
    helpers.put_collection([("Sol Ring", 1)])

    (missing,) = server.purchase_list("Plan", include_prices=False)["missing"]
    assert missing["owned"] == 1
    assert missing["available"] == 0
    assert missing["need"] == 1
    assert missing["deck_qty"] == 1


def test_a_freely_owned_card_carries_no_available_key(server, helpers):
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1), ("Black Lotus", 1)))
    helpers.put_collection([("Sol Ring", 1)])
    (missing,) = server.purchase_list("Plan", include_prices=False)["missing"]
    assert missing["name"] == "Black Lotus"
    assert "available" not in missing


def test_a_deck_never_counts_against_itself(server, helpers):
    """Otherwise marking a built deck assembled makes all its cards missing."""
    server.deck_save("Nelly", helpers.cards(("Rogue's Passage", 1), ("War Room", 1)),
                     assembled=True)
    helpers.put_collection([("Rogue's Passage", 1), ("War Room", 1)])

    result = server.purchase_list("Nelly", include_prices=False)
    assert result["missing_count"] == 0
    assert result["committed_elsewhere"] == []


def test_self_exclusion_is_by_deck_file_not_by_exact_spelling(server, helpers):
    server.deck_save("You Sure about that?", helpers.cards(("Sol Ring", 1)), assembled=True)
    helpers.put_collection([("Sol Ring", 1)])
    result = server.purchase_list("You Sure about that_", include_prices=False)
    assert result["missing_count"] == 0
    assert result["committed_elsewhere"] == []


def test_an_unassembled_deck_commits_nothing(server, helpers):
    server.deck_save("Greed", helpers.cards(("Rogue's Passage", 1)))  # not assembled
    server.deck_save("Plan", helpers.cards(("Rogue's Passage", 1)))
    helpers.put_collection([("Rogue's Passage", 1)])

    result = server.purchase_list("Plan", include_prices=False)
    assert result["committed_elsewhere"] == []
    assert result["missing_count"] == 0


def test_commitment_is_capped_at_what_is_owned(server, helpers):
    """Two decks wanting a card you own one of commits one copy, not two."""
    server.deck_save("A", helpers.cards(("Arcane Signet", 1)), assembled=True)
    server.deck_save("B", helpers.cards(("Arcane Signet", 1)), assembled=True)
    server.deck_save("C", helpers.cards(("Arcane Signet", 1)))
    helpers.put_collection([("Arcane Signet", 1)])

    result = server.purchase_list("C", include_prices=False)
    (committed,) = result["committed_elsewhere"]

    assert committed["owned"] == 1
    assert committed["committed"] == 1
    assert committed["committed_total"] == 2, "the full picture is still reported"
    assert committed["decks"] == [{"deck": "A", "qty": 1}, {"deck": "B", "qty": 1}]
    assert result["missing"][0]["need"] == 1, "need is 1, not 2"


def test_basic_lands_are_never_treated_as_committed(server, helpers):
    """Nobody tracks which physical Island is sleeved where."""
    built = helpers.cards(("Island", 10), ("Snow-Covered Forest", 5), ("Sol Ring", 1))
    server.deck_save("Built", built, assembled=True)
    server.deck_save("Planning", built)
    helpers.put_collection([("Island", 10), ("Snow-Covered Forest", 5), ("Sol Ring", 1)])

    result = server.purchase_list("Planning", include_prices=False)
    assert {c["name"] for c in result["committed_elsewhere"]} == {"Sol Ring"}
    assert {m["name"] for m in result["missing"]} == {"Sol Ring"}


def test_only_your_own_collection_shrinks(server, helpers):
    """A friend's collection is untouched by what you have built."""
    server.deck_save("Nelly", helpers.cards(("Rogue's Passage", 1)), assembled=True)
    server.deck_save("Plan", helpers.cards(("Rogue's Passage", 1)))
    helpers.put_collection([("Rogue's Passage", 1)], "friend_chad")

    result = server.purchase_list("Plan", collection_name="friend_chad", include_prices=False)
    assert result["missing_count"] == 0
    assert result["committed_elsewhere"] == []
    assert result["accounted_for_assembled"] is False


def test_account_for_assembled_false_turns_it_off(server, helpers):
    server.deck_save("Built", helpers.cards(("Sol Ring", 1)), assembled=True)
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)))
    helpers.put_collection([("Sol Ring", 1)])

    off = server.purchase_list("Plan", include_prices=False, account_for_assembled=False)
    assert off["accounted_for_assembled"] is False
    assert off["committed_elsewhere"] == []
    assert off["missing_count"] == 0

    on = server.purchase_list("Plan", include_prices=False)
    assert on["missing_count"] == 1, "the switch must actually change the answer"


def test_a_deck_file_that_will_not_parse_is_skipped_not_fatal(server, helpers, store):
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)))
    helpers.put_collection([("Sol Ring", 1)])
    (store.DECKS_DIR / "broken.json").write_text("{not json")

    assert server.purchase_list("Plan", include_prices=False)["missing_count"] == 0


# ==========================================================================
# include_sideboard -- regression 113f413
# ==========================================================================
def test_sideboard_is_excluded_by_default(server, helpers):
    """REGRESSION 113f413. Commander has no sideboard.

    Moxfield's sideboard for a Commander deck is a maybeboard of cards being
    considered, so pricing it in inflates the bill for cards nobody decided
    to play.
    """
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)),
                     sideboard=helpers.cards(("Black Lotus", 1)))
    result = server.purchase_list("Plan", include_prices=False)
    assert {m["name"] for m in result["missing"]} == {"Sol Ring"}


def test_include_sideboard_true_adds_it_back(server, helpers):
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)),
                     sideboard=helpers.cards(("Black Lotus", 1)))
    result = server.purchase_list("Plan", include_prices=False, include_sideboard=True)
    assert {m["name"] for m in result["missing"]} == {"Sol Ring", "Black Lotus"}


def test_sideboard_cards_of_an_assembled_deck_are_still_committed(server, helpers):
    """What is sleeved is sleeved, whichever board it was listed in."""
    server.deck_save("Built", helpers.cards(("Island", 1)),
                     sideboard=helpers.cards(("Sol Ring", 1)), assembled=True)
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)))
    helpers.put_collection([("Sol Ring", 1)])

    result = server.purchase_list("Plan", include_prices=False)
    assert [c["name"] for c in result["committed_elsewhere"]] == ["Sol Ring"]


# ==========================================================================
# Quantities and name matching
# ==========================================================================
def test_repeated_entries_of_one_card_are_summed(server, helpers):
    server.deck_save("Plan", [{"name": "Lightning Bolt", "qty": 2},
                              {"name": "Lightning Bolt", "qty": 2}])
    helpers.put_collection([("Lightning Bolt", 1)])
    (missing,) = server.purchase_list("Plan", include_prices=False)["missing"]
    assert missing["deck_qty"] == 4
    assert missing["need"] == 3


def test_split_cards_match_the_collection_by_front_face(server, helpers):
    server.deck_save("Plan", helpers.cards(("Treasure Map // Treasure Cove", 1)))
    helpers.put_collection([("Treasure Map", 1)])
    assert server.purchase_list("Plan", include_prices=False)["missing_count"] == 0


def test_missing_is_sorted_by_how_many_are_needed(server, helpers):
    server.deck_save("Plan", helpers.cards(("A Card", 1), ("B Card", 4), ("C Card", 2)))
    result = server.purchase_list("Plan", include_prices=False)
    assert [m["need"] for m in result["missing"]] == [4, 2, 1]


def test_no_prices_means_no_network_and_no_total(server, helpers, offline):
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)))
    result = server.purchase_list("Plan", include_prices=False)
    assert result["estimated_total_usd"] is None
    assert offline.attempts == [], "include_prices=False must not call Scryfall"


def test_an_unknown_deck_raises(server):
    with pytest.raises(FileNotFoundError):
        server.purchase_list("nope", include_prices=False)

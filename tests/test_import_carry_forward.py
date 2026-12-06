"""
Re-importing a deck must not destroy the work done on it locally.

REGRESSION e686eba: an import rebuilds a deck from a source that knows
nothing about this app -- so re-importing to pick up changes made on Moxfield
wiped the theme, the assembled flag and every per-card tag, and reported
success. Refreshing a deck is the ordinary thing to do, so the damage was
routine and invisible.

THE CENTRAL TEST is test_shuffled_reimport_keeps_every_card_its_own_tag. Tags
have to be matched by card NAME, never by list position: Moxfield returns
cards in its own order, so an index-based match would scatter one card's tags
onto another. Crucially, an index-based match still LOOKS fine -- every card
still has a tag, the counts still add up, nothing errors. The only way to
catch it is to make each tag identifiable: every card is tagged with a tag
unique to itself, the import order is shuffled, and each card is then asserted
to carry exactly its OWN tag and no other card's. Against the 102-card real
fixture an index-based match mis-tags most of the deck, and this test says so.
"""

import copy
import random

import pytest

from deckforge_shared.storage import carry_forward_on_import

DECK_ID = "CqATqMS440GHm68mz0pGqw"
MOXFIELD_DECK_API = "api2.moxfield.com/v2/decks/all/"


def own(name):
    """A tag unique to one card, so a mis-matched tag is impossible to miss. Lowercase, as stored tags are."""
    return "own:" + name.lower()


def entries(deck):
    return list(deck.get("main") or []) + list(deck.get("side") or [])


def tags_of(deck, name):
    for c in entries(deck):
        if c["name"] == name:
            return c.get("tags", [])
    raise AssertionError(f"{name} is not in the deck")


def own_tags(card):
    return [t for t in card.get("tags", []) if t.startswith("own:")]


@pytest.fixture
def fixture_names(moxfield_deck_raw):
    """(commander names, mainboard names, sideboard names) from the fixture."""
    def names(board):
        return [e["card"]["name"] for e in (moxfield_deck_raw.get(board) or {}).values()]

    return names("commanders"), names("mainboard"), names("sideboard")


@pytest.fixture
def serve_deck(http, moxfield_deck_raw):
    """Serves the cached Moxfield deck, optionally with the mainboard shuffled."""
    from conftest import FakeResponse

    def serve(shuffle_seed=None):
        payload = copy.deepcopy(moxfield_deck_raw)
        if shuffle_seed is not None:
            items = list(payload["mainboard"].items())
            original = [k for k, _ in items]
            random.Random(shuffle_seed).shuffle(items)
            assert [k for k, _ in items] != original, "shuffle produced the original order"
            payload["mainboard"] = dict(items)
        http.routes.clear()
        http.add(MOXFIELD_DECK_API, lambda m, u, kw: FakeResponse(payload))
        return payload

    return serve


def write_tagged_deck(store, name, commander, main_names, side_names, theme, assembled):
    """A saved deck where every card carries a tag naming only itself."""
    deck = {
        "name": name,
        "main": [{"name": n, "qty": 1, "tags": [own(n)]} for n in main_names],
        "side": [{"name": n, "qty": 1, "tags": [own(n)]} for n in side_names],
        "theme": theme,
    }
    if commander:
        deck["commander"] = commander
    if assembled:
        deck["assembled"] = True
    store._save_deck_raw(name, deck)
    return deck


# ==========================================================================
# Calling carry_forward_on_import directly
# ==========================================================================
def test_first_time_import_reports_all_zeroes():
    deck = {"main": [{"name": "Sol Ring", "qty": 1}], "side": [], "theme": ""}
    report = carry_forward_on_import({}, deck)
    assert report == {
        "overwrote_existing_deck": False,
        "tagged_cards_preserved": 0,
        "tagged_cards_dropped": 0,
        "dropped_tagged_cards": [],
        "new_cards_untagged": 0,
    }
    assert deck["theme"] == ""


def test_tags_are_matched_by_name_across_a_reordered_list():
    existing = {
        "main": [
            {"name": "Sol Ring", "qty": 1, "tags": ["ramp"]},
            {"name": "Lightning Bolt", "qty": 1, "tags": ["burn"]},
        ],
        "side": [],
    }
    deck = {  # same cards, opposite order
        "main": [{"name": "Lightning Bolt", "qty": 1}, {"name": "Sol Ring", "qty": 1}],
        "side": [],
    }
    carry_forward_on_import(existing, deck)
    assert tags_of(deck, "Sol Ring") == ["ramp"]
    assert tags_of(deck, "Lightning Bolt") == ["burn"]


def test_front_face_matching_for_split_cards():
    """A deck saved from an Arena paste spells an MDFC by its front face."""
    existing = {"main": [{"name": "Treasure Map", "qty": 1, "tags": ["ramp"]}], "side": []}
    deck = {"main": [{"name": "Treasure Map // Treasure Cove", "qty": 1}], "side": []}
    carry_forward_on_import(existing, deck)
    assert tags_of(deck, "Treasure Map // Treasure Cove") == ["ramp"]


def test_tags_the_import_supplies_are_merged_not_replaced():
    existing = {"main": [{"name": "Smaug", "qty": 1, "tags": ["wincon"]}], "side": []}
    deck = {"main": [{"name": "Smaug", "qty": 1, "tags": ["commander"]}], "side": []}
    carry_forward_on_import(existing, deck)
    assert tags_of(deck, "Smaug") == ["commander", "wincon"]


def test_duplicate_tags_are_not_doubled():
    existing = {"main": [{"name": "Smaug", "qty": 1, "tags": ["commander"]}], "side": []}
    deck = {"main": [{"name": "Smaug", "qty": 1, "tags": ["commander"]}], "side": []}
    carry_forward_on_import(existing, deck)
    assert tags_of(deck, "Smaug") == ["commander"]


def test_tags_split_across_boards_are_unioned():
    existing = {
        "main": [{"name": "Negate", "qty": 1, "tags": ["counter"]}],
        "side": [{"name": "Negate", "qty": 1, "tags": ["sideboard-plan"]}],
    }
    deck = {"main": [{"name": "Negate", "qty": 1}], "side": []}
    carry_forward_on_import(existing, deck)
    assert sorted(tags_of(deck, "Negate")) == ["counter", "sideboard-plan"]


def test_an_import_that_knows_the_commander_wins():
    existing = {"main": [], "side": [], "commander": "Old"}
    deck = {"main": [], "side": [], "commander": "New"}
    carry_forward_on_import(existing, deck)
    assert deck["commander"] == "New"


def test_an_import_that_knows_no_commander_keeps_the_saved_one():
    existing = {"main": [], "side": [], "commander": "Old"}
    deck = {"main": [], "side": []}
    carry_forward_on_import(existing, deck)
    assert deck["commander"] == "Old"


def test_a_non_empty_imported_theme_is_not_overwritten():
    existing = {"main": [], "side": [], "theme": "saved"}
    deck = {"main": [], "side": [], "theme": "imported"}
    carry_forward_on_import(existing, deck)
    assert deck["theme"] == "imported"


def test_untagged_cards_are_not_counted_as_preserved():
    existing = {"main": [{"name": "Sol Ring", "qty": 1}], "side": []}
    deck = {"main": [{"name": "Sol Ring", "qty": 1}], "side": []}
    report = carry_forward_on_import(existing, deck)
    assert report["tagged_cards_preserved"] == 0
    assert report["new_cards_untagged"] == 0, "a card that was already there is not new"


# ==========================================================================
# moxfield_fetch_deck re-import, against the real 102-card response
# ==========================================================================
def test_reimport_keeps_theme_commander_assembled_and_every_tag(
    serve_deck, server, store, helpers, fixture_names
):
    """REGRESSION e686eba: all three plus 102 tags were destroyed pre-fix."""
    serve_deck()
    commanders, main, side = fixture_names
    write_tagged_deck(store, "Greed", commanders[0], commanders + main, side,
                      "aristocrats treasure", True)

    result = server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    saved = helpers.read_deck("Greed")

    assert saved["theme"] == "aristocrats treasure"
    assert saved.get("assembled") is True
    assert saved.get("commander") == "Smaug the Magnificent"

    all_cards = entries(saved)
    assert len(all_cards) == 102
    assert all(own(c["name"]) in c.get("tags", []) for c in all_cards)
    assert result["tagged_cards_preserved"] == 102
    assert result["tagged_cards_dropped"] == 0
    assert result["dropped_tagged_cards"] == []
    assert result["new_cards_untagged"] == 0
    assert result["overwrote_existing_deck"] is True


def test_reimport_merges_the_imports_own_commander_tag(
    serve_deck, server, store, helpers, fixture_names
):
    serve_deck()
    commanders, main, side = fixture_names
    write_tagged_deck(store, "Greed", commanders[0], commanders + main, side, "t", True)
    server.moxfield_fetch_deck(DECK_ID, save_as="Greed")

    saved = helpers.read_deck("Greed")
    smaug_tags = tags_of(saved, "Smaug the Magnificent")
    assert "commander" in smaug_tags, "the import's own tag was dropped"
    assert own("Smaug the Magnificent") in smaug_tags, "the saved tag was dropped"


def test_shuffled_reimport_keeps_every_card_its_own_tag(
    serve_deck, server, store, helpers, fixture_names
):
    """THE TEST THAT MATTERS. Same cards, different order.

    Every card is tagged with a tag naming only itself, so if tags were
    matched by list position instead of by name, each displaced card would
    end up wearing a different card's tag -- and everything else about the
    deck would still look perfectly healthy. The assertion is not "has a
    tag" but "has exactly its OWN tag and no other card's".
    """
    serve_deck()
    commanders, main, side = fixture_names
    write_tagged_deck(store, "Greed", commanders[0], commanders + main, side, "t", True)
    server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    in_order = [c["name"] for c in entries(helpers.read_deck("Greed"))]

    # Same deck, re-imported with the mainboard in a different order.
    serve_deck(shuffle_seed=1234)
    write_tagged_deck(store, "Greed", commanders[0], commanders + main, side, "t", True)
    result = server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    shuffled = entries(helpers.read_deck("Greed"))
    new_order = [c["name"] for c in shuffled]

    displaced = sum(1 for a, b in zip(in_order, new_order, strict=False) if a != b)
    assert sorted(new_order) == sorted(in_order), "the shuffle must not change the card set"
    assert displaced > 50, (
        f"only {displaced} of {len(new_order)} positions moved -- too few for this "
        "test to prove anything about index-based matching"
    )

    for card in shuffled:
        assert own_tags(card) == [own(card["name"])], (
            f"{card['name']} is wearing {own_tags(card)} -- tags were matched by "
            "position, not by name"
        )

    assert result["tagged_cards_preserved"] == len(shuffled)
    assert result["tagged_cards_dropped"] == 0
    assert result["new_cards_untagged"] == 0


def test_mdfc_cards_match_their_front_face_only_saved_entry(
    serve_deck, server, store, helpers, fixture_names
):
    serve_deck()
    commanders, main, side = fixture_names
    fronts = [n.split("//")[0].strip() for n in commanders + main]
    write_tagged_deck(store, "Greed", commanders[0], fronts, [], "mdfc", False)

    result = server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    saved = helpers.read_deck("Greed")

    mdfc = [c for c in entries(saved) if "//" in c["name"]]
    assert len(mdfc) >= 2, "fixture must contain split/MDFC cards"
    for card in mdfc:
        assert own(card["name"].split("//")[0].strip()) in card.get("tags", [])
    assert result["tagged_cards_dropped"] == 0


def test_cards_that_left_the_deck_lose_their_tags_and_are_named(
    serve_deck, server, store, helpers, fixture_names
):
    serve_deck()
    commanders, main, side = fixture_names
    kept = (commanders + main)[:40]
    gone = ["Gilded Lotus", "Dockside Extortionist"]
    write_tagged_deck(store, "Greed", commanders[0], kept + gone, [], "churn", True)

    result = server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    saved = helpers.read_deck("Greed")
    names = {c["name"] for c in entries(saved)}

    assert not (set(gone) & names)
    assert result["tagged_cards_dropped"] == 2
    assert result["dropped_tagged_cards"] == ["Dockside Extortionist", "Gilded Lotus"]

    carried = [c for c in entries(saved) if own_tags(c)]
    fresh = [c for c in entries(saved) if not c.get("tags")]
    assert result["tagged_cards_preserved"] == len(carried) == 40
    assert result["new_cards_untagged"] == len(fresh)
    for card in carried:
        assert own_tags(card) == [own(card["name"])]

    assert saved["theme"] == "churn"
    assert saved.get("assembled") is True
    assert saved.get("commander") == "Smaug the Magnificent"


def test_first_time_import_reports_nothing_carried(serve_deck, server):
    serve_deck()
    result = server.moxfield_fetch_deck(DECK_ID, save_as="Brand New")
    assert result["overwrote_existing_deck"] is False
    assert result["tagged_cards_preserved"] == 0
    assert result["tagged_cards_dropped"] == 0
    assert result["new_cards_untagged"] == 0


# ==========================================================================
# import_decklist re-import
# ==========================================================================
PASTE = (
    "Commander\n1 Smaug the Magnificent\n\n"
    "Deck\n1 Arcane Signet\n1 Sol Ring\n1 Mana Crypt\n\n"
    "Sideboard\n1 Thassa's Oracle\n"
)


def test_import_decklist_carries_commander_theme_assembled_and_tags(server, store, helpers):
    """REGRESSION e686eba on the paste path.

    The paste supplies no commander of its own -- a "Commander" header just
    routes those cards into the mainboard -- so the saved one has to survive.
    """
    write_tagged_deck(
        store, "Paste", "Smaug the Magnificent",
        ["Smaug the Magnificent", "Sol Ring", "Arcane Signet", "Gilded Lotus"],
        ["Thassa's Oracle"], "dragons and treasure", True,
    )

    server.import_decklist(PASTE, "Paste")
    saved = helpers.read_deck("Paste")

    assert saved.get("commander") == "Smaug the Magnificent"
    assert saved["theme"] == "dragons and treasure"
    assert saved.get("assembled") is True


def test_import_decklist_matches_tags_by_name_across_a_reordered_paste(
    server, store, helpers
):
    """Sol Ring and Arcane Signet swap places between the save and the paste."""
    write_tagged_deck(
        store, "Paste", "Smaug the Magnificent",
        ["Smaug the Magnificent", "Sol Ring", "Arcane Signet", "Gilded Lotus"],
        ["Thassa's Oracle"], "t", True,
    )
    server.import_decklist(PASTE, "Paste")
    saved = helpers.read_deck("Paste")

    assert [c["name"] for c in saved["main"]] == [
        "Smaug the Magnificent", "Arcane Signet", "Sol Ring", "Mana Crypt",
    ]
    assert tags_of(saved, "Sol Ring") == [own("Sol Ring")]
    assert tags_of(saved, "Arcane Signet") == [own("Arcane Signet")]
    assert tags_of(saved, "Thassa's Oracle") == [own("Thassa's Oracle")]


def test_import_decklist_reports_exact_counts(server, store, helpers):
    write_tagged_deck(
        store, "Paste", "Smaug the Magnificent",
        ["Smaug the Magnificent", "Sol Ring", "Arcane Signet", "Gilded Lotus"],
        ["Thassa's Oracle"], "t", True,
    )
    result = server.import_decklist(PASTE, "Paste")
    saved = helpers.read_deck("Paste")

    assert result["tagged_cards_preserved"] == 4
    assert result["tagged_cards_dropped"] == 1
    assert result["dropped_tagged_cards"] == ["Gilded Lotus"]
    assert result["new_cards_untagged"] == 1
    assert not tags_of(saved, "Mana Crypt")
    assert result["overwrote_existing_deck"] is True
    assert result["main_count"] == 4
    assert result["side_count"] == 1


def test_import_decklist_into_a_new_name_is_clean(server, helpers):
    result = server.import_decklist("Deck\n1 Sol Ring\n1 Arcane Signet\n", "Fresh")
    assert result["overwrote_existing_deck"] is False
    assert result["theme"] == ""
    assert result["commander"] is None
    assert result["assembled"] is False
    assert "commander" not in helpers.read_deck("Fresh")

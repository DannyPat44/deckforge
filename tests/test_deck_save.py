"""
deck_save: what an omitted argument means.

Two regressions live here, and they are the same bug twice:

  5b0077b -- a commander set through the web GUI was wiped by every MCP
             deck_save, because deck_save rebuilt the deck dict from its
             arguments and a tags-only save passes no commander.
  2faef17 -- the same for the "assembled" flag, which then made purchase
             planning count cards sleeved in built decks as available.

The rule both fixes establish: an argument that is not supplied KEEPS the
saved value. It is not enough to test that passing a value stores it -- the
bug was in the passing-nothing case, so that is what most of these assert.
"""

import pytest

CARDS = [
    {"name": "Island", "qty": 30},
    {"name": "Baral, Chief of Compliance", "qty": 1, "tags": ["commander"]},
]


# ==========================================================================
# commander -- regression 5b0077b
# ==========================================================================
def test_commander_set_in_web_gui_survives_an_mcp_save(server, store, helpers):
    """REGRESSION 5b0077b, the data-loss case.

    Writes the deck exactly as deckforge_web's PUT /decks/{name} does, then
    makes the ordinary MCP save that only rewrites tags. Pre-fix, that second
    call silently dropped the commander and reported success.
    """
    store._save_deck_raw(
        "Baral",
        {
            "name": "Baral",
            "main": list(CARDS),
            "side": [],
            "theme": "webtheme",
            "commander": "Baral, Chief of Compliance",
        },
    )

    server.deck_save(
        "Baral",
        [
            {"name": "Island", "qty": 30, "tags": ["land"]},
            {"name": "Baral, Chief of Compliance", "qty": 1, "tags": ["commander"]},
        ],
    )

    saved = helpers.read_deck("Baral")
    assert saved.get("commander") == "Baral, Chief of Compliance", "commander was wiped"
    assert saved["theme"] == "webtheme", "theme was wiped"
    assert saved["main"][0]["tags"] == ["land"], "the tag write did not take effect"


def test_commander_string_round_trips(server, helpers):
    server.deck_save("D", list(CARDS), commander="Baral, Chief of Compliance")
    assert helpers.read_deck("D")["commander"] == "Baral, Chief of Compliance"


def test_partner_list_persists_and_survives_a_later_save(server, helpers):
    from deckforge_shared.decklist_text import _commander_names

    pair = ["Thrasios, Triton Hero", "Tymna the Weaver"]
    server.deck_save("D", list(CARDS), commander=pair)
    assert helpers.read_deck("D")["commander"] == pair
    assert _commander_names(helpers.read_deck("D")) == pair

    server.deck_save("D", list(CARDS))  # no commander argument
    assert helpers.read_deck("D")["commander"] == pair, "partner list wiped by later save"


def test_single_name_list_is_stored_as_a_plain_string(server, helpers):
    """The web backend's schema reads commander back as Optional[str]."""
    server.deck_save("D", list(CARDS), commander=["Baral, Chief of Compliance"])
    assert helpers.read_deck("D")["commander"] == "Baral, Chief of Compliance"


def test_deck_without_a_commander_gains_no_key(server, store, helpers):
    server.deck_save("D", [{"name": "Island", "qty": 30}])
    saved = helpers.read_deck("D")
    assert "commander" not in saved, f"spurious key: {sorted(saved)}"
    assert '"commander"' not in store._deck_path("D").read_text()

    server.deck_save("D", [{"name": "Island", "qty": 31}])
    assert "commander" not in helpers.read_deck("D")


def test_existing_explicit_none_is_preserved_verbatim(server, store, helpers):
    """A web-saved deck carrying `commander: null` keeps that exact shape."""
    store._save_deck_raw(
        "D", {"name": "D", "main": list(CARDS), "side": [], "theme": "", "commander": None}
    )
    server.deck_save("D", list(CARDS))
    saved = helpers.read_deck("D")
    assert "commander" in saved and saved["commander"] is None


def test_empty_string_clears_the_commander(server, helpers):
    server.deck_save("D", list(CARDS), commander="Baral, Chief of Compliance")
    server.deck_save("D", list(CARDS), commander="")
    assert "commander" not in helpers.read_deck("D")


def test_empty_list_clears_the_commander(server, helpers):
    server.deck_save("D", list(CARDS), commander="Baral, Chief of Compliance")
    server.deck_save("D", list(CARDS), commander=[])
    assert "commander" not in helpers.read_deck("D")


def test_commander_of_a_wrong_type_is_rejected(server):
    with pytest.raises(ValueError):
        server.deck_save("D", list(CARDS), commander=42)


def test_side_and_theme_follow_the_same_keep_on_omit_rule(server, helpers):
    server.deck_save("D", list(CARDS), sideboard=[{"name": "Negate", "qty": 1}], theme="th")
    server.deck_save("D", list(CARDS))
    saved = helpers.read_deck("D")
    assert saved["side"] == [{"name": "Negate", "qty": 1}]
    assert saved["theme"] == "th"


def test_deck_save_reports_the_commander_back(server):
    result = server.deck_save("D", list(CARDS), commander="Baral, Chief of Compliance")
    assert result["commander"] == "Baral, Chief of Compliance"
    assert result["saved"] == "D"
    assert result["main_count"] == 31


# ==========================================================================
# assembled -- regression 2faef17
# ==========================================================================
def test_assembled_survives_a_save_that_omits_it(server, store, helpers):
    """REGRESSION 2faef17. Passes no new keyword on purpose.

    Sets the flag on disk the way an earlier save or the web GUI would have,
    then makes an ordinary tags-only deck_save. Pre-fix code rebuilt the dict
    and dropped the flag, which silently un-built the deck and let purchase
    planning count its cards as free.
    """
    server.deck_save("Nelly", helpers.cards(("Sol Ring", 1), ("Rogue's Passage", 1)), theme="aggro")
    deck = helpers.read_deck("Nelly")
    deck["assembled"] = True
    store._save_deck_raw("Nelly", deck)

    server.deck_save("Nelly", helpers.cards(("Sol Ring", 1), ("Rogue's Passage", 1)))

    after = helpers.read_deck("Nelly")
    assert after.get("assembled") is True, f"assembled was dropped; keys={sorted(after)}"
    assert after.get("theme") == "aggro"


def test_fresh_deck_gets_no_assembled_key(server, helpers):
    server.deck_save("Fresh", helpers.cards(("Sol Ring", 1)))
    assert "assembled" not in helpers.read_deck("Fresh")


def test_assembled_true_writes_the_key_and_is_reported(server, helpers):
    result = server.deck_save("Fresh", helpers.cards(("Sol Ring", 1)), assembled=True)
    assert helpers.read_deck("Fresh").get("assembled") is True
    assert result["assembled"] is True


def test_assembled_persists_across_a_later_omitting_save(server, helpers):
    server.deck_save("Fresh", helpers.cards(("Sol Ring", 1)), assembled=True)
    server.deck_save("Fresh", helpers.cards(("Sol Ring", 1), ("Wastes", 2)))
    assert helpers.read_deck("Fresh").get("assembled") is True


def test_assembled_false_clears_it_by_omitting_the_key(server, helpers):
    """Absence is how "not assembled" is spelled -- one way to say no."""
    server.deck_save("Fresh", helpers.cards(("Sol Ring", 1)), assembled=True)
    server.deck_save("Fresh", helpers.cards(("Sol Ring", 1)), assembled=False)
    saved = helpers.read_deck("Fresh")
    assert "assembled" not in saved
    assert server.deck_save("Fresh", helpers.cards(("Sol Ring", 1)))["assembled"] is False


def test_assembled_only_save_disturbs_nothing_else(server, helpers):
    server.deck_save(
        "Keep",
        [{"name": "Sol Ring", "qty": 1, "tags": ["ramp"]}],
        sideboard=helpers.cards(("Negate", 2)),
        theme="artifacts",
        commander="Mishra, Eminent One",
    )
    before = helpers.read_deck("Keep")
    server.deck_save("Keep", before["main"], assembled=True)
    after = helpers.read_deck("Keep")

    assert after["side"] == before["side"]
    assert after["theme"] == before["theme"]
    assert after["commander"] == before["commander"]
    assert after["main"][0]["tags"] == ["ramp"]
    assert after["assembled"] is True


# ==========================================================================
# deck_list / deck_context / deck_get / deck_delete
# ==========================================================================
def test_deck_list_reports_summary_count_and_assembled(server, helpers):
    server.deck_save("A", helpers.cards(("Sol Ring", 1), ("Island", 9)), theme="ramp",
                     assembled=True)
    server.deck_save("B", helpers.cards(("Lightning Bolt", 4)))
    listed = {d["name"]: d for d in server.deck_list()}
    assert listed["A"] == {"name": "A", "summary": "ramp", "main_count": 10, "assembled": True}
    assert listed["B"]["assembled"] is False


def test_deck_get_returns_tags(server):
    server.deck_save("A", [{"name": "Sol Ring", "qty": 1, "tags": ["ramp"]}])
    assert server.deck_get("A")["main"][0]["tags"] == ["ramp"]


def test_deck_get_missing_raises_with_a_usable_message(server):
    with pytest.raises(FileNotFoundError) as excinfo:
        server.deck_get("nope")
    assert "deck_list" in str(excinfo.value)


def test_deck_delete_removes_the_file_then_reports_absence(server, store):
    server.deck_save("A", [{"name": "Sol Ring", "qty": 1}])
    assert server.deck_delete("A") == {"deleted": "A", "restorable": True}
    assert not store._deck_path("A").exists()
    assert "error" in server.deck_delete("A")


def test_deck_names_sanitize_to_one_file(server, store, helpers):
    """"You Sure about that?" and "You Sure about that_" are the same deck."""
    server.deck_save("You Sure about that?", helpers.cards(("Sol Ring", 1)))
    assert store._deck_path("You Sure about that?") == store._deck_path("You Sure about that_")
    assert helpers.read_deck("You Sure about that_")["main"][0]["name"] == "Sol Ring"


# ==========================================================================
# Deck context
# ==========================================================================
def test_deck_list_returns_only_the_context_summary(server):
    server.deck_save("A", CARDS, theme="\n\nElves go wide. Then draw.\n\nWINCONS:\n1. Craterhoof",
                     allow_invalid_context=True)
    listed = next(d for d in server.deck_list() if d["name"] == "A")
    assert listed["summary"] == "Elves go wide."
    assert "theme" not in listed, "a partial theme could be saved back over the full one"


def test_deck_list_clamps_a_long_summary(server):
    server.deck_save("A", CARDS, theme="a" * 300, allow_invalid_context=True)
    summary = next(d for d in server.deck_list() if d["name"] == "A")["summary"]
    assert len(summary) == 140 and summary.endswith("…")


def test_deck_list_summary_is_empty_without_context(server):
    server.deck_save("A", CARDS, theme="")
    assert next(d for d in server.deck_list() if d["name"] == "A")["summary"] == ""


def test_deck_context_returns_the_full_text_without_cards(server):
    text = "Elves go wide. Then draw.\n\nWINCONS:\n1. Craterhoof"
    server.deck_save("A", CARDS, theme=text, allow_invalid_context=True)
    found = server.deck_context("A")
    assert found["context"] == text
    assert "main" not in found

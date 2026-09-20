"""
Decklist parsing and export.

The regression here is 9c9e791: deck_to_arena_text emitted no "Commander"
section, so a 100-card Commander deck pasted into Moxfield imported as 100
maindeck cards with no commander assigned. The fix has to do two things at
once -- emit the section AND drop the commander from the "Deck" block --
because Moxfield rejects a 101-card list with the commander listed twice.
Every assertion below counts the cards, not just the header.
"""

import pytest

from deckforge_shared.decklist_text import (
    EXPORT_FORMATS,
    _commander_names,
    _primary_face,
    deck_to_arena_text,
    parse_decklist_text,
)


# ==========================================================================
# parse_decklist_text
# ==========================================================================
def test_parses_plain_qty_name_lines():
    parsed = parse_decklist_text("4 Lightning Bolt\n1 Sol Ring\n")
    assert parsed["main"] == [
        {"name": "Lightning Bolt", "qty": 4},
        {"name": "Sol Ring", "qty": 1},
    ]
    assert parsed["side"] == []


def test_parses_arena_set_and_collector_number():
    parsed = parse_decklist_text("1 Nelly Borca, Impulsive Accuser (MKC) 4 *F*")
    assert parsed["main"] == [
        {
            "name": "Nelly Borca, Impulsive Accuser",
            "qty": 1,
            "set": "mkc",
            "collector_number": "4",
            "foil": True,
        }
    ]


def test_non_foil_line_carries_no_foil_key():
    (entry,) = parse_decklist_text("4 Lightning Bolt (M11) 146")["main"]
    assert entry == {
        "name": "Lightning Bolt",
        "qty": 4,
        "set": "m11",
        "collector_number": "146",
    }


def test_sideboard_header_routes_cards():
    parsed = parse_decklist_text("Deck\n1 Sol Ring\n\nSideboard\n2 Negate\n")
    assert parsed["main"] == [{"name": "Sol Ring", "qty": 1}]
    assert parsed["side"] == [{"name": "Negate", "qty": 2}]


def test_commander_header_routes_into_mainboard():
    """A pasted list has no commander field; the header only picks a board.

    This is why import_decklist has to carry a saved commander forward
    (see test_import_carry_forward) rather than reading one off the paste.
    """
    parsed = parse_decklist_text("Commander\n1 Smaug the Magnificent\n\nDeck\n1 Sol Ring\n")
    assert [c["name"] for c in parsed["main"]] == ["Smaug the Magnificent", "Sol Ring"]
    assert parsed["side"] == []


def test_x_suffix_and_blank_and_junk_lines():
    parsed = parse_decklist_text("\n4x Lightning Bolt\n   \nnot a card line\n")
    assert parsed["main"] == [{"name": "Lightning Bolt", "qty": 4}]


def test_deck_header_with_count_suffix():
    parsed = parse_decklist_text("Deck (100 cards)\n1 Sol Ring\n")
    assert parsed["main"] == [{"name": "Sol Ring", "qty": 1}]


def test_primary_face_of_split_card():
    assert _primary_face("Treasure Map // Treasure Cove") == "Treasure Map"
    assert _primary_face("Sol Ring") == "Sol Ring"


# ==========================================================================
# _commander_names
# ==========================================================================
def test_commander_from_explicit_field():
    assert _commander_names({"commander": "Smaug the Magnificent", "main": []}) == [
        "Smaug the Magnificent"
    ]


def test_commander_from_partner_list():
    pair = ["Thrasios, Triton Hero", "Tymna the Weaver"]
    assert _commander_names({"commander": pair, "main": []}) == pair


def test_commander_falls_back_to_mainboard_tag():
    """Decks saved through MCP deck_save carry no commander field."""
    deck = {"main": [{"name": "Baral, Chief of Compliance", "qty": 1, "tags": ["commander"]}]}
    assert _commander_names(deck) == ["Baral, Chief of Compliance"]


def test_commander_deduplicated_case_insensitively():
    deck = {
        "commander": "Sol Ring",
        "main": [{"name": "sol ring", "qty": 1, "tags": ["commander"]}],
    }
    assert _commander_names(deck) == ["Sol Ring"]


@pytest.mark.parametrize("value", [None, "", "   ", []])
def test_no_commander_returns_empty(value):
    assert _commander_names({"commander": value, "main": []}) == []


# ==========================================================================
# deck_to_arena_text -- the 9c9e791 regression
# ==========================================================================
def commander_deck():
    """A 100-card Commander deck: the commander plus 99 other copies."""
    return {
        "name": "Greed",
        "commander": "Smaug the Magnificent",
        "main": [{"name": "Smaug the Magnificent", "qty": 1, "tags": ["commander"]}]
        + [{"name": f"Filler Card {i}", "qty": 1} for i in range(98)]
        + [{"name": "Island", "qty": 1}],
        "side": [],
    }


def sections(text):
    """{header: [lines]} for the Commander / Deck / Sideboard blocks."""
    out, current = {}, None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped in ("Commander", "Deck", "Sideboard"):
            current = stripped
            out[current] = []
        elif stripped and current:
            out[current].append(stripped)
    return out


def qty(lines):
    return sum(int(line.split(maxsplit=1)[0]) for line in lines)


def test_moxfield_export_emits_a_commander_section():
    """REGRESSION 9c9e791: without this, Moxfield imported 100 maindeck cards."""
    text = deck_to_arena_text(commander_deck(), fmt="moxfield")
    blocks = sections(text)
    assert "Commander" in blocks, f"no Commander section:\n{text[:200]}"
    assert blocks["Commander"] == ["1 Smaug the Magnificent"]


def test_moxfield_export_is_1_commander_plus_99_deck():
    text = deck_to_arena_text(commander_deck(), fmt="moxfield")
    blocks = sections(text)
    assert qty(blocks["Commander"]) == 1
    assert qty(blocks["Deck"]) == 99, "the commander must not also sit in the Deck block"
    assert qty(blocks["Commander"]) + qty(blocks["Deck"]) == 100


def test_moxfield_export_lists_the_commander_exactly_once():
    """A 101-card list with a duplicated commander is rejected by Moxfield."""
    text = deck_to_arena_text(commander_deck(), fmt="moxfield")
    assert text.count("Smaug the Magnificent") == 1


def test_moxfield_is_the_default_format():
    deck = commander_deck()
    assert deck_to_arena_text(deck) == deck_to_arena_text(deck, fmt="moxfield")


def test_commander_section_comes_first():
    text = deck_to_arena_text(commander_deck(), fmt="moxfield")
    assert text.startswith("Commander\n1 Smaug the Magnificent\n")


def test_arena_format_has_no_commander_section():
    text = deck_to_arena_text(commander_deck(), fmt="arena")
    blocks = sections(text)
    assert "Commander" not in blocks
    assert qty(blocks["Deck"]) == 100, "arena keeps the commander in the deck block"


def test_export_resolves_commander_from_tags_when_field_absent():
    deck = commander_deck()
    del deck["commander"]
    text = deck_to_arena_text(deck, fmt="moxfield")
    assert sections(text)["Commander"] == ["1 Smaug the Magnificent"]
    assert qty(sections(text)["Deck"]) == 99


def test_partner_commanders_both_exported_and_both_removed_from_deck():
    deck = {
        "commander": ["Thrasios, Triton Hero", "Tymna the Weaver"],
        "main": [
            {"name": "Thrasios, Triton Hero", "qty": 1},
            {"name": "Tymna the Weaver", "qty": 1},
        ]
        + [{"name": f"Filler Card {i}", "qty": 1} for i in range(98)],
        "side": [],
    }
    blocks = sections(deck_to_arena_text(deck, fmt="moxfield"))
    assert blocks["Commander"] == ["1 Thrasios, Triton Hero", "1 Tymna the Weaver"]
    assert qty(blocks["Deck"]) == 98
    assert qty(blocks["Commander"]) + qty(blocks["Deck"]) == 100


def test_commander_not_in_mainboard_leaves_main_untouched():
    deck = {
        "commander": "Smaug the Magnificent",
        "main": [{"name": "Sol Ring", "qty": 1}],
        "side": [],
    }
    blocks = sections(deck_to_arena_text(deck, fmt="moxfield"))
    assert blocks["Commander"] == ["1 Smaug the Magnificent"]
    assert blocks["Deck"] == ["1 Sol Ring"]


def test_commander_match_is_case_insensitive():
    deck = {
        "commander": "smaug the magnificent",
        "main": [{"name": "Smaug the Magnificent", "qty": 1}, {"name": "Sol Ring", "qty": 1}],
        "side": [],
    }
    blocks = sections(deck_to_arena_text(deck, fmt="moxfield"))
    assert blocks["Deck"] == ["1 Sol Ring"]


def test_non_commander_deck_gets_no_commander_section():
    deck = {"main": [{"name": "Lightning Bolt", "qty": 4}], "side": []}
    text = deck_to_arena_text(deck, fmt="moxfield")
    assert "Commander" not in text
    assert text.startswith("Deck\n")


def test_sideboard_block_emitted_when_present():
    deck = {"main": [{"name": "Sol Ring", "qty": 1}], "side": [{"name": "Negate", "qty": 2}]}
    blocks = sections(deck_to_arena_text(deck, fmt="moxfield"))
    assert blocks["Sideboard"] == ["2 Negate"]


def test_unknown_format_is_rejected_by_name():
    with pytest.raises(ValueError) as excinfo:
        deck_to_arena_text({"main": []}, fmt="mtgo")
    assert "mtgo" in str(excinfo.value)
    for fmt in EXPORT_FORMATS:
        assert fmt in str(excinfo.value)


def test_export_round_trips_through_the_parser():
    """Exported text must parse back to the same 100 cards."""
    deck = commander_deck()
    reparsed = parse_decklist_text(deck_to_arena_text(deck, fmt="moxfield"))
    assert sum(c["qty"] for c in reparsed["main"]) == 100
    assert {c["name"] for c in reparsed["main"]} == {c["name"] for c in deck["main"]}

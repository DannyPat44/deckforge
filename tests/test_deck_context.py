"""The required deck context format, and the save paths that enforce it."""

import pytest

from deckforge_shared.deck_context import context_issues

DECK = {
    "commander": "Sephiroth, Fabled SOLDIER // Sephiroth, One-Winged Angel",
    "main": [
        {"name": "Sephiroth, Fabled SOLDIER // Sephiroth, One-Winged Angel", "qty": 1},
        {"name": "Warren Soultrader", "qty": 1},
        {"name": "Gravecrawler", "qty": 1},
    ],
    "side": [{"name": "Phyrexian Altar", "qty": 1}],
}
VALID = """Mono-black aristocrats: drain opponents with every death.

WINCONS:
1. Sephiroth (engine): stacks emblems.

COMBOS:
- Warren Soultrader + Gravecrawler + Sephiroth: infinite drain. Needs: 2 life.

RULES:
- When adding cards, prefer outlets because flipping takes 4 deaths.

SYNERGIES:
- Drivnod + emblems: no effect.

IMPROVEMENTS:
- Outlets: too few, so add free ones first.

LIMITS:
- Bracket 3.
"""
BAD = "Summary.\n\nNOTES:\n- x"


def issue(text: str) -> str:
    found = context_issues(text, DECK)
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize("text", ["", " \n", "Just a summary.", VALID])
def test_valid_contexts_have_no_issues(text):
    assert context_issues(text, DECK) == []


def test_missing_summary():
    assert "summary" in issue("RULES:\n- When cutting, start with removal.")


def test_summary_over_140_characters():
    assert "140" in issue("a" * 141)


def test_summary_is_one_sentence():
    assert "one sentence" in issue("First. Second.")


def test_only_the_summary_may_precede_the_sections():
    assert "Line 2" in issue("First.\nSecond.")


def test_unknown_section():
    assert "NOTES" in issue(BAD)


def test_sections_out_of_order():
    assert "order" in issue("S.\nLIMITS:\n- Bracket 3.\nWINCONS:\n1. A (b): c.")


def test_repeated_section():
    assert "twice" in issue("S.\nLIMITS:\n- a\nLIMITS:\n- b")


def test_empty_section():
    assert "LIMITS is empty" in issue("S.\nLIMITS:")


def test_text_after_a_heading():
    assert "own line" in issue("S.\nLIMITS: Bracket 3.")


def test_section_lines_must_be_list_items():
    assert "list item" in issue("S.\nLIMITS:\nBracket 3.")


def test_too_many_items():
    text = "S.\nRULES:\n" + "\n".join(f"- When {i}, do it." for i in range(7))
    assert issue(text) == "RULES has 7 items; the limit is 5."


@pytest.mark.parametrize("text", [
    "S.\nWINCONS:\n1. Sephiroth wins.",
    "S.\nCOMBOS:\n- Gravecrawler: infinite.",
    "S.\nRULES:\n- Cut removal.",
    "S.\nSYNERGIES:\n- Drivnod is bad.",
    "S.\nIMPROVEMENTS:\n- More outlets.",
])
def test_item_shapes(text):
    assert "should look like" in issue(text)


def test_combo_cards_must_be_in_the_mainboard():
    text = "S.\nCOMBOS:\n- Gravecrawler + Phyrexian Altar: mana."
    assert "Phyrexian Altar" in issue(text)


def test_word_limit():
    assert "300" in issue("S.\nLIMITS:\n- " + "word " * 300)


def test_prices_are_rejected():
    assert "price" in issue("S.\nLIMITS:\n- Buy Yawgmoth for $27.")


def save(server, name="D", **kwargs):
    return server.deck_save(name, DECK["main"], commander=DECK["commander"], **kwargs)


def test_deck_save_rejects_a_bad_context_and_writes_nothing(server, helpers):
    save(server, theme="Good.")
    with pytest.raises(ValueError, match="NOTES"):
        save(server, theme=BAD)
    assert helpers.read_deck("D")["theme"] == "Good."


def test_deck_save_override(server, helpers):
    save(server, theme=BAD, allow_invalid_context=True)
    assert helpers.read_deck("D")["theme"] == BAD


def test_deck_save_does_not_recheck_an_unchanged_context(server, helpers):
    save(server, theme=BAD, allow_invalid_context=True)
    save(server, theme=BAD)
    save(server)
    assert helpers.read_deck("D")["theme"] == BAD

"""The required deck context format, and the save paths that enforce it."""

import os

import pytest
import requests

from deckforge_shared import game_changers
from deckforge_shared.deck_context import context_issues
from deckforge_shared.game_changers import check_deck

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


def test_sections_take_any_number_of_items():
    wincons = "\n".join(f"{i}. Card {i} (engine): wins." for i in range(1, 8))
    synergies = "\n".join(f"- Card {i} + Card {i + 1}: do it." for i in range(6))
    assert context_issues(f"S.\nWINCONS:\n{wincons}\nSYNERGIES:\n{synergies}", DECK) == []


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
    assert "350" in issue("S.\nLIMITS:\n- " + "word " * 350)


def test_word_limit_leaves_room_past_300():
    text = "S.\nLIMITS:\n- " + "word " * 320
    assert not any("words; the limit" in i for i in context_issues(text, DECK))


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


CHANGERS = {"Rhystic Study", "Cyclonic Rift", "Tergrid, God of Fright // Tergrid's Lantern"}


@pytest.fixture
def changers(monkeypatch):
    monkeypatch.setattr(game_changers, "game_changers", lambda: game_changers.keys(CHANGERS))


def limits(text, *names):
    return check_deck({"theme": f"S.\n\nLIMITS:\n- {text}", "main": [{"name": n, "qty": 1} for n in names]})


@pytest.mark.parametrize("text", [
    "Bracket 3 with two Game Changers.",
    "Game Changers: 2.",
    "Bracket 3, at most 3 Game Changers.",
    "No two-card infinites.",
])
def test_true_game_changer_claims_pass(changers, text):
    assert limits(text, "Rhystic Study", "Cyclonic Rift", "Mystic Remora") == []


@pytest.mark.parametrize("text", ["Three Game Changers.", "Game Changers: 1.", "No Game Changers."])
def test_wrong_game_changer_count_names_the_real_ones(changers, text):
    (found,) = limits(text, "Rhystic Study", "Cyclonic Rift", "Mystic Remora")
    assert "has 2 (Cyclonic Rift, Rhystic Study)" in found


def test_game_changers_match_by_front_face(changers):
    assert limits("One Game Changer.", "Tergrid, God of Fright") == []


def test_too_many_game_changers_for_the_bracket(changers):
    (found,) = limits("Bracket 2.", "Rhystic Study")
    assert "Bracket 2 allows 0" in found


def test_game_changers_are_not_checked_without_the_list(monkeypatch):
    monkeypatch.setattr(game_changers, "game_changers", lambda: None)
    assert limits("Nine Game Changers.") == []


def test_game_changers_are_not_fetched_unless_mentioned(monkeypatch):
    monkeypatch.setattr(game_changers, "game_changers", lambda: pytest.fail("fetched"))
    assert check_deck({"theme": "Just a summary.", "main": []}) == []


def test_game_changer_list_is_downloaded_once_and_survives_an_outage(monkeypatch, tmp_path):
    path = tmp_path / "game_changers.json"
    monkeypatch.setattr(game_changers, "LIST_PATH", path)
    calls = []

    def fake_get(*args, **kwargs):
        calls.append(args)
        if len(calls) > 1:
            raise requests.ConnectionError
        res = requests.Response()
        res.status_code = 200
        res._content = b'{"data": [{"name": "Rhystic Study"}]}'
        return res

    monkeypatch.setattr(game_changers.requests, "get", fake_get)
    assert game_changers.game_changers() == {"rhystic study"}
    assert game_changers.game_changers() == {"rhystic study"}
    assert len(calls) == 1

    os.utime(path, (0, 0))
    assert game_changers.game_changers() == {"rhystic study"}
    assert len(calls) == 2


def test_reading_a_deck_reports_a_bad_context(server):
    save(server, theme=BAD, allow_invalid_context=True)
    for result in (server.deck_context("D"), server.deck_get("D"), save(server)):
        assert "NOTES" in result["context_issues"][0]


def test_reading_a_deck_with_a_good_context_reports_nothing(server):
    save(server, theme=VALID)
    for result in (server.deck_context("D"), server.deck_get("D"), save(server)):
        assert "context_issues" not in result


def test_web_reports_a_bad_context_on_load_and_save(store, monkeypatch):
    pytest.importorskip("fastapi", reason="web tests need deckforge_web/backend/venv")
    from app import cache
    from app.routers import decks
    from app.schemas import DeckSaveIn

    monkeypatch.setattr(cache, "get_cards_bulk", lambda names: {})
    store._save_deck_raw("D", {"name": "D", "main": [], "side": [], "theme": BAD})
    assert "NOTES" in decks.get_deck("D").context_issues[0]
    assert "NOTES" in decks.save_deck("D", DeckSaveIn(theme=BAD, revision=store.deck_revision("D"))).context_issues[0]
    assert decks.save_deck("D", DeckSaveIn(theme="Good.", revision=store.deck_revision("D"))).context_issues == []


def test_curve_section():
    assert context_issues("S.\n\nCURVE:\n- Turn two: too crowded.", DECK) == []


def test_deck_context_includes_the_mana_curve(server, monkeypatch):
    monkeypatch.setattr(server, "_scryfall_collection", lambda names: {
        "gravecrawler": {"mana_cost": "{B}", "cmc": 1, "type_line": "Creature"},
    })
    save(server, theme="Good.")
    assert server.deck_context("D")["mana_curve"]["average_mana_value"] == 1


def test_deck_context_works_without_scryfall(server, offline):
    save(server, theme="Good.")
    assert server.deck_context("D") == {"name": "D", "context": "Good."}

"""Tag groups: a deck's tags filed under a few named headings, like generator/amplifier/payoff."""

import pytest

CARDS = [{"name": "Restoration Angel", "qty": 1, "tags": ["blink"]}]
GROUPS = {"amplifier": ["blink"], "payoff": ["removal", "card-draw"]}


def test_groups_are_trimmed_lowercased_and_each_tag_filed_once(store):
    raw = {" Generator ": ["Tokens", "tokens", " ramp "], "payoff": ["ramp", "payoff"], "empty": []}
    assert store.normalize_tag_groups(raw) == {"generator": ["tokens", "ramp"], "payoff": ["payoff"]}


@pytest.mark.parametrize("bad", [["blink"], {"amplifier": "blink"}, {"amplifier": [1]}])
def test_a_badly_shaped_group_map_is_refused(store, bad):
    with pytest.raises(ValueError, match="tag_groups"):
        store.normalize_tag_groups(bad)


def test_a_save_that_does_not_mention_groups_keeps_them(store, helpers):
    store._save_deck_raw("D", {"name": "D", "main": CARDS, "side": [], "tag_groups": GROUPS})
    store._save_deck_raw("D", {"name": "D", "main": CARDS, "side": []})
    assert helpers.read_deck("D")["tag_groups"] == GROUPS


def test_an_empty_group_map_clears_them(store, helpers):
    store._save_deck_raw("D", {"name": "D", "main": CARDS, "side": [], "tag_groups": GROUPS})
    store._save_deck_raw("D", {"name": "D", "main": CARDS, "side": [], "tag_groups": {}})
    assert "tag_groups" not in helpers.read_deck("D")


def test_mcp_deck_save_sets_keeps_and_clears_groups(server, helpers):
    server.deck_save("D", CARDS, tag_groups={"Amplifier": ["Blink"]})
    assert helpers.read_deck("D")["tag_groups"] == {"amplifier": ["blink"]}
    server.deck_save("D", CARDS)
    assert server.deck_get("D")["tag_groups"] == {"amplifier": ["blink"]}
    server.deck_save("D", CARDS, tag_groups={})
    assert "tag_groups" not in helpers.read_deck("D")

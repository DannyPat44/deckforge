"""Curve statistics computed from a deck's cards."""

import pytest

from deckforge_shared.mana_curve import curve_stats

CARDS = {
    "boss": {"mana_cost": "{2}{U}", "cmc": 3, "type_line": "Legendary Creature"},
    "cantrip": {"mana_cost": "{U}", "cmc": 1, "type_line": "Instant"},
    "big": {"mana_cost": "{5}{U}{U}", "cmc": 7, "type_line": "Sorcery"},
    "room": {"mana_cost": "{2}{B} // {6}{B}{B}", "cmc": 11, "type_line": "Enchantment"},
    "hybrid": {"mana_cost": "{X}{2/W}{W/U}", "cmc": 3, "type_line": "Sorcery"},
    "island": {"mana_cost": "", "cmc": 0, "type_line": "Basic Land — Island"},
    "modal": {
        "mana_cost": "{2}{B}{B}",
        "cmc": 4,
        "type_line": "Instant // Land",
        "layout": "modal_dfc",
        "oracle_text": "Destroy target creature. // This land enters tapped.\n{T}: Add {B}.",
    },
    "guildgate": {"type_line": "Land — Gate", "oracle_text": "This land enters tapped.\n{T}: Add {U}."},
    "shock": {
        "type_line": "Land — Island Swamp",
        "oracle_text": "As this land enters, you may pay 2 life. If you don't, it enters tapped.",
    },
    "wilds": {
        "type_line": "Land",
        "oracle_text": "{T}, Sacrifice this land: Search your library for a basic land card, "
        "put it onto the battlefield tapped, then shuffle.",
    },
    "cottage": {
        "type_line": "Land — Swamp",
        "oracle_text": "This land enters tapped unless you control three or more other Swamps.",
    },
    "fast": {
        "type_line": "Land",
        "oracle_text": "This land enters tapped unless you control two or fewer other lands.",
    },
    "journal": {
        "mana_cost": "{1}{B}",
        "cmc": 2,
        "type_line": "Legendary Artifact // Legendary Land",
        "layout": "transform",
        "oracle_text": "Transform it. // {T}: Add {B}.",
    },
}


def line(name, qty=1, *tags):
    return {"name": name, "qty": qty, "tags": list(tags)}


def stats(*lines, commander=None, tag_groups=None):
    found = curve_stats({"main": list(lines), "commander": commander, "tag_groups": tag_groups or {}}, CARDS)
    assert found
    return found


def test_lands_are_left_out_of_the_average():
    found = stats(line("Cantrip", 2), line("Big"), line("Island", 10))
    assert found["lands"] == 10
    assert found["average_mana_value"] == 3.0
    assert counts(found, "1") == (0, 2)
    assert counts(found, "7+") == (0, 1)
    assert counts(found, "4") == (0, 0)


def test_split_cards_count_at_their_first_half():
    assert stats(line("Room // Hall"))["average_mana_value"] == 3


def test_hybrid_and_x_costs():
    assert stats(line("Hybrid"), line("Island"))["average_mana_value"] == 3


def test_a_card_that_transforms_into_a_land_is_a_spell():
    found = stats(line("Journal"), line("Island"))
    assert (found["lands"], found["modal_lands"]) == (1, [])
    assert found["becomes_land"] == ["Journal"]
    assert found["colors"]["B"]["sources"] == 1
    assert found["odds"] == stats(line("Cantrip"), line("Island"))["odds"]


def test_a_modal_spell_that_mentions_transforming_is_still_a_land():
    card = CARDS["modal"] | {"oracle_text": "Transform target creature. // {T}: Add {B}."}
    found = curve_stats({"main": [line("Modal")]}, {"modal": card})
    assert found and found["modal_lands"] == ["Modal"]


def test_average_by_tag():
    found = stats(line("Cantrip", 3, "draw"), line("Big", 1, "draw", "finisher"))
    assert found["average_by_tag"] == {"draw": 2.5, "finisher": 7.0}


def test_a_tag_group_averages_each_card_once():
    groups = {"payoff": ["draw", "finisher"], "amplifier": ["blink"]}
    found = stats(line("Cantrip", 3, "draw"), line("Big", 1, "draw", "finisher"), tag_groups=groups)
    assert found["average_by_tag_group"] == {"payoff": 2.5}


def counts(found, value):
    bucket = found["by_mana_value"][value]
    return bucket["permanents"], bucket["spells"]


def odds(found):
    return {o["label"]: (o["lands_only"], o["with_modal"]) for o in found["odds"]}


def test_odds_use_the_library_without_the_commander():
    # 99 cards, 37 lands, 10 seen by turn 3. Checked by simulation.
    found = odds(stats(line("Boss"), line("Cantrip", 62), line("Island", 37), commander="Boss"))
    assert found["3 mana on turn 3 (for Boss)"] == (0.8, 0.8)
    assert found["2 to 4 lands in the opening hand"] == (0.75, 0.75)
    assert "4 mana on turn 4" in found


def test_a_deck_of_only_lands_has_no_chance_of_missing_them():
    assert odds(stats(line("Island", 60)))["4 mana on turn 4"] == (1.0, 1.0)


def test_spells_that_can_be_lands_count_as_extra_lands():
    found = stats(line("Boss"), line("Cantrip", 64), line("Island", 33), line("Modal", 2), commander="Boss")
    assert found["lands"] == 33
    assert found["modal_lands"] == ["Modal", "Modal"]
    # Simulated: 71% with 33 lands, 75% with two more that enter tapped.
    assert odds(found)["3 mana on turn 3 (for Boss)"] == (0.71, 0.75)
    assert found["by_mana_value"]["3"]["on_curve"] == {"lands_only": 0.71, "with_modal": 0.75}


def test_modal_lands_are_mana_sources():
    assert stats(line("Modal"), line("Island"))["colors"]["B"]["sources"] == 1


def test_lands_that_enter_tapped():
    found = stats(*(line(n) for n in ("Guildgate", "Shock", "Wilds", "Cottage", "Island", "Modal")))
    assert found["tapped_lands"] == {
        "always": ["Guildgate", "Wilds", "Modal"],
        "sometimes": ["Shock", "Cottage"],
    }


def test_tapped_lands_lower_the_odds():
    # Simulated separately: 18 untapped and 18 tapped lands, 2 mana on turn 2.
    spells = line("Cantrip", 63)
    tapped = stats(spells, line("Island", 18), line("Guildgate", 18))
    untapped = stats(spells, line("Island", 36))
    assert tapped["by_mana_value"]["2"]["on_curve"]["lands_only"] == pytest.approx(0.797, abs=0.01)
    assert untapped["by_mana_value"]["2"]["on_curve"]["lands_only"] == pytest.approx(0.905, abs=0.01)


def test_conditional_lands_depend_on_the_turn():
    cottage = stats(line("Cottage", 60))["by_mana_value"]
    assert cottage["3"]["on_curve"]["lands_only"] == 0
    assert cottage["4"]["on_curve"]["lands_only"] == 1
    fast = stats(line("Fast", 60))["by_mana_value"]
    assert fast["3"]["on_curve"]["lands_only"] == 1
    assert fast["4"]["on_curve"]["lands_only"] == 0


def test_untapped_land_on_turn_one():
    label = "1 mana on turn 1"
    assert odds(stats(line("Guildgate", 60)))[label] == (0, 0)
    assert odds(stats(line("Cottage", 60)))[label] == (0, 0)
    assert odds(stats(line("Shock", 60)))[label] == (1.0, 1.0)
    assert odds(stats(line("Fast", 60)))[label] == (1.0, 1.0)


def test_unknown_cards_are_named():
    assert stats(line("Cantrip"), line("Mystery"))["not_counted"] == ["Mystery"]


def test_no_cards():
    assert curve_stats({"main": []}, CARDS) is None


def test_permanents_and_spells_are_split():
    found = stats(line("Boss"), line("Hybrid"))
    assert counts(found, "3") == (1, 1)


def test_median_and_total():
    found = stats(line("Cantrip", 2), line("Big"))
    assert (found["median_mana_value"], found["total_mana_value"]) == (1, 9)


def test_color_costs_and_sources():
    cards = CARDS | {
        "dual": {"type_line": "Land — Island Swamp", "oracle_text": "({T}: Add {U} or {B}.)"},
        "tower": {"type_line": "Land", "oracle_text": "{T}: Add one mana of any color."},
        "rock": {"type_line": "Artifact", "mana_cost": "{2}", "cmc": 2, "oracle_text": "{T}: Add {C}."},
        "gift": {
            "type_line": "Instant",
            "mana_cost": "{U}",
            "cmc": 1,
            "oracle_text": "Counter target spell. Its controller creates a Treasure token. "
            '(It has "Add one mana of any color.")',
        },
    }
    names = ("Big", "Room // Hall", "Dual", "Tower", "Rock", "Gift")
    found = curve_stats({"main": [line(n) for n in names]}, cards)
    assert found
    assert found["colors"] == {
        "U": {"symbols": 3, "sources": 2},
        "B": {"symbols": 3, "sources": 2},
    }

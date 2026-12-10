"""Curve statistics computed from a deck's cards."""


from deckforge_shared.mana_curve import curve_stats

CARDS = {
    "boss": {"mana_cost": "{2}{U}", "cmc": 3, "type_line": "Legendary Creature"},
    "cantrip": {"mana_cost": "{U}", "cmc": 1, "type_line": "Instant"},
    "big": {"mana_cost": "{5}{U}{U}", "cmc": 7, "type_line": "Sorcery"},
    "room": {"mana_cost": "{2}{B} // {6}{B}{B}", "cmc": 11, "type_line": "Enchantment"},
    "hybrid": {"mana_cost": "{X}{2/W}{W/U}", "cmc": 3, "type_line": "Sorcery"},
    "island": {"mana_cost": "", "cmc": 0, "type_line": "Basic Land — Island"},
    "journal": {"mana_cost": "{1}{B}", "cmc": 2, "type_line": "Legendary Artifact // Legendary Land"},
}


def line(name, qty=1, *tags):
    return {"name": name, "qty": qty, "tags": list(tags)}


def stats(*lines, commander=None):
    found = curve_stats({"main": list(lines), "commander": commander}, CARDS)
    assert found
    return found


def test_lands_are_left_out_of_the_average():
    found = stats(line("Cantrip", 2), line("Big"), line("Island", 10))
    assert found["lands"] == 10
    assert found["average_mana_value"] == 3.0
    assert found["by_mana_value"]["1"] == {"permanents": 0, "spells": 2}
    assert found["by_mana_value"]["7+"] == {"permanents": 0, "spells": 1}
    assert found["by_mana_value"]["4"] == {"permanents": 0, "spells": 0}


def test_split_cards_count_at_their_first_half():
    assert stats(line("Room // Hall"))["average_mana_value"] == 3


def test_hybrid_and_x_costs():
    assert stats(line("Hybrid"), line("Island"))["average_mana_value"] == 3


def test_a_card_that_transforms_into_a_land_is_a_spell():
    assert stats(line("Journal"))["lands"] == 0


def test_average_by_tag():
    found = stats(line("Cantrip", 3, "draw"), line("Big", 1, "draw", "finisher"))
    assert found["average_by_tag"] == {"draw": 2.5, "finisher": 7.0}


def test_odds_use_the_library_without_the_commander():
    # 99 cards, 37 lands, 10 seen by turn 3: P(at least 3 lands) from the hypergeometric distribution.
    found = stats(line("Boss"), line("Cantrip", 62), line("Island", 37), commander="Boss")
    assert found["odds"]["3 lands on turn 3 (enough for Boss)"] == 0.8
    assert found["odds"]["2 to 4 lands in the opening hand"] == 0.75
    assert "4 lands on turn 4" in found["odds"]


def test_a_deck_of_only_lands_has_no_chance_of_missing_them():
    assert stats(line("Island", 60))["odds"]["4 lands on turn 4"] == 1.0


def test_unknown_cards_are_named():
    assert stats(line("Cantrip"), line("Mystery"))["not_counted"] == ["Mystery"]


def test_no_cards():
    assert curve_stats({"main": []}, CARDS) is None


def test_permanents_and_spells_are_split():
    found = stats(line("Boss"), line("Hybrid"))
    assert found["by_mana_value"]["3"] == {"permanents": 1, "spells": 1}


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

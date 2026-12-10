"""Mana curve statistics for a deck."""

import re
from collections import defaultdict
from math import comb
from statistics import median

from deckforge_shared.decklist_text import _primary_face

TOP_BUCKET = 7
HAND_SIZE = 7
SWAP_TAGS = {"swap-in", "swap-out"}
BASIC_TYPES = {"Plains": "W", "Island": "U", "Swamp": "B", "Mountain": "R", "Forest": "G"}
_ANY_COLOR = re.compile(r"any (one )?(color|type)|chosen color|color identity|any combination of colors")


def _mana_sources(card: dict) -> set[str]:
    """Colors a permanent's own text makes mana in; "any" stands for all of them."""
    types = (card.get("type_line") or "").split(" // ")[0]
    if "Instant" in types or "Sorcery" in types:
        return set()
    colors = {color for basic, color in BASIC_TYPES.items() if basic in types}
    # Reminder text describes tokens such as Treasures, not this card.
    text = re.sub(r"\([^)]*\)", "", card.get("oracle_text") or "")
    for clause in re.findall(r"\badd [^.]*", text, re.IGNORECASE):
        colors |= set(re.findall(r"\{([WUBRG])\}", clause))
        if _ANY_COLOR.search(clause):
            colors.add("any")
    return colors


def _mana_value(card: dict) -> float:
    cost = card.get("mana_cost") or ""
    # Split cards and Rooms have the sum of both halves as their mana value,
    # but are cast one half at a time.
    if " // " not in cost:
        return card.get("cmc") or 0
    total = 0
    for symbol in re.findall(r"\{([^}]+)\}", cost.split(" // ")[0]):
        generic = symbol.split("/")[0]
        total += int(generic) if generic.isdigit() else 0 if generic == "X" else 1
    return total


def _chance_of_lands(lands: int, library: int, seen: int, at_least: int, at_most: int) -> float:
    seen = min(seen, library)
    hits = sum(comb(lands, k) * comb(library - lands, seen - k) for k in range(at_least, min(at_most, seen) + 1))
    return round(hits / comb(library, seen), 2)


def curve_stats(deck: dict, cards: dict[str, dict]) -> dict | None:
    """
    Curve numbers for a deck's mainboard. `cards` maps lowercase front-face
    names to Scryfall card data.

    The odds ignore ramp and mulligans, and assume a card drawn every turn,
    as in multiplayer.
    """
    buckets = [{"permanents": 0, "spells": 0} for _ in range(TOP_BUCKET + 1)]
    symbols: dict[str, int] = defaultdict(int)
    sources: dict[str, int] = defaultdict(int)
    by_tag: dict[str, list[float]] = defaultdict(list)
    values: list[float] = []
    not_counted: list[str] = []
    lands = library = 0
    commander = deck.get("commander") or ""
    commanders = {commander} if isinstance(commander, str) else set(commander)
    goals = {4: "4 lands on turn 4"}

    for line in deck.get("main") or []:
        name, qty = line["name"], line["qty"]
        card = cards.get(_primary_face(name).lower())
        if card is None:
            not_counted.append(name)
            continue
        is_commander = name in commanders
        library += 0 if is_commander else qty
        for color in _mana_sources(card):
            sources[color] += qty
        types = (card.get("type_line") or "").split(" // ")[0]
        if "Land" in types:
            lands += qty
            continue
        value = _mana_value(card)
        values += [value] * qty
        kind = "spells" if "Instant" in types or "Sorcery" in types else "permanents"
        buckets[min(int(value), TOP_BUCKET)][kind] += qty
        for color in re.findall(r"[WUBRG]", card.get("mana_cost") or ""):
            symbols[color] += qty
        for tag in set(line.get("tags") or []) - SWAP_TAGS:
            by_tag[tag] += [value] * qty
        if is_commander:
            n = int(value)
            goals[n] = f"{n} lands on turn {n} (enough for {_primary_face(name)})"

    if not library:
        return None
    odds = {"2 to 4 lands in the opening hand": _chance_of_lands(lands, library, HAND_SIZE, 2, 4)}
    for n, label in sorted(goals.items()):
        odds[label] = _chance_of_lands(lands, library, HAND_SIZE + n, n, library)
    return {
        "lands": lands,
        "average_mana_value": round(sum(values) / len(values), 2) if values else 0,
        "median_mana_value": median(values) if values else 0,
        "total_mana_value": sum(values),
        "by_mana_value": {f"{n}+" if n == TOP_BUCKET else str(n): count for n, count in enumerate(buckets)},
        "colors": {c: {"symbols": symbols[c], "sources": sources[c] + sources["any"]} for c in "WUBRG" if symbols[c]},
        "average_by_tag": {t: round(sum(v) / len(v), 2) for t, v in sorted(by_tag.items())},
        "odds": odds,
        "not_counted": not_counted,
    }

"""Mana curve statistics for a deck."""

import re
from collections import defaultdict
from collections.abc import Callable
from functools import partial
from math import comb
from statistics import median

from deckforge_shared.decklist_text import _primary_face

TOP_BUCKET = 7
HAND_SIZE = 7
SWAP_TAGS = {"swap-in", "swap-out"}
BASIC_TYPES = {"Plains": "W", "Island": "U", "Swamp": "B", "Mountain": "R", "Forest": "G"}
_ANY_COLOR = re.compile(r"any (one )?(color|type)|chosen color|color identity|any combination of colors")


def _is_land(type_line: str) -> bool:
    return "Land" in type_line


def _has_land_back(card: dict, layout: str) -> bool:
    front, _, back = (card.get("type_line") or "").partition(" // ")
    return card.get("layout") == layout and not _is_land(front) and _is_land(back)


def _is_modal_land(card: dict) -> bool:
    """A spell whose back can be played as a land."""
    return _has_land_back(card, "modal_dfc")


def _becomes_land(card: dict) -> bool:
    """A card that can turn into a land later, but never counts as a land drop."""
    return _has_land_back(card, "transform")


def _land_text(card: dict) -> str:
    text = card.get("oracle_text") or ""
    return text.split(" // ")[-1] if _is_modal_land(card) else text


def _tapped(card: dict) -> str | None:
    """Whether a land enters tapped: "always", "sometimes" or None."""
    text = _land_text(card).lower()
    # Evolving Wilds and friends fetch a tapped land.
    if "search your library" in text and "battlefield tapped" in text:
        return "sometimes" if "untap that land" in text else "always"
    if not re.search(r"\benters (the battlefield )?tapped", text):
        return None
    return "sometimes" if "unless" in text or "if you don't" in text else "always"


def _untapped_on(card: dict, turn: int) -> bool:
    """Whether a land played on this turn can be tapped for mana right away."""
    tapped = _tapped(card)
    if tapped != "sometimes":
        return tapped is None
    text = _land_text(card).lower()
    if "or fewer" in text:
        return turn <= 3
    if re.search(r"(three|four) or more", text):
        return turn >= 4
    return turn >= 2 if "unless you control" in text else True


def _mana_sources(card: dict) -> set[str]:
    """Colors a permanent makes mana in; "any" stands for all of them."""
    front, _, back = (card.get("type_line") or "").partition(" // ")
    types = back if _is_modal_land(card) or _becomes_land(card) else front
    if "Instant" in types or "Sorcery" in types:
        return set()
    colors = {color for basic, color in BASIC_TYPES.items() if basic in types}
    # Reminder text describes tokens such as Treasures, not this card.
    text = re.sub(r"\([^)]*\)", "", _land_text(card))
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


def _chance_of_mana(untapped: int, tapped: int, library: int, turn: int) -> float:
    """
    Exact chance of a land drop on every turn up to this one, with this turn's
    land untapped. Tapped lands are played first, while they cost nothing.
    """
    # (untapped, tapped) lands drawn so far, and how many of each are played -> probability.
    states: dict[tuple[int, int, int, int], float] = {}
    others = library - untapped - tapped
    hand = min(HAND_SIZE, library)
    for u in range(min(untapped, hand) + 1):
        for t in range(min(tapped, hand - u) + 1):
            ways = comb(untapped, u) * comb(tapped, t) * comb(others, hand - u - t)
            states[u, t, 0, 0] = ways / comb(library, hand)

    for now in range(1, turn + 1):
        left = library - hand - (now - 1)
        following: dict[tuple[int, int, int, int], float] = defaultdict(float)
        for (u, t, played_u, played_t), p in states.items():
            draws = {(u, t): 1.0}
            if left > 0:
                draws = {
                    (u + 1, t): (untapped - u) / left,
                    (u, t + 1): (tapped - t) / left,
                    (u, t): (left - (untapped - u) - (tapped - t)) / left,
                }
            for (du, dt), chance in draws.items():
                if now < turn and dt > played_t:
                    following[du, dt, played_u, played_t + 1] += p * chance
                elif du > played_u:
                    following[du, dt, played_u + 1, played_t] += p * chance
        states = following
    return round(sum(states.values()), 2)


def curve_stats(deck: dict, cards: dict[str, dict]) -> dict | None:
    """
    Curve numbers for a deck's mainboard. `cards` maps lowercase front-face
    names to Scryfall card data.

    The odds ignore ramp and mulligans, and assume a card drawn every turn,
    as in multiplayer. Each comes both ways: counting only true lands, and
    also counting the spells that can be played as lands.
    """
    buckets = [{"permanents": 0, "spells": 0} for _ in range(TOP_BUCKET + 1)]
    symbols: dict[str, int] = defaultdict(int)
    sources: dict[str, int] = defaultdict(int)
    by_tag: dict[str, list[float]] = defaultdict(list)
    by_group: dict[str, list[float]] = defaultdict(list)
    groups = deck.get("tag_groups") or {}
    values: list[float] = []
    not_counted: list[str] = []
    land_cards: list[dict] = []
    modal_cards: list[dict] = []
    becomes_land: list[str] = []
    library = 0
    commander = deck.get("commander") or ""
    commanders = {commander} if isinstance(commander, str) else set(commander)
    goals = {1: "1 mana on turn 1", 4: "4 mana on turn 4"}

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
        if _is_land(types):
            land_cards += [card | {"name": _primary_face(name)}] * qty
            continue
        if _is_modal_land(card):
            modal_cards += [card | {"name": _primary_face(name)}] * qty
        if _becomes_land(card):
            becomes_land += [_primary_face(name)] * qty
        value = _mana_value(card)
        values += [value] * qty
        kind = "spells" if "Instant" in types or "Sorcery" in types else "permanents"
        buckets[min(int(value), TOP_BUCKET)][kind] += qty
        for color in re.findall(r"[WUBRG]", card.get("mana_cost") or ""):
            symbols[color] += qty
        tags = set(line.get("tags") or []) - SWAP_TAGS
        for tag in tags:
            by_tag[tag] += [value] * qty
        for group, members in groups.items():
            if tags & set(members):
                by_group[group] += [value] * qty
        if is_commander:
            n = int(value)
            goals[n] = f"{n} mana on turn {n} (for {_primary_face(name)})"

    if not library:
        return None

    def on_curve(turn: int, pool: list[dict]) -> float:
        untapped = sum(_untapped_on(card, turn) for card in pool)
        return _chance_of_mana(untapped, len(pool) - untapped, library, turn)

    def both_ways(chance: Callable[[list[dict]], float]) -> dict[str, float]:
        return {"lands_only": chance(land_cards), "with_modal": chance(land_cards + modal_cards)}

    curve = {n: both_ways(partial(on_curve, n)) for n in {*goals, *range(1, TOP_BUCKET + 1)} if n > 0}
    odds = [
        {
            "label": "2 to 4 lands in the opening hand",
            **both_ways(lambda pool: _chance_of_lands(len(pool), library, HAND_SIZE, 2, 4)),
        }
    ]
    odds += [{"label": label, **curve[n]} for n, label in sorted(goals.items()) if n > 0]
    every_land = land_cards + modal_cards
    return {
        "lands": len(land_cards),
        "modal_lands": [c["name"] for c in modal_cards],
        "becomes_land": becomes_land,
        "tapped_lands": {
            kind: [c["name"] for c in every_land if _tapped(c) == kind] for kind in ("always", "sometimes")
        },
        "average_mana_value": round(sum(values) / len(values), 2) if values else 0,
        "median_mana_value": median(values) if values else 0,
        "total_mana_value": sum(values),
        "by_mana_value": {
            f"{n}+" if n == TOP_BUCKET else str(n): count | {"on_curve": curve.get(n)}
            for n, count in enumerate(buckets)
        },
        "colors": {c: {"symbols": symbols[c], "sources": sources[c] + sources["any"]} for c in "WUBRG" if symbols[c]},
        "average_by_tag": {t: round(sum(v) / len(v), 2) for t, v in sorted(by_tag.items())},
        "average_by_tag_group": {g: round(sum(v) / len(v), 2) for g, v in by_group.items()},
        "odds": odds,
        "not_counted": not_counted,
    }

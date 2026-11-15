"""
Tokens: which ones a set of decks can make, and which of those are owned.

The source is Scryfall's all_parts, which links each card to the exact token
printings it creates. It covers only the cards actually in a deck (not a
Moxfield maybeboard) and includes emblems, which Moxfield's own deck token
list leaves out.

A token is identified by what it IS on the table, not by its name: "Spirit"
covers a 1/1 white flier, a 3/1 white flier, a 2/2 blue card-drawer and a
colorless 1/1 that can't block, and "Starscape Cleric" is both a card and a
token. Two printings are the same token when name, type line, power,
toughness, colors and rules text all agree -- which is what lets forty
different Treasure printings collapse to one row, and keeps the four
Spirits apart.
"""

import re
from typing import Any

# Tokens that stand in for "a copy of something" rather than being a fixed
# object. Worth having, but no single card fills every use.
HELPER_TOKEN_NAMES = frozenset({"copy"})

TOKEN_LAYOUTS = frozenset({"token", "double_faced_token", "emblem"})

COLOR_NAMES = {"W": "White", "U": "Blue", "B": "Black", "R": "Red", "G": "Green"}
COLOR_ORDER = "WUBRG"


def _faces(card: dict) -> list:
    return card.get("card_faces") or [card]


def _field(card: dict, name: str) -> Any:
    """A top-level field, or the front face's for a double-faced token."""
    value = card.get(name)
    if value is None and card.get("card_faces"):
        value = card["card_faces"][0].get(name)
    return value


def _rules_text(card: dict) -> str:
    text = " // ".join(f.get("oracle_text") or "" for f in _faces(card)).strip(" /")
    return re.sub(r"\s+", " ", text).strip()


def _colors(card: dict) -> str:
    colors = card.get("colors")
    if colors is None:
        colors = [c for f in _faces(card) for c in (f.get("colors") or [])]
    return "".join(c for c in COLOR_ORDER if c in set(colors))


def is_token(card: dict) -> bool:
    type_line = card.get("type_line") or ""
    return (card.get("layout") in TOKEN_LAYOUTS
            or type_line.startswith("Token")
            or type_line.startswith("Emblem"))


def identity(card: dict) -> tuple:
    """What makes two token printings the same token at the table."""
    return (
        (card.get("name") or "").strip().lower(),
        (card.get("type_line") or "").strip().lower(),
        _field(card, "power"),
        _field(card, "toughness"),
        _colors(card),
        _rules_text(card).lower(),
    )


def kind(card: dict) -> str:
    if "Emblem" in (card.get("type_line") or ""):
        return "emblem"
    if (card.get("name") or "").strip().lower() in HELPER_TOKEN_NAMES:
        return "helper"
    return "token"


def describe(card: dict) -> dict:
    power, toughness = _field(card, "power"), _field(card, "toughness")
    colors = _colors(card)
    return {
        "name": card.get("name"),
        "pt": f"{power}/{toughness}" if power is not None else "",
        "colors": "/".join(COLOR_NAMES[c] for c in colors) or "Colorless",
        "type_line": card.get("type_line") or "",
        "text": _rules_text(card),
        "kind": kind(card),
    }


def color_section(colors: str) -> str:
    """Box section a token files under: its color, Multicolor or Colorless."""
    return colors if "/" not in colors else "Multicolor"

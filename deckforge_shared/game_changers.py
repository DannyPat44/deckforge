"""Checks a deck's context against its cards: the format, plus its Game Changer claims."""

import json
import logging
import re
import time
from collections.abc import Iterable

import requests

from deckforge_shared.deck_context import context_issues
from deckforge_shared.decklist_text import _primary_face
from deckforge_shared.scryfall_common import REQUEST_HEADERS, SCRYFALL_BASE
from deckforge_shared.storage import CACHE_DIR

log = logging.getLogger(__name__)

LIST_PATH = CACHE_DIR / "game_changers.json"  # a fetched list: machine-local, like the card cache
LIST_MAX_AGE_SECONDS = 7 * 24 * 3600
BRACKET_ALLOWANCE = {1: 0, 2: 0, 3: 3}
NUMBERS = {"no": 0, "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}

_NUMBER = rf"({'|'.join(NUMBERS)}|\d+)"
# "at most three Game Changers" is a policy, not a claim about this deck.
_CLAIM = re.compile(rf"(?<!at most )(?<!up to )\b{_NUMBER} Game Changers?|Game Changers?: {_NUMBER}\b", re.IGNORECASE)
_BRACKET = re.compile(r"\bBracket (\d)", re.IGNORECASE)


def keys(names: Iterable[str]) -> frozenset[str]:
    return frozenset(_primary_face(n).lower() for n in names)


def game_changers() -> frozenset[str] | None:
    """Scryfall's current Game Changers as card keys, or None if they can't be had."""
    try:
        if time.time() - LIST_PATH.stat().st_mtime < LIST_MAX_AGE_SECONDS:
            return keys(json.loads(LIST_PATH.read_text()))
    except (OSError, ValueError):
        pass
    try:
        res = requests.get(
            f"{SCRYFALL_BASE}/cards/search",
            params={"q": "is:gamechanger"},
            headers=REQUEST_HEADERS,
            timeout=5,
        )
        res.raise_for_status()
        names = [c["name"] for c in res.json()["data"]]
        LIST_PATH.write_text(json.dumps(names))
        return keys(names)
    except (requests.RequestException, KeyError, ValueError) as exc:
        log.warning("Couldn't download the Game Changers list: %s", exc)
    try:
        return keys(json.loads(LIST_PATH.read_text()))
    except (OSError, ValueError):
        return None


def stated_bracket(text: str) -> int | None:
    """The bracket a deck context says the deck is built for, if it says one."""
    match = _BRACKET.search(text)
    return int(match[1]) if match else None


def check_deck(deck: dict) -> list[str]:
    """Everything wrong with a deck's context, in plain language. Empty means fine."""
    text = deck.get("theme") or ""
    issues = context_issues(text, deck)

    claim = _CLAIM.search(text)
    bracket = stated_bracket(text)
    allowed = BRACKET_ALLOWANCE.get(bracket) if bracket else None
    if claim is None and allowed is None:
        return issues
    known = game_changers()
    if known is None:
        return issues

    found = sorted(c["name"] for c in deck.get("main") or [] if _primary_face(c["name"]).lower() in known)
    actual = f"{len(found)} ({', '.join(found)})" if found else "0"
    if claim:
        said = (claim[1] or claim[2]).lower()
        if NUMBERS.get(said, int(said) if said.isdigit() else None) != len(found):
            issues.append(f'It says "{claim[0]}", but the mainboard has {actual}.')
    if allowed is not None and bracket and len(found) > allowed:
        issues.append(f"Bracket {bracket} allows {allowed} Game Changers, but the mainboard has {actual}.")
    return issues

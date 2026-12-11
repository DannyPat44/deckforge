"""Deck context: the structured notes stored in a deck's "theme" field."""

import re

SUMMARY_MAX = 140
WORD_MAX = 300

# Section -> (item limit, what an item must match, how to describe that), in
# the order the sections must appear.
SECTIONS: dict[str, tuple[int, str, str]] = {
    "WINCONS": (6, r".+ \(.+\): .+", "Card (role): why it wins"),
    "COMBOS": (5, r".+ \+ .+: .+", "Card + Card: result. Needs: anything else required"),
    "RULES": (5, r"When .+, .+", "When adding, cutting or comparing, do X because Y"),
    "SYNERGIES": (4, r".+ \+ .+: .+", "Card + Card: what to do or avoid"),
    "CURVE": (3, r".+: .+", "Area: what the curve needs and why"),
    "IMPROVEMENTS": (4, r".+: .+", "Area: what is weak and how to fix it"),
    "LIMITS": (3, r".+", "Bracket, Game Changers or combo policy"),
}
_HEADING = re.compile(r"([A-Z][A-Z ]{2,})(?:\([^)]*\))?:(.*)")
_ITEM = re.compile(r"(?:\d+[.)]|[-*])\s+(.+)")


def summarize_context(text: str) -> str:
    """
    First sentence of the first non-empty line, clamped.

    Matches summarizeContext in the web frontend's lib/deckContext.ts.
    """
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    sentence = re.split(r"(?<=[.!?])\s", line, maxsplit=1)[0]
    if len(sentence) > SUMMARY_MAX:
        return sentence[: SUMMARY_MAX - 1].rstrip() + "…"
    return sentence


def _is_in_deck(name: str, deck: dict) -> bool:
    wanted = name.strip().casefold()
    for card in deck.get("main") or []:
        full = str(card.get("name") or "").casefold()
        for face in [full, *full.split(" // ")]:
            # "Sephiroth" is enough for "Sephiroth, Fabled SOLDIER".
            if face == wanted or face.startswith(f"{wanted},"):
                return True
    return False


def _item_issues(section: str, item: str, deck: dict) -> list[str]:
    _, pattern, shape = SECTIONS[section]
    if not re.fullmatch(pattern, item):
        return [f'{section} item "{item[:60]}" should look like "{shape}".']
    if section != "COMBOS":
        return []
    cards = item.split(":", 1)[0].split(" + ")
    return [
        f"COMBOS names {card.strip()}, which is not in the mainboard."
        for card in cards
        if not _is_in_deck(card, deck)
    ]


def context_issues(text: str, deck: dict) -> list[str]:
    """Ways `text` breaks the deck context format, in plain language. Empty means valid."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []

    issues = []
    start = 0
    if _HEADING.fullmatch(lines[0]) or _ITEM.fullmatch(lines[0]):
        issues.append("Start with a one-sentence summary.")
    else:
        start = 1
        if len(lines[0]) > SUMMARY_MAX:
            issues.append(f"The summary is {len(lines[0])} characters; the limit is {SUMMARY_MAX}.")
        elif summarize_context(lines[0]) != lines[0]:
            issues.append("The summary must be one sentence.")

    counts: dict[str, int] = {}
    section: str | None = None
    in_unknown_section = False
    for number, line in enumerate(lines[start:], start + 1):
        heading = _HEADING.fullmatch(line)
        if heading:
            name = heading[1].strip()
            in_unknown_section = name not in SECTIONS
            if in_unknown_section:
                section = None
                issues.append(f"{name} is not a section. Use {', '.join(SECTIONS)}.")
                continue
            section = name
            if name in counts:
                issues.append(f"{name} appears twice.")
            counts.setdefault(name, 0)
            if heading[2].strip():
                counts[name] += 1
                issues.append(f"Put {name}: on its own line, with its items below.")
        elif section:
            counts[section] += 1
            item = _ITEM.fullmatch(line)
            if item:
                issues.extend(_item_issues(section, item[1], deck))
            else:
                issues.append(f'{section} line "{line[:60]}" must be a list item starting with "- " or "1. ".')
        elif not in_unknown_section:
            issues.append(f"Line {number} belongs in a section; only the summary comes first.")

    if list(counts) != [name for name in SECTIONS if name in counts]:
        issues.append(f"Put the sections in this order: {', '.join(SECTIONS)}.")
    for name, count in counts.items():
        limit = SECTIONS[name][0]
        if count == 0:
            issues.append(f"{name} is empty.")
        elif count > limit:
            issues.append(f"{name} has {count} items; the limit is {limit}.")

    words = len(text.split())
    if words > WORD_MAX:
        issues.append(f"The context is {words} words; the limit is {WORD_MAX}.")
    if re.search(r"\$\d", text):
        issues.append("Leave out prices, because they go out of date.")
    return issues

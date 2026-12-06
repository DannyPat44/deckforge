"""
Shared decklist text parsing/formatting, used by the MCP server's
import_decklist/deck_export_arena tools and the web backend's
paste-to-import / export-as-text endpoints, so both always agree on
what a decklist paste or export looks like.
"""

import re

# Matches lines like:
#   e.g. "1 Nelly Borca, Impulsive Accuser (MKC) 4 *F*"
#   or   "4 Lightning Bolt (M11) 146"
#   "1 Sol Ring"
LINE_RE = re.compile(
    r"^\s*(\d+)x?\s+(.+?)"
    r"(?:\s+\(([A-Za-z0-9]{2,6})\)\s+(\S+))?"
    r"(\s+\*F\*)?\s*$"
)


def parse_decklist_text(text: str) -> dict:
    """
    Parses Arena export, Moxfield text/MTGO export, or a plain
    'qty name' list into {"main": [...], "side": [...]}.
    Recognizes 'Deck' / 'Sideboard' / 'Commander' section headers if present;
    otherwise everything goes into the mainboard.
    """
    main, side = [], []
    target = main
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        if low in ("deck", "deck (100 cards)") or low.startswith("deck "):
            target = main
            continue
        if low == "sideboard" or low.startswith("sideboard "):
            target = side
            continue
        if low == "commander":
            target = main
            continue
        m = LINE_RE.match(line)
        if not m:
            continue
        qty = int(m.group(1))
        name = m.group(2).strip()
        set_code = m.group(3)
        collector_number = m.group(4)
        foil = bool(m.group(5))
        entry = {"name": name, "qty": qty}
        if set_code:
            entry["set"] = set_code.lower()
        if collector_number:
            entry["collector_number"] = collector_number
        if foil:
            entry["foil"] = True
        target.append(entry)
    return {"main": main, "side": side}


EXPORT_FORMATS = ("moxfield", "arena")


def _normalize_commander(commander: str | list[str] | None) -> str | list[str] | None:
    """
    Normalizes a commander argument into the value stored on the deck.

    Accepts the same shapes _commander_names() reads back: a single card
    name, or a list of names for partner commanders. Returns None when the
    argument names no commander at all (an empty string or empty list),
    which deck_save treats as "clear this deck's commander".
    """
    if isinstance(commander, str):
        return commander.strip() or None
    if isinstance(commander, (list, tuple)):
        names = [n.strip() for n in commander if isinstance(n, str) and n.strip()]
        if not names:
            return None
        # A one-name list is stored as a plain string, which is the shape the
        # web backend's schema (DeckOut.commander: Optional[str]) reads back.
        return names[0] if len(names) == 1 else names
    raise ValueError(
        "commander must be a card name, or a list of names for partner commanders."
    )


def _commander_names(deck: dict) -> list:
    """
    Names of the deck's commander(s), in order, de-duplicated case-insensitively.

    Prefers the explicit "commander" field (a name, or a list of names for
    partners). Decks saved through the MCP deck_save tool don't carry that
    field, so as a fallback we read the mainboard entries tagged "commander".
    Returns [] when the deck has no commander.
    """
    raw = deck.get("commander")
    names = []
    if isinstance(raw, str):
        if raw.strip():
            names.append(raw.strip())
    elif isinstance(raw, (list, tuple)):
        names.extend(n.strip() for n in raw if isinstance(n, str) and n.strip())

    if not names:
        for c in deck.get("main", []):
            tags = c.get("tags") or []
            if any(str(t).strip().lower() == "commander" for t in tags):
                name = str(c.get("name", "")).strip()
                if name:
                    names.append(name)

    seen, unique = set(), []
    for name in names:
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            unique.append(name)
    return unique


def deck_to_arena_text(deck: dict, fmt: str = "moxfield") -> str:
    """
    Formats a deck as pasteable decklist text.

    fmt="moxfield" (the default) emits a separate "Commander" section and
    leaves the commander out of the "Deck" block, which is what Moxfield's
    importer needs to assign a commander instead of importing 100 maindeck
    cards. Arena accepts this text too. fmt="arena" emits the bare
    "Deck"/"Sideboard" blocks with no Commander section.
    """
    key = str(fmt).strip().lower()
    if key not in EXPORT_FORMATS:
        raise ValueError(
            f"Unknown decklist format {fmt!r}. "
            f"Valid formats: {', '.join(EXPORT_FORMATS)}."
        )

    main = list(deck.get("main", []))
    lines = []

    if key == "moxfield":
        commanders = _commander_names(deck)
        if commanders:
            lines.append("Commander")
            for name in commanders:
                lines.append(f"1 {name}")
            lines.append("")
            # Drop the commander from the mainboard so it isn't listed twice
            # (Moxfield rejects a 101-card list with a duplicated commander).
            # A commander that isn't in "main" at all just leaves main alone.
            pending = {name.casefold() for name in commanders}
            kept = []
            for c in main:
                card_key = str(c.get("name", "")).strip().casefold()
                if card_key in pending:
                    pending.discard(card_key)
                    continue
                kept.append(c)
            main = kept

    lines.append("Deck")
    for c in main:
        lines.append(f"{c['qty']} {c['name']}")
    side = deck.get("side", [])
    if side:
        lines.append("")
        lines.append("Sideboard")
        for c in side:
            lines.append(f"{c['qty']} {c['name']}")
    return "\n".join(lines)


def _primary_face(name: str) -> str:
    """For split/MDFC cards ('Front // Back'), returns just the front face."""
    return name.split("//")[0].strip()

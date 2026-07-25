"""
Shared decklist text parsing/formatting, used by the MCP server's
import_decklist/deck_export_arena tools and the web backend's
paste-to-import / export-as-text endpoints, so both always agree on
what a decklist paste or export looks like.
"""

import re

# Matches lines like:
#   "1 Nelly Borca, Impulsive Accuser (MKC) 4 *F*"
#   "4 Lightning Bolt (M11) 146"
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


def deck_to_arena_text(deck: dict) -> str:
    lines = ["Deck"]
    for c in deck.get("main", []):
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

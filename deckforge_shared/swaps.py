"""
Proposed card swaps for a deck, saved in its "swaps" list as
{"out", "in", "reason", "status"}.

The swap-out (mainboard) and swap-in (sideboard) tags say which cards are in
play; this list says which replaces which, and why. "in" is None on a rejected
cut, meaning "don't suggest cutting this card again".
"""

from deckforge_shared.availability import BASIC_LAND_NAMES
from deckforge_shared.storage import _card_key

SWAP_OUT, SWAP_IN = "swap-out", "swap-in"
PROPOSED, KEPT, REJECTED = "proposed", "kept", "rejected"


class SwapError(ValueError):
    """The swap can't be done; the message says why, for the person to read."""


def _find(lines: list, name: str | None) -> dict | None:
    return next((c for c in lines if _card_key(c["name"]) == _card_key(name)), None) if name else None


def _tag(line: dict, tag: str) -> None:
    line["tags"] = [*[t for t in line.get("tags") or [] if t != tag], tag]


def _untag(line: dict | None, tag: str) -> None:
    if line and tag in (line.get("tags") or []):
        line["tags"] = [t for t in line["tags"] if t != tag]


def _same(swap: dict, out: str, in_card: str | None) -> bool:
    return _card_key(swap["out"]) == _card_key(out) and _card_key(swap.get("in")) == _card_key(in_card)


def _is_basic(name: str) -> bool:
    return _card_key(name) in BASIC_LAND_NAMES


def _is_current(deck: dict, swap: dict) -> bool:
    """False once someone has moved or untagged a card the swap depends on."""
    if swap["status"] == REJECTED:
        return True
    out = _find(deck["main"], swap["out"])
    new = _find(deck["side"], swap["in"])
    out_ready = out is not None and SWAP_OUT in (out.get("tags") or [])
    in_ready = _is_basic(swap["in"]) or (new is not None and SWAP_IN in (new.get("tags") or []))
    return out_ready and in_ready


def current_swaps(deck: dict) -> list[dict]:
    return [s for s in deck.get("swaps") or [] if _is_current(deck, s)]


def _live(deck: dict, out: str, in_card: str | None) -> dict:
    swap = next((s for s in current_swaps(deck) if s["status"] != REJECTED and _same(s, out, in_card)), None)
    if swap is None:
        raise SwapError(f"There's no swap of {out} for {in_card} in this deck.")
    return swap


def propose(deck: dict, out: str, in_card: str, reason: str = "", reconsider: bool = False) -> None:
    """
    Suggests replacing a mainboard card, tagging both cards and putting the new
    one on the sideboard. Takes the place of any other suggestion for that card.
    """
    old_line = _find(deck["main"], out)
    if old_line is None:
        raise SwapError(f"{out} isn't in the mainboard.")
    commander = deck.get("commander") or []
    if _card_key(out) in [_card_key(c) for c in ([commander] if isinstance(commander, str) else commander)]:
        raise SwapError(f"{out} is the commander.")
    if not _is_basic(in_card) and _find(deck["main"], in_card):
        raise SwapError(f"{in_card} is already in the mainboard.")

    swaps = current_swaps(deck)
    rejected = next((s for s in swaps if s["status"] == REJECTED and _same(s, out, in_card)), None)
    uncut = next((s for s in swaps if s["status"] == REJECTED and _same(s, out, None)), None)
    if (rejected or uncut) and not reconsider:
        what = f"swapping {out} for {in_card}" if rejected else f"cutting {out}"
        why = (rejected or uncut or {})["reason"]
        raise SwapError(f"The person already rejected {what}" + (f": {why}" if why else "."))
    if not _is_basic(in_card):
        for s in swaps:
            taken = s["status"] != REJECTED and _card_key(s["in"]) == _card_key(in_card)
            if taken and _card_key(s["out"]) != _card_key(out):
                raise SwapError(f"{in_card} is already replacing {s['out']}.")

    _tag(old_line, SWAP_OUT)
    if not _is_basic(in_card):
        new_line = _find(deck["side"], in_card)
        if new_line is None:
            new_line = {"name": in_card, "qty": 1}
            deck["side"].append(new_line)
        _tag(new_line, SWAP_IN)
        in_card = new_line["name"]
    deck["swaps"] = [
        s
        for s in swaps
        if s not in (rejected, uncut) and (s["status"] == REJECTED or _card_key(s["out"]) != _card_key(out))
    ]
    deck["swaps"].append({"out": old_line["name"], "in": in_card, "reason": reason.strip(), "status": PROPOSED})


def keep(deck: dict, out: str, in_card: str) -> None:
    _live(deck, out, in_card)["status"] = KEPT


def reject(deck: dict, out: str, in_card: str | None, reason: str = "") -> None:
    """
    Turns a swap down and remembers it. With no in_card, the mainboard card is
    staying in the deck.
    """
    swaps = current_swaps(deck)
    note = {"out": out, "in": in_card, "reason": reason.strip(), "status": REJECTED}
    if in_card is None:
        line = _find(deck["main"], out)
        if line is None:
            raise SwapError(f"{out} isn't in the mainboard.")
        _untag(line, SWAP_OUT)
        dropped = [s for s in swaps if s["status"] != REJECTED and _card_key(s["out"]) == _card_key(out)]
    else:
        dropped = [_live(deck, out, in_card)]
        _untag(_find(deck["side"], in_card), SWAP_IN)
    deck["swaps"] = [s for s in swaps if s not in dropped and not _same(s, out, in_card)] + [note]


def forget(deck: dict, out: str, in_card: str | None) -> None:
    """Drops a rejection, so the swap can be suggested again."""
    deck["swaps"] = [
        s for s in current_swaps(deck) if not (s["status"] == REJECTED and _same(s, out, in_card))
    ]


def make(deck: dict, out: str, in_card: str) -> None:
    """Carries out a swap: one copy of each card trades places between the boards."""
    swap = _live(deck, out, in_card)
    swaps = [s for s in current_swaps(deck) if s is not swap]
    _move_one(deck["main"], deck["side"], swap["out"], SWAP_OUT)
    if _find(deck["side"], swap["in"]):
        _move_one(deck["side"], deck["main"], swap["in"], SWAP_IN)
    else:
        _add_one(deck["main"], {"name": swap["in"]})
    deck["swaps"] = swaps


def apply_action(
    deck: dict, action: str, out: str, in_card: str | None, reason: str = "", reconsider: bool = False
) -> None:
    """Runs "propose", "keep", "reject", "forget" or "make" on a deck, in place."""
    if action == "reject":
        reject(deck, out, in_card, reason)
    elif action == "forget":
        forget(deck, out, in_card)
    elif not in_card:
        raise SwapError("Say which card would replace it.")
    elif action == "propose":
        propose(deck, out, in_card, reason, reconsider)
    elif action == "keep":
        keep(deck, out, in_card)
    elif action == "make":
        make(deck, out, in_card)
    else:
        raise SwapError(f"Unknown swap action '{action}'.")


def _move_one(source: list, target: list, name: str, tag: str) -> None:
    line = _find(source, name)
    assert line is not None
    _untag(line, tag)
    line["qty"] -= 1
    if line["qty"] <= 0:
        source.remove(line)
    _add_one(target, line)


def _add_one(lines: list, card: dict) -> None:
    existing = _find(lines, card["name"])
    if existing:
        existing["qty"] += 1
    else:
        lines.append({**card, "qty": 1})

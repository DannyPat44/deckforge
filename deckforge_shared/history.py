"""
Deck version history: listing versions, comparing two of them, and putting
an old one back. The files themselves are written by storage._save_deck_raw
(every deck write records a version), so the MCP server and the web backend
share one history and either can undo what the other did.
"""

from pathlib import Path

from deckforge_shared import storage
from deckforge_shared.storage import _card_key, _deck_path, _load_deck_raw, _save_deck_raw


class HistoryError(LookupError):
    """No such deck or version; the message says what exists instead."""


def _summary(entry: dict) -> dict:
    deck = entry["deck"]
    return {
        "version": entry["version"],
        "saved_at": entry.get("saved_at"),
        "source": entry.get("source"),
        "label": entry.get("label"),
        "edits": entry.get("edits", 1),
        "restored_from": entry.get("restored_from"),
        "main_count": sum(int(c.get("qty") or 0) for c in deck.get("main") or []),
        "side_count": sum(int(c.get("qty") or 0) for c in deck.get("side") or []),
        "commander": deck.get("commander"),
    }


def _history_source(name: str) -> tuple[list[dict], Path | None]:
    """
    (versions, archived dir) for a deck: its live history when the deck
    exists, else the newest history set aside when a deck of that name was
    deleted (archived dir is then that directory, for restore to revive).
    """
    if _deck_path(name).exists():
        return storage.deck_versions(name), None
    for archived in storage.deleted_history_dirs(name):
        versions = storage.deck_versions(name, archived)
        if versions:
            return versions, archived
    raise HistoryError(f"No deck named '{name}', and no history of a deleted one.")


def list_versions(name: str) -> dict:
    """
    A deck's versions, NEWEST first, without their card lists. For a deck
    that was deleted, the history it had when it was deleted, with
    deleted=True.
    """
    versions, archived = _history_source(name)
    if not versions and _deck_path(name).exists():
        # A deck untouched since before history existed has no versions yet;
        # its current state is the only one there is.
        storage._record_version(name, _load_deck_raw(name), "before-history")
        versions = storage.deck_versions(name)
    out = [_summary(v) for v in reversed(versions)]
    return {
        "deck": name,
        "deleted": archived is not None,
        "current_version": None if archived else (out[0]["version"] if out else None),
        "versions": out,
    }


def _find(versions: list[dict], number: int) -> dict:
    for v in versions:
        if v["version"] == number:
            return v
    have = ", ".join(str(v["version"]) for v in versions) or "none"
    raise HistoryError(f"No version {number}. Versions on record: {have}.")


def get_version(name: str, number: int) -> dict:
    versions, _ = _history_source(name)
    return _find(versions, number)


# ---------------------------------------------------------------------
# Comparing
# ---------------------------------------------------------------------
def _board(deck: dict, board: str) -> dict[str, dict]:
    """{card key: {"name", "qty"}} for one board, duplicate lines summed."""
    out: dict[str, dict] = {}
    for c in deck.get(board) or []:
        key = _card_key(c.get("name"))
        if not key:
            continue
        line = out.setdefault(key, {"name": str(c.get("name")), "qty": 0})
        line["qty"] += int(c.get("qty") or 0)
    return out


def _tags(deck: dict) -> dict[str, dict]:
    return storage._tagged_cards(deck)


def _commander(deck: dict) -> list[str]:
    value = deck.get("commander")
    if not value:
        return []
    return [value] if isinstance(value, str) else [str(v) for v in value]


def diff_decks(old: dict, new: dict) -> dict:
    """
    What changed going from `old` to `new`, by card name (front face, any
    case), the way every other part of DeckForge matches cards. Only fields
    that changed are present apart from the two boards and "summary".
    """
    out: dict = {}
    parts = []
    for board, label in (("main", "mainboard"), ("side", "sideboard")):
        a, b = _board(old, board), _board(new, board)
        added = [{"name": b[k]["name"], "qty": b[k]["qty"]} for k in b if k not in a]
        removed = [{"name": a[k]["name"], "qty": a[k]["qty"]} for k in a if k not in b]
        changed = [
            {"name": b[k]["name"], "from": a[k]["qty"], "to": b[k]["qty"]}
            for k in b
            if k in a and a[k]["qty"] != b[k]["qty"]
        ]
        out[board] = {
            "added": sorted(added, key=lambda c: c["name"]),
            "removed": sorted(removed, key=lambda c: c["name"]),
            "qty_changed": sorted(changed, key=lambda c: c["name"]),
        }
        if added or removed or changed:
            bits = []
            if added:
                bits.append(f"+{sum(c['qty'] for c in added)} new")
            if removed:
                bits.append(f"-{sum(c['qty'] for c in removed)} cut")
            if changed:
                bits.append(f"{len(changed)} count change{'s' if len(changed) != 1 else ''}")
            parts.append(f"{label}: " + ", ".join(bits))

    ta, tb = _tags(old), _tags(new)
    tag_changes = []
    for key in sorted(set(ta) | set(tb)):
        before = ta.get(key, {}).get("tags", [])
        after = tb.get(key, {}).get("tags", [])
        gained = [t for t in after if t not in before]
        lost = [t for t in before if t not in after]
        if gained or lost:
            name = (tb.get(key) or ta.get(key) or {}).get("name", key)
            tag_changes.append({"name": name, "added": gained, "removed": lost})
    if tag_changes:
        out["tags_changed"] = tag_changes
        parts.append(f"tags changed on {len(tag_changes)} card{'s' if len(tag_changes) != 1 else ''}")

    if (old.get("theme") or "") != (new.get("theme") or ""):
        out["theme_changed"] = True
        parts.append("deck context edited")
    if _commander(old) != _commander(new):
        out["commander"] = {"from": old.get("commander"), "to": new.get("commander")}
        parts.append("commander changed")
    if bool(old.get("assembled")) != bool(new.get("assembled")):
        out["assembled"] = {"from": bool(old.get("assembled")), "to": bool(new.get("assembled"))}
        parts.append("marked built" if new.get("assembled") else "marked not built")

    out["summary"] = "; ".join(parts) if parts else "no changes"
    return out


def diff_versions(name: str, from_version: int, to_version: int | None = None) -> dict:
    """
    Compares two versions of a deck. to_version None means the deck as it
    is now (or, for a deleted deck, as it was when deleted).
    """
    versions, _ = _history_source(name)
    old = _find(versions, from_version)
    if to_version is None:
        if not versions:
            raise HistoryError(f"'{name}' has no versions on record.")
        new = versions[-1]
    else:
        new = _find(versions, to_version)
    return {
        "deck": name,
        "from": _summary(old),
        "to": _summary(new),
        **diff_decks(old["deck"], new["deck"]),
    }


# ---------------------------------------------------------------------
# Restoring
# ---------------------------------------------------------------------
def restore_version(name: str, number: int) -> dict:
    """
    Makes version `number` the deck's current contents, as a NEW version on
    top of the history, so the restore itself can be undone. Works for a
    deleted deck too: its history is moved back and the deck recreated.

    Kept as they are now, not rolled back: the deck's suggested swaps
    (including rejections, which are a record of what the person said, not
    part of the deck) and its Moxfield link.
    """
    versions, archived = _history_source(name)
    target = _find(versions, number)
    before = None if archived else _load_deck_raw(name)
    if archived is not None:
        storage.revive_history(name, archived)

    deck = {k: v for k, v in target["deck"].items() if k != "swaps"}
    deck["name"] = name
    _save_deck_raw(name, deck, source="restore", restored_from=number)
    restored = _load_deck_raw(name)
    return {
        "deck": name,
        "restored_version": number,
        "recreated_deleted_deck": archived is not None,
        "changes": diff_decks(before, restored) if before is not None else None,
        "current_version": list_versions(name)["current_version"],
    }


def checkpoint(name: str, label: str) -> dict:
    """Labels the deck's current state so it is kept no matter how much changes after."""
    return _summary(storage.label_current_version(name, label))

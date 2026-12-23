import sys
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from deckforge_shared import history, storage, swaps
from deckforge_shared.availability import BASIC_LAND_NAMES, STATUSES, card_sources, deck_availability
from deckforge_shared.decklist_text import _primary_face, deck_to_arena_text, parse_decklist_text
from deckforge_shared.game_changers import check_deck, stated_bracket
from deckforge_shared.mana_curve import curve_stats
from deckforge_shared.moxfield import (
    _deck_from_moxfield_result,
    _fetch_moxfield_deck,
    _moxfield_deck_result,
    _moxfield_id_from,
)
from deckforge_shared.storage import (
    DECKS_DIR,
    _card_key,
    _deck_path,
    _load_deck_raw,
    _save_deck_raw,
    carry_forward_on_import,
    deck_revision,
    set_deck_moxfield_id,
)
from deckforge_shared.tokens import COLOR_ORDER

from .. import cache
from ..schemas import (
    CheckpointIn,
    DeckCreateIn,
    DeckHistoryOut,
    DeckImportCreateIn,
    DeckImportReplaceIn,
    DeckLineOut,
    DeckMoxfieldImportCreateIn,
    DeckMoxfieldImportReplaceIn,
    DeckOut,
    DeckSaveIn,
    DeckSummary,
    DeckVersionOut,
    ReplacementOut,
    Swap,
    SwapActionIn,
)

router = APIRouter()


def _card_names(deck: dict) -> list[str]:
    return [c["name"] for c in deck.get("main", []) + deck.get("side", [])]


def _apply_assembled(deck: dict, requested: bool | None, existing: dict) -> None:
    """
    Writes the "assembled" flag onto a deck being saved, with the same rules
    the MCP deck_save tool uses: True stores the flag, False stores nothing
    (absence is how "not assembled" is spelled), and None -- which is what a
    client that doesn't send the field at all means -- carries the saved
    value over. Without that last case, every autosave from the deck editor
    would silently unbuild a deck marked assembled through MCP, which is the
    commander-wiping bug of 6855e52 all over again.
    """
    if requested is None:
        if existing.get("assembled"):
            deck["assembled"] = existing["assembled"]
    elif requested:
        deck["assembled"] = True


def _to_lines(entries: list, cards_by_key: dict) -> list[DeckLineOut]:
    lines = []
    for c in entries:
        card = cards_by_key.get(c["name"].strip().lower())
        lines.append(DeckLineOut(name=c["name"], qty=c["qty"], tags=c.get("tags"), card=card))
    return lines


def _deck_out(name: str, deck: dict) -> DeckOut:
    cards_by_key = cache.get_cards_bulk(_card_names(deck))
    return DeckOut(
        name=deck.get("name", name),
        theme=deck.get("theme", ""),
        commander=deck.get("commander"),
        assembled=bool(deck.get("assembled")),
        main=_to_lines(deck.get("main", []), cards_by_key),
        side=_to_lines(deck.get("side", []), cards_by_key),
        context_issues=check_deck(deck),
        swaps=[Swap.model_validate(s) for s in swaps.current_swaps(deck)],
        revision=deck_revision(name),
    )


@router.get("/decks", response_model=list[DeckSummary])
def list_decks() -> list[DeckSummary]:
    paths = sorted(DECKS_DIR.glob("*.json"))
    decks = [(path, _load_deck_raw(path.stem)) for path in paths]
    commanders = {path: _commanders(d) for path, d in decks}
    every_commander = list(dict.fromkeys(name for names in commanders.values() for name in names))
    cards = cache.get_cards_bulk(every_commander) if every_commander else {}

    out = []
    for path, d in decks:
        leaders = [card for name in commanders[path] if (card := cards.get(cache._name_key(name)))]
        identity = {color for card in leaders for color in card.get("color_identity") or []}
        out.append(
            DeckSummary(
                name=d.get("name", path.stem),
                theme=d.get("theme", ""),
                main_count=sum(c["qty"] for c in d.get("main", [])),
                side_count=sum(c["qty"] for c in d.get("side", [])),
                assembled=bool(d.get("assembled")),
                context_issues=check_deck(d),
                bracket=stated_bracket(d.get("theme") or ""),
                commanders=commanders[path],
                commander_scryfall_id=leaders[0].get("scryfall_id") if leaders else None,
                color_identity=[c for c in COLOR_ORDER if c in identity],
                open_swaps=sum(1 for s in d.get("swaps") or [] if s.get("status") == swaps.PROPOSED),
                updated_at=datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="milliseconds"),
            )
        )
    return out


def _commanders(deck: dict) -> list[str]:
    commander = deck.get("commander") or []
    return [commander] if isinstance(commander, str) else list(commander)


@router.post("/decks", response_model=DeckOut, status_code=201)
def create_deck(payload: DeckCreateIn) -> DeckOut:
    if _deck_path(payload.name).exists():
        raise HTTPException(status_code=409, detail=f"Deck '{payload.name}' already exists.")
    deck = {"name": payload.name, "main": [], "side": [], "theme": payload.theme or ""}
    if payload.commander:
        deck["commander"] = payload.commander
        deck["main"] = [{"name": payload.commander, "qty": 1, "tags": []}]
    _save_deck_raw(payload.name, deck, source="web")
    return _deck_out(payload.name, deck)


@router.get("/decks/{name}", response_model=DeckOut)
def get_deck(name: str) -> DeckOut:
    try:
        deck = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    return _deck_out(name, deck)


@router.get("/decks/{name}/availability")
def get_availability(name: str) -> dict[str, dict[str, dict[str, str]]]:
    """Where each card would come from, apart from the deck so it can refresh after a save."""
    try:
        return deck_availability(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None


@router.get("/decks/{name}/curve")
def get_curve(name: str) -> dict | None:
    try:
        deck = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    cards = cache.get_cards_bulk([c["name"] for c in deck.get("main", [])])
    return curve_stats(deck, {_primary_face(key): card for key, card in cards.items()})


@router.put("/decks/{name}", response_model=DeckSummary)
def save_deck(name: str, payload: DeckSaveIn) -> DeckSummary:
    try:
        existing = _load_deck_raw(name)
    except FileNotFoundError:
        existing = {}
    if existing and payload.revision != deck_revision(name):
        raise HTTPException(
            status_code=409,
            detail="This deck changed somewhere else, so your edit wasn't saved. Refresh the page.",
        )
    deck = {
        "name": name,
        "main": [c.model_dump(exclude_none=True) for c in payload.main],
        "side": [c.model_dump(exclude_none=True) for c in payload.side],
        "theme": payload.theme,
        "commander": payload.commander,
    }
    if payload.theme != existing.get("theme", "") and not payload.allow_invalid_context:
        issues = check_deck(deck)
        if issues:
            raise HTTPException(status_code=422, detail="\n".join(issues))
    _apply_assembled(deck, payload.assembled, existing)
    _save_deck_raw(name, deck, source="web")
    return DeckSummary(
        name=name,
        theme=deck["theme"],
        main_count=sum(c["qty"] for c in deck["main"]),
        side_count=sum(c["qty"] for c in deck["side"]),
        assembled=bool(deck.get("assembled")),
        context_issues=check_deck(deck),
        revision=deck_revision(name),
    )


@router.post("/decks/{name}/swaps", response_model=DeckOut)
def change_swap(name: str, payload: SwapActionIn) -> DeckOut:
    try:
        deck = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    try:
        swaps.apply_action(
            deck, payload.action, payload.out, payload.in_card, payload.reason, reconsider=True
        )
    except swaps.SwapError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    _save_deck_raw(name, deck, source="web")
    return _deck_out(name, deck)


@router.get("/decks/{name}/replacements", response_model=list[ReplacementOut])
def find_replacements(name: str, q: str, limit: int = 20) -> list[ReplacementOut]:
    """Cards that could go in this deck, the ones easiest to get first."""
    try:
        deck = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    leaders = cache.get_cards_bulk(_commanders(deck)).values()
    identity = {color for card in leaders for color in card.get("color_identity") or []}
    in_main = {_card_key(c["name"]) for c in deck.get("main", [])} - BASIC_LAND_NAMES

    scryfall_filter = f"id<={''.join(sorted(identity)) or 'c'} f:commander" if leaders else ""
    source = card_sources(name)
    found = [
        ReplacementOut.model_validate({"card": card, **source(card["name"], 1, False)})
        for card in cache.search_cards(q, limit, scryfall_filter)
        if _card_key(card["name"]) not in in_main
        and (not leaders or identity.issuperset(card.get("color_identity") or []))
    ]
    return sorted(found, key=lambda r: STATUSES.index(r.status))


@router.delete("/decks/{name}")
def delete_deck(name: str) -> dict:
    # The same delete the MCP deck_delete uses: drops the Moxfield link (a
    # stale one would hand this deck's id to the next deck reusing the name)
    # and keeps the version history so the deck can be restored.
    if not storage.delete_deck(name):
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.")
    return {"deleted": name}


# ---------------------------------------------------------------------
# Version history -- the same history the MCP deck_history tools read
# ---------------------------------------------------------------------
@router.get("/decks/{name}/history", response_model=DeckHistoryOut)
def get_history(name: str) -> DeckHistoryOut:
    try:
        return DeckHistoryOut.model_validate(history.list_versions(name))
    except history.HistoryError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


@router.get("/decks/{name}/history/diff")
def get_history_diff(name: str, from_version: int, to_version: int | None = None) -> dict:
    try:
        return history.diff_versions(name, from_version, to_version)
    except history.HistoryError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


@router.post("/decks/{name}/history/{version}/restore", response_model=DeckOut)
def restore_history_version(name: str, version: int) -> DeckOut:
    try:
        history.restore_version(name, version)
    except history.HistoryError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    return _deck_out(name, _load_deck_raw(name))


@router.post("/decks/{name}/history/checkpoint", response_model=DeckVersionOut)
def create_checkpoint(name: str, payload: CheckpointIn) -> DeckVersionOut:
    try:
        return DeckVersionOut.model_validate(history.checkpoint(name, payload.label))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@router.post("/decks/{name}/refresh", response_model=DeckOut)
def refresh_deck(name: str) -> DeckOut:
    try:
        deck = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    cache.refresh_cards(_card_names(deck))
    return _deck_out(name, deck)


@router.post("/decks/import", response_model=DeckOut, status_code=201)
def import_new_deck(payload: DeckImportCreateIn) -> DeckOut:
    """Creates a new deck from a pasted Arena/Moxfield/MTGO decklist export."""
    if _deck_path(payload.name).exists():
        raise HTTPException(status_code=409, detail=f"Deck '{payload.name}' already exists.")
    parsed = parse_decklist_text(payload.text)
    deck = {"name": payload.name, "main": parsed["main"], "side": parsed["side"], "theme": ""}
    _save_deck_raw(payload.name, deck, source="import")
    return _deck_out(payload.name, deck)


def _moxfield_or_http_error(url: str) -> dict:
    """
    Fetches a Moxfield deck for a route, turning the ways it can fail into
    the HTTP answers a browser can act on. A private or deleted deck is a
    404 with the reason spelled out, not a 500 with a traceback -- from the
    GUI there is no console to read it in.
    """
    deck_id = _moxfield_id_from(url)
    if not deck_id:
        raise HTTPException(status_code=400, detail="That doesn't look like a Moxfield deck URL or id.")
    if "/collection" in (url or ""):
        raise HTTPException(
            status_code=400,
            detail="That's a collection link, not a deck. "
                   "Collections are imported through Claude, not the deck editor.",
        )
    try:
        data = _fetch_moxfield_deck(deck_id)
    except Exception as exc:  # network error, 404, 403 on a private deck
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (401, 403, 404):
            raise HTTPException(
                status_code=404,
                detail=f"Moxfield returned {status} for '{deck_id}'. "
                       "Public and unlisted decks work; private ones don't.",
            ) from exc
        raise HTTPException(status_code=502, detail=f"Couldn't reach Moxfield: {exc}") from exc
    return _moxfield_deck_result(data, deck_id)


@router.post("/decks/import-moxfield", response_model=DeckOut, status_code=201)
def import_new_deck_from_moxfield(payload: DeckMoxfieldImportCreateIn) -> DeckOut:
    """Creates a new deck straight from a Moxfield deck URL or id."""
    if _deck_path(payload.name).exists():
        raise HTTPException(status_code=409, detail=f"Deck '{payload.name}' already exists.")
    result = _moxfield_or_http_error(payload.url)
    deck = _deck_from_moxfield_result(result, payload.name)
    _save_deck_raw(payload.name, deck, source="import")
    set_deck_moxfield_id(payload.name, result.get("moxfield_id") or _moxfield_id_from(payload.url))
    return _deck_out(payload.name, deck)


@router.put("/decks/{name}/import-moxfield", response_model=DeckOut)
def import_replace_deck_from_moxfield(name: str, payload: DeckMoxfieldImportReplaceIn) -> DeckOut:
    """Refreshes an existing deck from Moxfield, keeping its theme, tags and assembled flag."""
    try:
        existing = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    result = _moxfield_or_http_error(payload.url)
    deck = _deck_from_moxfield_result(result, name)
    # The same carry-forward every other import path uses: a refresh must not
    # cost the deck its theme, its assembled flag, or its per-card tags.
    carry_forward_on_import(existing, deck)
    _save_deck_raw(name, deck, source="import")
    set_deck_moxfield_id(name, result.get("moxfield_id") or _moxfield_id_from(payload.url))
    return _deck_out(name, deck)


@router.put("/decks/{name}/import", response_model=DeckOut)
def import_replace_deck(name: str, payload: DeckImportReplaceIn) -> DeckOut:
    """Replaces an existing deck's main/side from a pasted decklist export, keeping its theme."""
    try:
        existing = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    parsed = parse_decklist_text(payload.text)
    deck = {
        "name": name,
        "main": parsed["main"],
        "side": parsed["side"],
        "theme": existing.get("theme", ""),
        "commander": existing.get("commander"),
    }
    # Same carry-forward the MCP import paths use. This one already kept the
    # theme, commander and assembled flag, but a pasted list carries no tags,
    # so replacing a deck's contents here quietly threw away every per-card
    # tag on it -- matched back by card name, not by list position.
    carry_forward_on_import(existing, deck)
    _save_deck_raw(name, deck, source="import")
    return _deck_out(name, deck)


@router.get("/decks/{name}/export")
def export_deck(name: str) -> PlainTextResponse:
    try:
        deck = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    text = deck_to_arena_text(deck)
    safe_filename = "".join(c if c.isalnum() or c in "_-" else "_" for c in name)
    return PlainTextResponse(
        text,
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}.txt"'},
    )

import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from deckforge_shared.availability import deck_availability
from deckforge_shared.deck_context import context_issues
from deckforge_shared.decklist_text import deck_to_arena_text, parse_decklist_text
from deckforge_shared.moxfield import (
    _deck_from_moxfield_result,
    _fetch_moxfield_deck,
    _moxfield_deck_result,
    _moxfield_id_from,
)
from deckforge_shared.storage import (
    DECKS_DIR,
    _deck_path,
    _load_deck_raw,
    _save_deck_raw,
    carry_forward_on_import,
    forget_deck_link,
    set_deck_moxfield_id,
)

from .. import cache
from ..schemas import (
    DeckCreateIn,
    DeckImportCreateIn,
    DeckImportReplaceIn,
    DeckLineOut,
    DeckMoxfieldImportCreateIn,
    DeckMoxfieldImportReplaceIn,
    DeckOut,
    DeckSaveIn,
    DeckSummary,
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


@router.get("/decks", response_model=list[DeckSummary])
def list_decks() -> list[DeckSummary]:
    out = []
    for path in sorted(DECKS_DIR.glob("*.json")):
        d = _load_deck_raw(path.stem)
        out.append(
            DeckSummary(
                name=d.get("name", path.stem),
                theme=d.get("theme", ""),
                main_count=sum(c["qty"] for c in d.get("main", [])),
                side_count=sum(c["qty"] for c in d.get("side", [])),
                assembled=bool(d.get("assembled")),
            )
        )
    return out


@router.post("/decks", response_model=DeckOut, status_code=201)
def create_deck(payload: DeckCreateIn) -> DeckOut:
    if _deck_path(payload.name).exists():
        raise HTTPException(status_code=409, detail=f"Deck '{payload.name}' already exists.")
    deck = {"name": payload.name, "main": [], "side": [], "theme": payload.theme or ""}
    _save_deck_raw(payload.name, deck)
    return DeckOut(name=payload.name, theme=deck["theme"], main=[], side=[])


@router.get("/decks/{name}", response_model=DeckOut)
def get_deck(name: str) -> DeckOut:
    try:
        deck = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    cards_by_key = cache.get_cards_bulk(_card_names(deck))
    return DeckOut(
        name=deck.get("name", name),
        theme=deck.get("theme", ""),
        commander=deck.get("commander"),
        assembled=bool(deck.get("assembled")),
        main=_to_lines(deck.get("main", []), cards_by_key),
        side=_to_lines(deck.get("side", []), cards_by_key),
    )


@router.get("/decks/{name}/availability")
def get_availability(name: str) -> dict[str, dict[str, dict[str, str]]]:
    """Where each card would come from, apart from the deck so it can refresh after a save."""
    try:
        return deck_availability(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None


@router.put("/decks/{name}", response_model=DeckSummary)
def save_deck(name: str, payload: DeckSaveIn) -> DeckSummary:
    try:
        existing = _load_deck_raw(name)
    except FileNotFoundError:
        existing = {}
    deck = {
        "name": name,
        "main": [c.model_dump(exclude_none=True) for c in payload.main],
        "side": [c.model_dump(exclude_none=True) for c in payload.side],
        "theme": payload.theme,
        "commander": payload.commander,
    }
    if payload.theme != existing.get("theme", "") and not payload.allow_invalid_context:
        issues = context_issues(payload.theme, deck)
        if issues:
            raise HTTPException(status_code=422, detail="\n".join(issues))
    _apply_assembled(deck, payload.assembled, existing)
    _save_deck_raw(name, deck)
    return DeckSummary(
        name=name,
        theme=deck["theme"],
        main_count=sum(c["qty"] for c in deck["main"]),
        side_count=sum(c["qty"] for c in deck["side"]),
        assembled=bool(deck.get("assembled")),
    )


@router.delete("/decks/{name}")
def delete_deck(name: str) -> dict:
    path = _deck_path(name)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.")
    path.unlink()
    # Drop its Moxfield link too, exactly as the MCP deck_delete does. The
    # link index is keyed by filename, so leaving a stale entry behind would
    # hand this deck's Moxfield id to the next deck that reuses the name --
    # and a sync would then overwrite the new deck with the old one's cards.
    forget_deck_link(name)
    return {"deleted": name}


@router.post("/decks/{name}/refresh", response_model=DeckOut)
def refresh_deck(name: str) -> DeckOut:
    try:
        deck = _load_deck_raw(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"No deck named '{name}'.") from None
    cache.refresh_cards(_card_names(deck))
    cards_by_key = cache.get_cards_bulk(_card_names(deck))
    return DeckOut(
        name=deck.get("name", name),
        theme=deck.get("theme", ""),
        commander=deck.get("commander"),
        assembled=bool(deck.get("assembled")),
        main=_to_lines(deck.get("main", []), cards_by_key),
        side=_to_lines(deck.get("side", []), cards_by_key),
    )


@router.post("/decks/import", response_model=DeckOut, status_code=201)
def import_new_deck(payload: DeckImportCreateIn) -> DeckOut:
    """Creates a new deck from a pasted Arena/Moxfield/MTGO decklist export."""
    if _deck_path(payload.name).exists():
        raise HTTPException(status_code=409, detail=f"Deck '{payload.name}' already exists.")
    parsed = parse_decklist_text(payload.text)
    deck = {"name": payload.name, "main": parsed["main"], "side": parsed["side"], "theme": ""}
    _save_deck_raw(payload.name, deck)
    cards_by_key = cache.get_cards_bulk(_card_names(deck))
    return DeckOut(
        name=payload.name,
        theme="",
        main=_to_lines(deck["main"], cards_by_key),
        side=_to_lines(deck["side"], cards_by_key),
    )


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
    _save_deck_raw(payload.name, deck)
    set_deck_moxfield_id(payload.name, result.get("moxfield_id") or _moxfield_id_from(payload.url))
    cards_by_key = cache.get_cards_bulk(_card_names(deck))
    return DeckOut(
        name=payload.name,
        theme=deck.get("theme", ""),
        commander=deck.get("commander"),
        assembled=bool(deck.get("assembled")),
        main=_to_lines(deck["main"], cards_by_key),
        side=_to_lines(deck["side"], cards_by_key),
    )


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
    _save_deck_raw(name, deck)
    set_deck_moxfield_id(name, result.get("moxfield_id") or _moxfield_id_from(payload.url))
    cards_by_key = cache.get_cards_bulk(_card_names(deck))
    return DeckOut(
        name=name,
        theme=deck.get("theme", ""),
        commander=deck.get("commander"),
        assembled=bool(deck.get("assembled")),
        main=_to_lines(deck["main"], cards_by_key),
        side=_to_lines(deck["side"], cards_by_key),
    )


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
    _save_deck_raw(name, deck)
    cards_by_key = cache.get_cards_bulk(_card_names(deck))
    return DeckOut(
        name=name,
        theme=deck["theme"],
        commander=deck.get("commander"),
        assembled=bool(deck.get("assembled")),
        main=_to_lines(deck["main"], cards_by_key),
        side=_to_lines(deck["side"], cards_by_key),
    )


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

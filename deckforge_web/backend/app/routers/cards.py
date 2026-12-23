from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .. import cache
from ..db import IMAGES_DIR
from ..schemas import CardOut, RefreshCardsIn

router = APIRouter()


@router.get("/cards/search")
def search_cards(q: str, limit: int = 20, commanders: bool = False) -> dict:
    cards = cache.search_cards(q, limit=limit, scryfall_filter="is:commander" if commanders else "")
    return {"query": q, "count": len(cards), "cards": cards}


# :path, because double-faced names contain " // "; the image route goes first
# or the bare one would swallow it.
@router.get("/cards/{name:path}/image")
def get_card_image(name: str, face: Literal["front", "back"] = "front") -> FileResponse:
    card = cache.get_card_cached(name)
    filename = None
    if card is not None:
        filename = cache.back_image(card) if face == "back" else card.get("local_image_path")
    if not filename:
        raise HTTPException(status_code=404, detail=f"No image available for '{name}'.")
    path = IMAGES_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"No image available for '{name}'.")
    return FileResponse(path, media_type="image/jpeg")


@router.get("/cards/{name:path}", response_model=CardOut)
def get_card(name: str) -> dict:
    card = cache.get_card_cached(name)
    if card is None:
        raise HTTPException(status_code=404, detail=f"No card found matching '{name}'.")
    return card


@router.post("/cards/refresh")
def refresh_cards(payload: RefreshCardsIn) -> dict:
    cards = cache.refresh_cards(payload.names)
    return {"cards": cards}

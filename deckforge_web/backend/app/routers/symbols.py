from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .. import cache
from ..db import SYMBOLS_DIR

router = APIRouter()


@router.get("/mana-symbols")
def list_mana_symbols() -> dict:
    mapping = cache.ensure_mana_symbols_cached()
    return {"symbols": {sym: f"/api/mana-symbols/{filename}" for sym, filename in mapping.items()}}


@router.get("/mana-symbols/{filename}")
def get_mana_symbol_file(filename: str) -> FileResponse:
    path = SYMBOLS_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"No symbol file '{filename}'.")
    return FileResponse(path, media_type="image/svg+xml")

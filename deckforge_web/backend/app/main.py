from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .db import init_db
from .routers import cards, command, decks, friends, symbols

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="DeckForge")


@app.on_event("startup")
def _startup() -> None:
    init_db()


app.include_router(decks.router, prefix="/api")
app.include_router(cards.router, prefix="/api")
app.include_router(command.router, prefix="/api")
app.include_router(symbols.router, prefix="/api")
app.include_router(friends.router, prefix="/api")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


if (STATIC_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")


@app.get("/{full_path:path}")
def spa_fallback(full_path: str) -> Response:
    index = STATIC_DIR / "index.html"
    if not index.exists():
        return JSONResponse(
            {"detail": "Frontend not built yet. Run `npm run build` in deckforge_web/frontend."},
            status_code=503,
        )
    return FileResponse(index)

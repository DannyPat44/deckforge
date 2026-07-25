"""
Shared deck/collection JSON storage, used by both the MCP server
(deckforge_mcp/server.py) and the web backend (deckforge_web/backend).
Keeping this in one place means both always agree on file locations
and filename sanitizing, so a deck saved from one is visible to the other.
"""

import json
import re
from pathlib import Path

DATA_DIR = Path.home() / ".deckforge"
DECKS_DIR = DATA_DIR / "decks"
COLLECTIONS_DIR = DATA_DIR / "collections"
DEFAULT_COLLECTION = "default"

DECKS_DIR.mkdir(parents=True, exist_ok=True)
COLLECTIONS_DIR.mkdir(parents=True, exist_ok=True)


def _deck_path(name: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_\-]+", "_", name.strip())
    return DECKS_DIR / f"{safe}.json"


def _load_deck_raw(name: str) -> dict:
    path = _deck_path(name)
    if not path.exists():
        raise FileNotFoundError(f"No deck named '{name}'. Use deck_list() to see saved decks.")
    return json.loads(path.read_text())


def _save_deck_raw(name: str, deck: dict) -> None:
    deck.setdefault("name", name)
    _deck_path(name).write_text(json.dumps(deck, indent=2))


def _collection_path(collection_name: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_\-]+", "_", collection_name.strip()) or DEFAULT_COLLECTION
    return COLLECTIONS_DIR / f"{safe}.json"


def _load_collection(collection_name: str = DEFAULT_COLLECTION) -> list:
    path = _collection_path(collection_name)
    if not path.exists():
        return []
    return json.loads(path.read_text())


def _save_collection(entries: list, collection_name: str = DEFAULT_COLLECTION) -> None:
    _collection_path(collection_name).write_text(json.dumps(entries, indent=2))

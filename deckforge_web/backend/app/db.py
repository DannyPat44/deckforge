"""
SQLite cache for Scryfall card metadata + local image paths.
Kept in ~/.deckforge on this machine even when DECKFORGE_HOME moves the deck
data elsewhere: see storage.CACHE_DIR.
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from deckforge_shared.storage import CACHE_DIR

CACHE_DB_PATH = CACHE_DIR / "cache.db"
IMAGES_DIR = CACHE_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)
SYMBOLS_DIR = IMAGES_DIR / "symbols"
SYMBOLS_DIR.mkdir(parents=True, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS mana_symbols (
  symbol         TEXT PRIMARY KEY,
  local_filename TEXT NOT NULL,
  fetched_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cards (
  name_key            TEXT PRIMARY KEY,
  scryfall_id         TEXT,
  name                TEXT NOT NULL,
  mana_cost           TEXT,
  cmc                 REAL,
  type_line           TEXT,
  oracle_text         TEXT,
  colors_json         TEXT,
  color_identity_json TEXT,
  power               TEXT,
  toughness           TEXT,
  rarity              TEXT,
  set_code            TEXT,
  set_name            TEXT,
  collector_number    TEXT,
  price_usd           TEXT,
  price_usd_foil      TEXT,
  scryfall_image_url  TEXT,
  local_image_path    TEXT,
  scryfall_uri        TEXT,
  fetched_at          TEXT NOT NULL,
  price_updated_at    TEXT NOT NULL,
  layout              TEXT
);

CREATE INDEX IF NOT EXISTS idx_cards_name ON cards(name);
"""


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(CACHE_DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        if "layout" not in {row["name"] for row in conn.execute("PRAGMA table_info(cards)")}:
            conn.execute("ALTER TABLE cards ADD COLUMN layout TEXT")

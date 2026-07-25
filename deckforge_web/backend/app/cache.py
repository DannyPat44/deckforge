"""
Cache-through layer between the web app and Scryfall: metadata + images are
fetched once, stored in SQLite + a local image directory, and served from
there on every subsequent request. Oracle text/images never change once
cached; prices only update via an explicit refresh (see refresh_cards).
"""

import re
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from deckforge_shared.scryfall_common import SCRYFALL_BASE, REQUEST_HEADERS, _simplify_card

from .db import get_conn, IMAGES_DIR

SAFE_RE = re.compile(r"[^a-zA-Z0-9_\-]+")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _name_key(name: str) -> str:
    return name.strip().lower()


def _image_filename(name_key: str) -> str:
    return SAFE_RE.sub("_", name_key) + ".jpg"


def _row_to_card_out(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["colors"] = json.loads(d.pop("colors_json") or "null")
    d["color_identity"] = json.loads(d.pop("color_identity_json") or "null")
    d["set"] = d.pop("set_code")
    name_key = d["name_key"]
    d["image_url"] = f"/api/cards/{name_key}/image" if d.get("local_image_path") else None
    return d


def _download_image(name_key: str, url: str) -> str | None:
    if not url:
        return None
    filename = _image_filename(name_key)
    dest = IMAGES_DIR / filename
    if dest.exists():
        return filename
    try:
        res = requests.get(url, headers=REQUEST_HEADERS, timeout=15)
        res.raise_for_status()
        dest.write_bytes(res.content)
        return filename
    except requests.RequestException:
        return None


def _upsert_card(simplified: dict, *, refresh_price_only: bool = False) -> dict:
    name_key = _name_key(simplified["name"])
    now = _now()
    local_image_path = _download_image(name_key, simplified.get("image_url"))

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO cards (
                name_key, scryfall_id, name, mana_cost, cmc, type_line, oracle_text,
                colors_json, color_identity_json, power, toughness, rarity,
                set_code, set_name, collector_number, price_usd, price_usd_foil,
                scryfall_image_url, local_image_path, scryfall_uri,
                fetched_at, price_updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(name_key) DO UPDATE SET
                scryfall_id=excluded.scryfall_id, name=excluded.name,
                mana_cost=excluded.mana_cost, cmc=excluded.cmc, type_line=excluded.type_line,
                oracle_text=excluded.oracle_text, colors_json=excluded.colors_json,
                color_identity_json=excluded.color_identity_json, power=excluded.power,
                toughness=excluded.toughness, rarity=excluded.rarity, set_code=excluded.set_code,
                set_name=excluded.set_name, collector_number=excluded.collector_number,
                price_usd=excluded.price_usd, price_usd_foil=excluded.price_usd_foil,
                scryfall_image_url=excluded.scryfall_image_url,
                local_image_path=excluded.local_image_path, scryfall_uri=excluded.scryfall_uri,
                fetched_at=excluded.fetched_at, price_updated_at=excluded.price_updated_at
            """,
            (
                name_key,
                simplified.get("scryfall_id"),
                simplified.get("name"),
                simplified.get("mana_cost"),
                simplified.get("cmc"),
                simplified.get("type_line"),
                simplified.get("oracle_text"),
                json.dumps(simplified.get("colors")),
                json.dumps(simplified.get("color_identity")),
                simplified.get("power"),
                simplified.get("toughness"),
                simplified.get("rarity"),
                simplified.get("set"),
                simplified.get("set_name"),
                simplified.get("collector_number"),
                simplified.get("price_usd"),
                simplified.get("price_usd_foil"),
                simplified.get("image_url"),
                local_image_path,
                simplified.get("scryfall_uri"),
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM cards WHERE name_key = ?", (name_key,)).fetchone()
    return _row_to_card_out(row)


def _fetch_row(name_key: str) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM cards WHERE name_key = ?", (name_key,)).fetchone()


def get_card_cached(name: str) -> dict | None:
    name_key = _name_key(name)
    row = _fetch_row(name_key)
    if row is not None:
        return _row_to_card_out(row)

    res = requests.get(
        f"{SCRYFALL_BASE}/cards/named", params={"fuzzy": name}, headers=REQUEST_HEADERS
    )
    if res.status_code == 404:
        return None
    res.raise_for_status()
    simplified = _simplify_card(res.json())
    simplified["scryfall_id"] = res.json().get("id")
    return _upsert_card(simplified)


def get_cards_bulk(names: list[str]) -> dict:
    """Returns {name_key: card} for every resolvable name, cache-first + batched Scryfall fallback."""
    unique = list({_name_key(n) for n in names if n})
    if not unique:
        return {}

    out = {}
    missing = []
    for name_key in unique:
        row = _fetch_row(name_key)
        if row is not None:
            out[name_key] = _row_to_card_out(row)
        else:
            missing.append(name_key)

    for i in range(0, len(missing), 75):
        batch = missing[i : i + 75]
        res = requests.post(
            f"{SCRYFALL_BASE}/cards/collection",
            json={"identifiers": [{"name": n} for n in batch]},
            headers=REQUEST_HEADERS,
        )
        if res.ok:
            for c in res.json().get("data", []):
                simplified = _simplify_card(c)
                simplified["scryfall_id"] = c.get("id")
                card = _upsert_card(simplified)
                out[card["name_key"]] = card

    return out


def refresh_cards(names: list[str]) -> list[dict]:
    """Force-refetches given cards from Scryfall (metadata + price), bypassing the cache."""
    unique = list({n for n in names if n})
    if not unique:
        return []
    out = []
    for i in range(0, len(unique), 75):
        batch = unique[i : i + 75]
        res = requests.post(
            f"{SCRYFALL_BASE}/cards/collection",
            json={"identifiers": [{"name": n} for n in batch]},
            headers=REQUEST_HEADERS,
        )
        if res.ok:
            for c in res.json().get("data", []):
                simplified = _simplify_card(c)
                simplified["scryfall_id"] = c.get("id")
                out.append(_upsert_card(simplified))
    return out


def search_cards(query: str, limit: int = 20) -> list[dict]:
    """Cache-first prefix match, then live Scryfall search to fill remaining slots."""
    q = query.strip()
    if not q:
        return []

    results = {}
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM cards WHERE name LIKE ? ORDER BY name LIMIT ?",
            (f"%{q}%", limit),
        ).fetchall()
    for row in rows:
        card = _row_to_card_out(row)
        results[card["name_key"]] = card

    if len(results) < limit:
        res = requests.get(
            f"{SCRYFALL_BASE}/cards/search",
            params={"q": q},
            headers=REQUEST_HEADERS,
        )
        if res.status_code != 404:
            res.raise_for_status()
            data = res.json()
            for c in data.get("data", [])[: limit - len(results)]:
                simplified = _simplify_card(c)
                simplified["scryfall_id"] = c.get("id")
                name_key = _name_key(simplified["name"])
                if name_key not in results:
                    results[name_key] = _upsert_card(simplified)

    return list(results.values())[:limit]

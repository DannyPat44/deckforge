"""
Cache-through layer between the web app and Scryfall: metadata + images are
fetched once, stored in SQLite + a local image directory, and served from
there on every subsequent request. A card in the default collection uses the
printing owned there; any other uses Scryfall's default. Oracle text/images never change once
cached; prices only update via an explicit refresh (see refresh_cards).
"""

import json
import re
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from deckforge_shared.scryfall_common import REQUEST_HEADERS, SCRYFALL_BASE, _simplify_card
from deckforge_shared.storage import (
    OwnedPrinting,
    _card_key,
    _collection_path,
    _load_collection,
    owned_printings,
)

from .db import IMAGES_DIR, SYMBOLS_DIR, get_conn

SAFE_RE = re.compile(r"[^a-zA-Z0-9_\-]+")
HTTP_TIMEOUT = 15
TWO_SIDED_LAYOUTS = {"modal_dfc", "transform"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _name_key(name: str) -> str:
    return name.strip().lower()


_owned_cache: tuple[int, dict[str, OwnedPrinting]] = (-1, {})


def _owned() -> dict[str, OwnedPrinting]:
    """The default collection's printings, re-read only when its file changes."""
    global _owned_cache
    try:
        mtime = _collection_path("default").stat().st_mtime_ns
    except FileNotFoundError:
        return {}
    if _owned_cache[0] != mtime:
        _owned_cache = (mtime, owned_printings(_load_collection()))
    return _owned_cache[1]


def _identifier(name: str) -> dict:
    owned = _owned().get(_card_key(name))
    return {"id": owned.scryfall_id} if owned else {"name": name}


def _image_filename(name_key: str, scryfall_id: str | None) -> str:
    return SAFE_RE.sub("_", f"{name_key}_{scryfall_id}" if scryfall_id else name_key) + ".jpg"


def _row_to_card_out(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["colors"] = json.loads(d.pop("colors_json") or "null")
    d["color_identity"] = json.loads(d.pop("color_identity_json") or "null")
    d["set"] = d.pop("set_code")
    name_key = d["name_key"]
    d["image_url"] = (
        f"/api/cards/{quote(name_key, safe='')}/image?v={d['scryfall_id']}"
        if d.get("local_image_path")
        else None
    )
    d["back_image_url"] = f"{d['image_url']}&face=back" if d["image_url"] and _back_url(d) else None
    owned = _owned().get(_card_key(d["name"]))
    if owned and owned.foil and owned.scryfall_id == d["scryfall_id"] and d["price_usd_foil"]:
        d["price_usd"] = d["price_usd_foil"]
    return d


def _download_image(name_key: str, scryfall_id: str | None, url: str | None) -> str | None:
    if not url:
        return None
    filename = _image_filename(name_key, scryfall_id)
    dest = IMAGES_DIR / filename
    if dest.exists():
        return filename
    try:
        res = requests.get(url, headers=REQUEST_HEADERS, timeout=HTTP_TIMEOUT)
        res.raise_for_status()
        dest.write_bytes(res.content)
        return filename
    except requests.RequestException:
        return None


def _back_url(card: dict) -> str | None:
    """Scryfall keeps a card's two sides at the same path, apart from the side's name."""
    front = card["scryfall_image_url"] or ""
    if card["layout"] not in TWO_SIDED_LAYOUTS or "/front/" not in front:
        return None
    return front.replace("/front/", "/back/")


def back_image(card: dict) -> str | None:
    """The filename of a two-sided card's back, downloaded the first time it's asked for."""
    return _download_image(f"{card['name_key']}_back", card["scryfall_id"], _back_url(card))


def _upsert_card(simplified: dict, *, refresh_price_only: bool = False) -> dict:
    name_key = _name_key(simplified["name"])
    now = _now()
    local_image_path = _download_image(
        name_key, simplified.get("scryfall_id"), simplified.get("image_url")
    )

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO cards (
                name_key, scryfall_id, name, mana_cost, cmc, type_line, oracle_text,
                colors_json, color_identity_json, power, toughness, rarity,
                set_code, set_name, collector_number, price_usd, price_usd_foil,
                scryfall_image_url, local_image_path, scryfall_uri,
                fetched_at, price_updated_at, layout
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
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
                fetched_at=excluded.fetched_at, price_updated_at=excluded.price_updated_at,
                layout=excluded.layout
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
                simplified.get("layout"),
            ),
        )
        row = conn.execute("SELECT * FROM cards WHERE name_key = ?", (name_key,)).fetchone()
    return _row_to_card_out(row)


def _fetch_row(name_key: str) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM cards WHERE name_key = ?", (name_key,)).fetchone()


def get_card_cached(name: str) -> dict | None:
    return get_cards_bulk([name]).get(_name_key(name))


def get_cards_bulk(names: list[str]) -> dict:
    """Returns {name_key: card} for every resolvable name, cache-first + batched Scryfall fallback."""
    name_by_key: dict[str, str] = {}
    for n in names:
        if n:
            name_by_key.setdefault(_name_key(n), n)
    unique = list(name_by_key.keys())
    if not unique:
        return {}

    out = {}
    missing = []
    for name_key in unique:
        row = _fetch_row(name_key)
        if row is not None:
            # Kept even when stale, as the fallback if the owned printing can't be fetched.
            out[name_key] = _row_to_card_out(row)
        wanted = _identifier(name_by_key[name_key]).get("id")
        # Rows cached before the layout was stored can't tell what their back side is.
        unknown_back = row is not None and row["layout"] is None and " // " in row["name"]
        if row is None or unknown_back or (wanted and row["scryfall_id"] != wanted):
            missing.append(name_key)

    for i in range(0, len(missing), 75):
        batch = missing[i : i + 75]
        try:
            res = requests.post(
                f"{SCRYFALL_BASE}/cards/collection",
                json={"identifiers": [_identifier(name_by_key[n]) for n in batch]},
                headers=REQUEST_HEADERS,
                timeout=HTTP_TIMEOUT,
            )
            if res.ok:
                for c in res.json().get("data", []):
                    simplified = _simplify_card(c)
                    simplified["scryfall_id"] = c.get("id")
                    card = _upsert_card(simplified)
                    out[card["name_key"]] = card
        except requests.RequestException:
            # Batch endpoint down/slow/rate-limited -- fall through to the
            # per-card fuzzy retry below rather than failing the whole page.
            pass

    # Exact-name batch lookup silently drops any name that doesn't match
    # Scryfall's canonical name character-for-character (e.g. a stored deck
    # entry with a single "/" instead of "//" on a split/transform card).
    # Retry those individually via fuzzy lookup rather than leaving them
    # resolved to nothing (which would show no image/type and get grouped
    # under "Other").
    for name_key in missing:
        if name_key in out:
            continue
        try:
            owned_id = _identifier(name_by_key[name_key]).get("id")
            res = requests.get(
                f"{SCRYFALL_BASE}/cards/{owned_id or 'named'}",
                params=None if owned_id else {"fuzzy": name_by_key[name_key]},
                headers=REQUEST_HEADERS,
                timeout=HTTP_TIMEOUT,
            )
            if res.status_code == 404:
                continue
            res.raise_for_status()
            data = res.json()
            simplified = _simplify_card(data)
            simplified["scryfall_id"] = data.get("id")
            out[name_key] = _upsert_card(simplified)
        except requests.RequestException:
            continue

    return out


def refresh_cards(names: list[str]) -> list[dict]:
    """Force-refetches given cards from Scryfall (metadata + price), bypassing the cache."""
    unique = list({n for n in names if n})
    if not unique:
        return []
    out = []
    for i in range(0, len(unique), 75):
        batch = unique[i : i + 75]
        try:
            res = requests.post(
                f"{SCRYFALL_BASE}/cards/collection",
                json={"identifiers": [_identifier(n) for n in batch]},
                headers=REQUEST_HEADERS,
                timeout=HTTP_TIMEOUT,
            )
            if res.ok:
                for c in res.json().get("data", []):
                    simplified = _simplify_card(c)
                    simplified["scryfall_id"] = c.get("id")
                    out.append(_upsert_card(simplified))
        except requests.RequestException:
            continue
    return out


def search_cards(query: str, limit: int = 20, scryfall_filter: str = "") -> list[dict]:
    """
    Cache-first prefix match, then live Scryfall search to fill remaining slots.
    scryfall_filter narrows only the live search.
    """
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
        try:
            res = requests.get(
                f"{SCRYFALL_BASE}/cards/search",
                params={"q": f"({q}) {scryfall_filter}" if scryfall_filter else q},
                headers=REQUEST_HEADERS,
                timeout=HTTP_TIMEOUT,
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
        except requests.RequestException:
            pass

    return list(results.values())[:limit]


def _symbol_filename(symbol: str) -> str:
    inner = symbol.strip("{}")
    return SAFE_RE.sub("_", inner) + ".svg"


def ensure_mana_symbols_cached() -> dict:
    """
    Returns {symbol: local_filename} for every Scryfall mana/card symbol
    (e.g. "{U}", "{4}", "{W/U}"), fetching + caching the full set from
    Scryfall's /symbology endpoint once, on first use.
    """
    with get_conn() as conn:
        rows = conn.execute("SELECT symbol, local_filename FROM mana_symbols").fetchall()
    if rows:
        return {r["symbol"]: r["local_filename"] for r in rows}

    res = requests.get(f"{SCRYFALL_BASE}/symbology", headers=REQUEST_HEADERS, timeout=HTTP_TIMEOUT)
    res.raise_for_status()
    now = _now()
    mapping = {}
    with get_conn() as conn:
        for s in res.json().get("data", []):
            symbol = s["symbol"]
            filename = _symbol_filename(symbol)
            dest = SYMBOLS_DIR / filename
            if not dest.exists():
                try:
                    img = requests.get(s["svg_uri"], headers=REQUEST_HEADERS, timeout=HTTP_TIMEOUT)
                    img.raise_for_status()
                    dest.write_bytes(img.content)
                except requests.RequestException:
                    continue
            conn.execute(
                """
                INSERT INTO mana_symbols (symbol, local_filename, fetched_at) VALUES (?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    local_filename=excluded.local_filename, fetched_at=excluded.fetched_at
                """,
                (symbol, filename, now),
            )
            mapping[symbol] = filename
    return mapping

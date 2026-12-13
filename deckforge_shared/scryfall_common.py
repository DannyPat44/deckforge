"""
Shared Scryfall response simplification, used by both the MCP server
and the web backend's cache layer, so a cached card and a live MCP
lookup always have the same shape.
"""

SCRYFALL_BASE = "https://api.scryfall.com"

# Scryfall rejects requests carrying a default HTTP-library User-Agent
# (400 generic_user_agent) -- it requires a custom one identifying the app.
REQUEST_HEADERS = {
    "User-Agent": "DeckForge/1.0 (personal MTG deck-management tool)",
    "Accept": "application/json;q=0.9,*/*;q=0.8",
}


def _simplify_card(c: dict) -> dict:
    if c.get("layout") == "reversible_card":
        c = {**c, **c["card_faces"][0]}
    faces = c.get("card_faces")
    image = None
    if c.get("image_uris"):
        image = c["image_uris"].get("normal")
    elif faces and faces[0].get("image_uris"):
        image = faces[0]["image_uris"].get("normal")
    return {
        "name": c.get("name"),
        "layout": c.get("layout"),
        "mana_cost": c.get("mana_cost") or (faces[0].get("mana_cost") if faces else None),
        "cmc": c.get("cmc"),
        "type_line": c.get("type_line"),
        "oracle_text": c.get("oracle_text")
        or (" // ".join(f.get("oracle_text") or "" for f in faces) if faces else None),
        "colors": c.get("colors"),
        "color_identity": c.get("color_identity"),
        "power": c.get("power"),
        "toughness": c.get("toughness"),
        "rarity": c.get("rarity"),
        "set": c.get("set"),
        "set_name": c.get("set_name"),
        "collector_number": c.get("collector_number"),
        "tcgplayer_id": c.get("tcgplayer_id"),
        "price_usd": (c.get("prices") or {}).get("usd"),
        "price_usd_foil": (c.get("prices") or {}).get("usd_foil"),
        "image_url": image,
        "scryfall_uri": c.get("scryfall_uri"),
    }

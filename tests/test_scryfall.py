"""
Scryfall lookup and response simplification.

No regression from the nine commits lives here; these cover the shared
_simplify_card shape both the MCP server and the web cache depend on, and the
request headers Scryfall requires. They exist because a change to the
simplified shape silently breaks the web GUI's card panel and the purchase
list's pricing at the same time.
"""

import pytest

from deckforge_shared.scryfall_common import REQUEST_HEADERS, SCRYFALL_BASE, _simplify_card

CARD = {
    "name": "Sol Ring",
    "mana_cost": "{1}",
    "cmc": 1.0,
    "type_line": "Artifact",
    "oracle_text": "{T}: Add {C}{C}.",
    "colors": [],
    "color_identity": [],
    "rarity": "uncommon",
    "set": "cmr",
    "set_name": "Commander Legends",
    "collector_number": "472",
    "tcgplayer_id": 1234,
    "prices": {"usd": "1.50", "usd_foil": "6.00"},
    "image_uris": {"normal": "https://cards.example/sol.jpg"},
    "scryfall_uri": "https://scryfall.com/card/cmr/472",
}


@pytest.fixture
def scryfall(http):
    from conftest import FakeResponse

    def named(method, url, kwargs):
        if (kwargs.get("params") or {}).get("fuzzy") == "nope":
            return FakeResponse({"object": "error"}, status_code=404)
        return FakeResponse(CARD)

    def search(method, url, kwargs):
        return FakeResponse({"total_cards": 2, "data": [CARD, dict(CARD, name="Mana Crypt")]})

    http.add("/cards/named", named)
    http.add("/cards/search", search)
    return http


# ==========================================================================
# _simplify_card
# ==========================================================================
def test_simplify_pulls_out_the_fields_the_app_uses():
    simplified = _simplify_card(CARD)
    assert simplified["name"] == "Sol Ring"
    assert simplified["price_usd"] == "1.50"
    assert simplified["price_usd_foil"] == "6.00"
    assert simplified["tcgplayer_id"] == 1234
    assert simplified["image_url"] == "https://cards.example/sol.jpg"


def test_simplify_falls_back_to_the_front_face_for_double_faced_cards():
    card = {
        "name": "Treasure Map // Treasure Cove",
        "card_faces": [
            {
                "mana_cost": "{2}",
                "oracle_text": "front text",
                "image_uris": {"normal": "https://cards.example/front.jpg"},
            },
            {"mana_cost": "", "oracle_text": "back text"},
        ],
    }
    simplified = _simplify_card(card)
    assert simplified["mana_cost"] == "{2}"
    assert simplified["oracle_text"] == "front text // back text"
    assert simplified["image_url"] == "https://cards.example/front.jpg"


def test_simplify_treats_a_reversible_printing_as_the_single_card_it_is():
    """Scryfall names these "X // X" and leaves the card's details on the faces."""
    face = {
        "name": "Blood Crypt", "cmc": 0.0, "mana_cost": "", "type_line": "Land",
        "oracle_text": "text", "image_uris": {"normal": "https://cards.example/front.jpg"},
    }
    simplified = _simplify_card({
        "name": "Blood Crypt // Blood Crypt", "layout": "reversible_card", "id": "x",
        "color_identity": ["B", "R"], "prices": {"usd": "12.87"}, "card_faces": [face, face],
    })
    assert simplified["name"] == "Blood Crypt"
    assert simplified["cmc"] == 0.0
    assert simplified["type_line"] == "Land"
    assert simplified["oracle_text"] == "text"
    assert simplified["price_usd"] == "12.87"
    assert simplified["image_url"] == "https://cards.example/front.jpg"


def test_simplify_of_a_card_with_no_prices_gives_none():
    simplified = _simplify_card({"name": "X"})
    assert simplified["price_usd"] is None
    assert simplified["image_url"] is None


def test_every_expected_key_is_present():
    """The web backend's CardOut model reads these by name."""
    simplified = _simplify_card({"name": "X"})
    assert set(simplified) == {
        "layout", "name", "mana_cost", "cmc", "type_line", "oracle_text", "colors",
        "color_identity", "power", "toughness", "rarity", "set", "set_name",
        "collector_number", "tcgplayer_id", "price_usd", "price_usd_foil",
        "image_url", "scryfall_uri",
    }


# ==========================================================================
# The tools
# ==========================================================================
def test_scryfall_card_returns_a_simplified_card(scryfall, server):
    assert server.scryfall_card("Sol Ring")["name"] == "Sol Ring"


def test_scryfall_card_uses_a_fuzzy_name(scryfall, server):
    server.scryfall_card("sol rng")
    assert scryfall.attempts[0]["params"] == {"fuzzy": "sol rng"}


def test_scryfall_card_not_found_is_an_error_dict_not_an_exception(scryfall, server):
    assert "error" in server.scryfall_card("nope")


def test_scryfall_search_returns_the_total_and_the_cards(scryfall, server):
    result = server.scryfall_search("t:artifact")
    assert result["count"] == 2
    assert [c["name"] for c in result["cards"]] == ["Sol Ring", "Mana Crypt"]


def test_scryfall_search_respects_max_results(scryfall, server):
    assert len(server.scryfall_search("t:artifact", max_results=1)["cards"]) == 1


def test_scryfall_search_with_no_matches_is_empty_not_an_error(http, server):
    from conftest import FakeResponse

    http.add("/cards/search", lambda m, u, kw: FakeResponse({}, status_code=404))
    assert server.scryfall_search("t:nonsense") == {"count": 0, "cards": []}


def test_a_custom_user_agent_is_sent(scryfall, server):
    """Scryfall 400s a default HTTP-library User-Agent."""
    assert "DeckForge" in REQUEST_HEADERS["User-Agent"]
    assert SCRYFALL_BASE == "https://api.scryfall.com"


def test_batched_collection_lookup_pages_in_75s(http, server):
    from conftest import FakeResponse

    seen = []

    def collection(method, url, kwargs):
        identifiers = kwargs["json"]["identifiers"]
        seen.append(len(identifiers))
        return FakeResponse({"data": [{"name": i["name"], "prices": {}} for i in identifiers]})

    http.add("/cards/collection", collection)
    names = [f"Card {i}" for i in range(160)]
    result = server._scryfall_collection(names)

    assert sorted(seen, reverse=True) == [75, 75, 10]
    assert len(result) == 160


def test_batched_lookup_deduplicates_and_drops_blanks(http, server):
    from conftest import FakeResponse

    captured = []

    def collection(method, url, kwargs):
        captured.extend(i["name"] for i in kwargs["json"]["identifiers"])
        return FakeResponse({"data": []})

    http.add("/cards/collection", collection)
    server._scryfall_collection(["Sol Ring", "Sol Ring", "", None, "Ponder"])
    assert sorted(captured) == ["Ponder", "Sol Ring"]


def test_batched_lookup_of_nothing_makes_no_request(offline, server):
    assert server._scryfall_collection([]) == {}
    assert offline.attempts == []

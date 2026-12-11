"""The web card cache prefers the printings in the default collection."""

import pytest

pytest.importorskip("fastapi", reason="web backend tests need deckforge_web/backend/venv")

from app import cache, db  # noqa: E402

from deckforge_shared.storage import OwnedPrinting, owned_printings  # noqa: E402


def printing(scryfall_id, qty=1, foil=False, is_token=False):
    return {"scryfall_id": scryfall_id, "qty": qty, "foil": foil, "is_token": is_token}


def entry(name, *printings):
    return {"name": name, "qty": sum(p["qty"] for p in printings), "printings": list(printings)}


def test_most_copies_wins_and_ties_go_to_the_first_listed():
    owned = owned_printings([
        entry("Sol Ring", printing("a"), printing("b", qty=2)),
        entry("Opt", printing("c"), printing("d")),
    ])
    assert owned["sol ring"].scryfall_id == "b"
    assert owned["opt"].scryfall_id == "c"


def test_foil_and_nonfoil_rows_of_one_printing_are_counted_together():
    owned = owned_printings([
        entry("Sol Ring", printing("a", qty=2), printing("b"), printing("b", qty=2, foil=True)),
    ])
    assert owned["sol ring"] == OwnedPrinting("b", foil=False)


def test_foil_only_and_front_face_key():
    owned = owned_printings([entry("Front // Back", printing("a", foil=True))])
    assert owned == {"front": OwnedPrinting("a", foil=True)}


def test_tokens_and_rows_without_an_id_are_skipped():
    assert owned_printings([
        entry("Rat", printing("t", is_token=True)), {"name": "Opt", "qty": 1},
        entry("Opt", printing(None)),
    ]) == {}


class FakeResponse:
    status_code = 200
    ok = True
    content = b"img"

    def __init__(self, body=None):
        self.body = body

    def json(self):
        return self.body

    def raise_for_status(self):
        pass


@pytest.fixture
def scryfall(monkeypatch):
    """Serves Sol Ring: printing "a" by default, whichever id is asked for otherwise."""
    db.init_db()
    with db.get_conn() as conn:
        conn.execute("DELETE FROM cards")

    def card(scryfall_id):
        return {"id": scryfall_id, "name": "Sol Ring", "set": scryfall_id,
                "prices": {"usd": "1.00", "usd_foil": "9.00"},
                "image_uris": {"normal": f"https://img/{scryfall_id}"}}

    requested = []

    def post(url, json, **kwargs):
        requested.append(json["identifiers"])
        return FakeResponse({"data": [
            card(i.get("id", "a")) for i in json["identifiers"] if i.get("id") != "gone"
        ]})

    def get(url, **kwargs):
        return FakeResponse() if url.startswith("https://img/") else FakeResponse(card("a"))

    monkeypatch.setattr(cache.requests, "post", post)
    monkeypatch.setattr(cache.requests, "get", get)
    return requested


def own(store, *printings):
    store._save_collection([entry("Sol Ring", *printings)])


@pytest.fixture(autouse=True)
def _no_collection_left_behind(store):
    yield
    store._save_collection([])


def sol_ring():
    return cache.get_cards_bulk(["Sol Ring"])["sol ring"]


def test_unowned_card_uses_the_default_printing(scryfall, store):
    store._save_collection([])
    assert sol_ring()["scryfall_id"] == "a"


def test_cached_default_is_replaced_by_the_owned_printing_once(scryfall, store):
    store._save_collection([])
    default = sol_ring()
    own(store, printing("b"))
    owned = sol_ring()
    assert owned["scryfall_id"] == "b" and owned["set"] == "b"
    assert owned["local_image_path"] != default["local_image_path"]
    assert owned["image_url"] != default["image_url"], "the browser would show the old image"
    calls = len(scryfall)
    sol_ring()
    assert len(scryfall) == calls, "an owned printing must be served from the cache"


def test_foil_price_for_a_foil_only_card(scryfall, store):
    own(store, printing("b", foil=True))
    assert sol_ring()["price_usd"] == "9.00"


def test_price_refresh_keeps_the_owned_printing(scryfall, store):
    own(store, printing("b"))
    cache.refresh_cards(["Sol Ring"])
    assert sol_ring()["scryfall_id"] == "b"


def test_unknown_owned_printing_falls_back(scryfall, store):
    own(store, printing("gone"))
    assert sol_ring()["scryfall_id"] == "a"
    assert sol_ring()["scryfall_id"] == "a"


def test_single_card_lookup_uses_the_owned_printing(scryfall, store):
    own(store, printing("b"))
    card = cache.get_card_cached("Sol Ring")
    assert card is not None and card["scryfall_id"] == "b"

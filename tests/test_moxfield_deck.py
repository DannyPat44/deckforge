"""
moxfield_fetch_deck, driven by a real cached API response.

REGRESSION f1b0850: Moxfield keeps a Commander deck's commander in its own
"commanders" board, separate from the mainboard. The importer read only
"mainboard", so every Commander import produced 99 cards and no commander --
and reported success, because 99 cards is a perfectly plausible deck.

The fixture is the genuine api2.moxfield.com response for deck
CqATqMS440GHm68mz0pGqw ("Greed"), captured once and slimmed to the fields the
importer reads. It is what makes these tests worth anything: 1 commander,
79 mainboard entries totalling 99 copies, 22 sideboard, and a 70-card
maybeboard sitting right there to be wrongly imported.
"""

import copy

import pytest

DECK_ID = "CqATqMS440GHm68mz0pGqw"
MOXFIELD_DECK_API = "api2.moxfield.com/v2/decks/all/"


@pytest.fixture
def moxfield(http, moxfield_deck_raw):
    """Serves the cached deck response, and lets a test mutate it first."""

    class Moxfield:
        payload = copy.deepcopy(moxfield_deck_raw)

        def serve(self, payload=None):
            if payload is not None:
                self.payload = payload
            http.add(MOXFIELD_DECK_API, lambda m, u, kw: _response(self.payload))
            return self

    def _response(payload):
        from conftest import FakeResponse

        return FakeResponse(payload)

    return Moxfield().serve()


# ==========================================================================
# The fixture itself -- if these drift, every test below is meaningless
# ==========================================================================
def test_fixture_is_the_real_commander_deck(moxfield_deck_raw):
    assert moxfield_deck_raw["publicId"] == DECK_ID
    assert moxfield_deck_raw["name"] == "Greed"
    assert len(moxfield_deck_raw["commanders"]) == 1
    assert len(moxfield_deck_raw["mainboard"]) == 79
    assert sum(e["quantity"] for e in moxfield_deck_raw["mainboard"].values()) == 99
    assert len(moxfield_deck_raw["maybeboard"]) == 70, "maybeboard must be non-empty to matter"


# ==========================================================================
# The regression
# ==========================================================================
def test_commander_is_imported_not_dropped(moxfield, server):
    """REGRESSION f1b0850: pre-fix this returned 99 cards and commander None."""
    result = server.moxfield_fetch_deck(DECK_ID)
    assert result["commander"] == "Smaug the Magnificent"
    assert result["commander_count"] == 1
    assert result["main_count"] == 100, "a Commander deck is 100 cards, not 99"


def test_commander_is_a_plain_string_not_a_one_element_list(moxfield, server):
    result = server.moxfield_fetch_deck(DECK_ID)
    assert isinstance(result["commander"], str)


def test_commander_appears_once_in_main_first_and_tagged(moxfield, server):
    result = server.moxfield_fetch_deck(DECK_ID)
    matches = [c for c in result["main"] if c["name"] == "Smaug the Magnificent"]
    assert len(matches) == 1
    assert result["main"][0]["name"] == "Smaug the Magnificent"
    assert matches[0]["tags"] == ["commander"]


def test_ordinary_cards_keep_the_bare_name_qty_shape(moxfield, server):
    """Only the commander carries a tags key, so `.get("tags") or []` holds."""
    result = server.moxfield_fetch_deck(DECK_ID)
    assert set(result["main"][1].keys()) == {"name", "qty"}
    assert all("tags" not in c for c in result["main"][1:])


def test_maybeboard_is_not_imported(moxfield, server, moxfield_deck_raw):
    result = server.moxfield_fetch_deck(DECK_ID)
    assert len(result["main"]) + len(result["side"]) == 102  # 1 + 79 + 22
    maybe_only = {
        e["card"]["name"] for e in moxfield_deck_raw["maybeboard"].values()
    } - {
        e["card"]["name"] for e in moxfield_deck_raw["mainboard"].values()
    } - {
        e["card"]["name"] for e in moxfield_deck_raw["sideboard"].values()
    }
    assert maybe_only, "fixture's maybeboard must hold cards found nowhere else"
    imported = {c["name"] for c in result["main"] + result["side"]}
    assert not (imported & maybe_only)


def test_sideboard_count(moxfield, server):
    result = server.moxfield_fetch_deck(DECK_ID)
    assert result["side_count"] == 22


def test_no_network_call_beyond_the_deck_endpoint(moxfield, server, http):
    server.moxfield_fetch_deck(DECK_ID)
    assert len(http.attempts) == 1
    assert MOXFIELD_DECK_API in http.urls()[0]


@pytest.mark.parametrize(
    "url",
    [
        DECK_ID,
        f"https://moxfield.com/decks/{DECK_ID}",
        f"https://www.moxfield.com/decks/{DECK_ID}/",
    ],
)
def test_deck_id_is_read_out_of_a_url_or_taken_bare(moxfield, server, http, url):
    server.moxfield_fetch_deck(url)
    assert http.urls()[0].endswith(DECK_ID)


# ==========================================================================
# Saving
# ==========================================================================
def test_save_as_writes_the_commander_onto_the_deck(moxfield, server, helpers):
    server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    saved = helpers.read_deck("Greed")
    assert saved["commander"] == "Smaug the Magnificent"
    assert sum(c["qty"] for c in saved["main"]) == 100
    commanders = [c for c in saved["main"] if c["name"] == "Smaug the Magnificent"]
    assert len(commanders) == 1 and commanders[0]["tags"] == ["commander"]


def test_saved_deck_key_shape(moxfield, server, helpers):
    server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    assert list(helpers.read_deck("Greed").keys()) == [
        "main", "side", "theme", "name", "commander",
    ]


def test_result_reports_the_save(moxfield, server):
    result = server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    assert result["saved"] == "Greed"
    assert result["theme"] == ""
    assert result["assembled"] is False


def test_fetch_without_save_as_writes_nothing(moxfield, server, store):
    server.moxfield_fetch_deck(DECK_ID)
    assert list(store.DECKS_DIR.glob("*.json")) == []


# ==========================================================================
# Decks with no commanders board
# ==========================================================================
@pytest.mark.parametrize(
    "label,mutate",
    [
        ("absent", lambda d: d.pop("commanders", None)),
        ("empty dict", lambda d: d.__setitem__("commanders", {})),
        ("null", lambda d: d.__setitem__("commanders", None)),
    ],
)
def test_non_commander_deck_keeps_its_old_shape(moxfield, server, helpers,
                                                moxfield_deck_raw, label, mutate):
    """A 60-card deck must not gain a commander field or stray tags."""
    payload = copy.deepcopy(moxfield_deck_raw)
    mutate(payload)
    moxfield.serve(payload)

    result = server.moxfield_fetch_deck(DECK_ID, save_as="Sixty")
    assert result["commander"] is None
    assert result["commander_count"] == 0
    assert result["main_count"] == 99
    assert not any("tags" in c for c in result["main"])
    assert "commander" not in helpers.read_deck("Sixty")


# ==========================================================================
# Partners, companions, duplicate guard
# ==========================================================================
def test_partner_commanders_come_back_as_a_list(moxfield, server, moxfield_deck_raw):
    payload = copy.deepcopy(moxfield_deck_raw)
    partner = copy.deepcopy(next(iter(payload["mainboard"].values())))
    partner["quantity"] = 1
    partner["card"] = dict(partner["card"], name="Thrasios, Triton Hero")
    payload["commanders"] = {
        "a": next(iter(moxfield_deck_raw["commanders"].values())),
        "b": partner,
    }
    moxfield.serve(payload)

    result = server.moxfield_fetch_deck(DECK_ID)
    assert result["commander"] == ["Smaug the Magnificent", "Thrasios, Triton Hero"]
    assert result["commander_count"] == 2
    assert [c.get("tags") for c in result["main"][:2]] == [["commander"], ["commander"]]


def test_companions_land_in_the_sideboard(moxfield, server, moxfield_deck_raw):
    payload = copy.deepcopy(moxfield_deck_raw)
    companion = copy.deepcopy(next(iter(payload["mainboard"].values())))
    companion["quantity"] = 1
    companion["card"] = dict(companion["card"], name="Lurrus of the Dream-Den")
    payload["companions"] = {"a": companion}
    moxfield.serve(payload)

    result = server.moxfield_fetch_deck(DECK_ID)
    assert "Lurrus of the Dream-Den" in {c["name"] for c in result["side"]}
    assert result["side_count"] == 23


def test_a_companion_already_in_the_sideboard_is_not_duplicated(moxfield, server,
                                                                moxfield_deck_raw):
    payload = copy.deepcopy(moxfield_deck_raw)
    existing = next(iter(payload["sideboard"].values()))
    payload["companions"] = {"a": copy.deepcopy(existing)}
    moxfield.serve(payload)

    result = server.moxfield_fetch_deck(DECK_ID)
    name = existing["card"]["name"]
    assert len([c for c in result["side"] if c["name"] == name]) == 1


def test_a_commander_also_sitting_in_the_mainboard_is_not_emitted_twice(
    moxfield, server, moxfield_deck_raw
):
    """101 cards with a duplicated commander is a list Moxfield refuses."""
    payload = copy.deepcopy(moxfield_deck_raw)
    payload["mainboard"] = dict(payload["mainboard"])
    payload["mainboard"]["dupkey"] = copy.deepcopy(
        next(iter(moxfield_deck_raw["commanders"].values()))
    )
    moxfield.serve(payload)

    result = server.moxfield_fetch_deck(DECK_ID)
    matches = [c for c in result["main"] if c["name"] == "Smaug the Magnificent"]
    assert len(matches) == 1
    assert matches[0]["tags"] == ["commander"]
    assert result["main_count"] == 100


# ==========================================================================
# Export round trip -- the two regressions meeting
# ==========================================================================
def test_imported_commander_deck_exports_with_a_commander_section(moxfield, server):
    """f1b0850 and 9c9e791 together: import 100, export 1 + 99."""
    server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    text = server.deck_export_arena("Greed")

    lines = text.splitlines()
    assert lines[0] == "Commander"
    assert lines[1] == "1 Smaug the Magnificent"
    deck_block = lines[lines.index("Deck") + 1:]
    deck_block = deck_block[: deck_block.index("") if "" in deck_block else len(deck_block)]
    assert sum(int(line.split()[0]) for line in deck_block if line.strip()) == 99
    assert text.count("Smaug the Magnificent") == 1


# ==========================================================================
# Offline behaviour
# ==========================================================================
def test_unreachable_moxfield_raises_rather_than_saving_a_partial_deck(
    offline, server, store
):
    import requests

    with pytest.raises(requests.RequestException):
        server.moxfield_fetch_deck(DECK_ID, save_as="Greed")
    assert list(store.DECKS_DIR.glob("*.json")) == []


def test_a_reordered_deck_is_the_same_deck(server):
    """Moxfield serves a deck's cards in a different order per request, so
    an order-sensitive compare made every sync report every deck changed."""
    deck = {"name": "D", "main": [{"name": "Sol Ring", "qty": 1, "tags": ["ramp"]},
                                  {"name": "Island", "qty": 24}], "side": []}
    reordered = dict(deck, main=list(reversed(deck["main"])))
    assert server._same_deck(deck, reordered)
    assert not server._same_deck(deck, dict(deck, main=[{"name": "Island", "qty": 23}, deck["main"][0]]))
    assert not server._same_deck(deck, dict(deck, main=[{"name": "Sol Ring", "qty": 1}, deck["main"][1]]))

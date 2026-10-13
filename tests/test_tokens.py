"""
deck_tokens: one row per distinct token across decks, and which are owned.

Scryfall is stubbed with a small world built to hold the cases that matter:
  - two printings of the same 1/1 white Spirit (must collapse to one row)
    beside a 3/1 white Spirit (must not);
  - Starscape Cleric, which is both a card and a token, so owning the CARD
    must not count as owning the token;
  - a Treasure owned as a DIFFERENT printing from the one all_parts names;
  - an emblem, which Scryfall lists as a combo_piece rather than a token;
  - a token whose all_parts printing has no TCGplayer id, so the buy link
    has to come from a search for another printing.
"""

import pytest

from conftest import FakeResponse


def token(id_, name, *, oracle, power=None, toughness=None, colors=(), text="",
          type_line=None, tcgplayer_id=None, set_="tset", cn="1"):
    return {
        "object": "card", "id": id_, "oracle_id": oracle, "name": name, "layout": "token",
        "type_line": type_line or f"Token Creature — {name}",
        "power": power, "toughness": toughness, "colors": list(colors),
        "oracle_text": text, "tcgplayer_id": tcgplayer_id, "digital": False,
        "set": set_, "collector_number": cn, "prices": {"usd": "0.25"},
    }


SPIRIT_A = token("spirit-a", "Spirit", oracle="o-spirit11", power="1", toughness="1", colors="W", text="Flying")
SPIRIT_B = token("spirit-b", "Spirit", oracle="o-spirit11", power="1", toughness="1", colors="W", text="Flying",
                 tcgplayer_id=111)
SPIRIT_31 = token("spirit-31", "Spirit", oracle="o-spirit31", power="3", toughness="1", colors="W", text="Flying",
                  tcgplayer_id=222)
TREASURE = token("treasure-a", "Treasure", oracle="o-treasure", type_line="Token Artifact — Treasure",
                 text="{T}, Sacrifice this token: Add one mana of any color.", tcgplayer_id=333)
TREASURE_OTHER = dict(TREASURE, id="treasure-b", set="tother", collector_number="9")
CLERIC_TOKEN = token("cleric-t", "Starscape Cleric", oracle="o-cleric", power="1", toughness="1", colors="B",
                     text="Flying", tcgplayer_id=444, set_="tcleric", cn="3")
EMBLEM = dict(token("emblem-x", "Kaito Emblem", oracle="o-emblem", type_line="Emblem — Kaito"), layout="emblem")

TOKENS = {t["id"]: t for t in (SPIRIT_A, SPIRIT_B, SPIRIT_31, TREASURE, TREASURE_OTHER, CLERIC_TOKEN, EMBLEM)}


def card(name, *parts, id_=None):
    id_ = id_ or f"card-{name}"
    all_parts = [{"id": id_, "component": "combo_piece", "name": name, "type_line": "Creature"}]
    for p in parts:
        component = "combo_piece" if p["type_line"].startswith("Emblem") else "token"
        all_parts.append({"id": p["id"], "component": component, "name": p["name"], "type_line": p["type_line"]})
    return {"object": "card", "id": id_, "name": name, "layout": "normal", "type_line": "Creature",
            "set": "abc", "collector_number": "7", "all_parts": all_parts}


CARDS = {c["name"].lower(): c for c in (
    card("Spirit Maker", SPIRIT_A, TREASURE),
    card("Other Spirit Maker", SPIRIT_B, SPIRIT_31),
    card("Kaito", EMBLEM),
    card("Starscape Cleric", CLERIC_TOKEN, id_="cleric-card"),
    card("Island"),
)}
BY_ID = {**TOKENS, **{c["id"]: c for c in CARDS.values()}}


@pytest.fixture
def scryfall(http, server, monkeypatch):
    monkeypatch.setattr(server.time, "sleep", lambda *_: None)
    state = {"searches": 0, "search_status": 200}

    def collection(method, url, kwargs):
        data, not_found = [], []
        for ident in (kwargs.get("json") or {}).get("identifiers", []):
            if "id" in ident:
                found = BY_ID.get(ident["id"])
            elif "name" in ident:
                found = CARDS.get(ident["name"].lower())
            else:
                found = next((c for c in BY_ID.values() if c.get("set") == ident["set"]
                              and c.get("collector_number") == ident["collector_number"]), None)
            (data if found else not_found).append(found or ident)
        return FakeResponse({"data": data, "not_found": not_found})

    def search(method, url, kwargs):
        state["searches"] += 1
        if state["search_status"] != 200:
            return FakeResponse({"object": "error"}, status_code=state["search_status"])
        q = (kwargs.get("params") or {}).get("q", "")
        hits = [t for t in TOKENS.values() if f"oracleid:{t['oracle_id']}" in q and t["tcgplayer_id"]]
        return FakeResponse({"data": hits, "has_more": False})

    http.add("api.scryfall.com/cards/collection", collection, method="POST")
    http.add("api.scryfall.com/cards/search", search, method="GET")
    return state


@pytest.fixture
def decks(server, helpers):
    server.deck_save("Alpha", helpers.cards(("Spirit Maker", 1), ("Kaito", 1), ("Island", 10)))
    server.deck_save("Beta", helpers.cards(("Other Spirit Maker", 1), ("Starscape Cleric", 1), ("Spirit Maker", 1)))


def put(store, rows, name="default"):
    store._save_collection(rows, name)


def run(server, tmp_path, **kwargs):
    kwargs.setdefault("out_dir", str(tmp_path))
    return server.deck_tokens(**kwargs)


def row(result, name, pt=""):
    return next(r for r in result["tokens"] if r["name"] == name and r["pt"] == pt)


def test_one_row_per_distinct_token(scryfall, decks, server, store, tmp_path):
    put(store, [])
    result = run(server, tmp_path)
    spirits = sorted(r["pt"] for r in result["tokens"] if r["name"] == "Spirit")
    assert spirits == ["1/1", "3/1"]   # two printings of the 1/1 collapse; the 3/1 stays apart
    assert (result["distinct_tokens"], result["emblems"]) == (4, 1)
    assert row(result, "Spirit", "1/1")["made_by"] == {
        "Alpha": ["Spirit Maker"], "Beta": ["Other Spirit Maker", "Spirit Maker"],
    }
    assert row(result, "Spirit", "1/1")["section"] == "White"
    assert row(result, "Kaito Emblem")["section"] == "Emblem"


def test_ownership_is_by_exact_printing(scryfall, decks, server, store, tmp_path):
    put(store, [
        # The Starscape Cleric CARD is not the token.
        {"name": "Starscape Cleric", "qty": 1,
         "printings": [{"set": "abc", "qty": 1, "cn": "7", "scryfall_id": "cleric-card", "is_token": False}]},
        # A different Treasure printing from the one all_parts names still counts.
        {"name": "Treasure", "qty": 2, "printings": [{"set": "tother", "qty": 2, "cn": "9"}]},
    ])
    result = run(server, tmp_path)
    assert row(result, "Treasure")["status"] == "have"
    assert row(result, "Treasure")["owned"] == 2
    assert row(result, "Starscape Cleric", "1/1")["status"] == "missing"


def test_a_name_that_cannot_be_pinned_to_a_printing_says_check(scryfall, decks, server, store, tmp_path):
    put(store, [{"name": "Spirit", "qty": 1, "printings": [{"set": "", "qty": 1}]}])
    result = run(server, tmp_path)
    assert {r["pt"]: r["status"] for r in result["tokens"] if r["name"] == "Spirit"} == {"1/1": "check", "3/1": "check"}
    assert "Spirit" not in {t["name"] for t in result["to_get"]}


def test_to_get_finds_a_buyable_printing(scryfall, decks, server, store, tmp_path):
    put(store, [])
    result = run(server, tmp_path)
    # Emblems aren't something you order.
    assert sorted((t["name"], t["pt"]) for t in result["to_get"]) == [
        ("Spirit", "1/1"), ("Spirit", "3/1"), ("Starscape Cleric", "1/1"), ("Treasure", ""),
    ]
    # The 1/1 Spirit's all_parts printing (spirit-a) has no id; spirit-b does.
    assert "1-111" in result["tcgplayer_share_url"].replace("%7C", "|")
    assert result["no_product_id"] == []
    assert scryfall["searches"] == 1   # one batched search, not one per token


def test_a_rate_limit_stops_the_lookup_and_says_so(scryfall, decks, server, store, tmp_path):
    put(store, [])
    scryfall["search_status"] = 429
    result = run(server, tmp_path)
    assert scryfall["searches"] == 1
    assert "rate-limited" in result["warning"]


def test_deck_names_narrows_the_list(scryfall, decks, server, store, tmp_path):
    put(store, [])
    result = run(server, tmp_path, deck_names=["Alpha"])
    assert result["decks"] == ["Alpha"]
    assert {r["name"] for r in result["tokens"]} == {"Spirit", "Treasure", "Kaito Emblem"}


def test_the_checklist_csv(scryfall, decks, server, store, tmp_path):
    put(store, [])
    result = run(server, tmp_path)
    lines = open(result["csv_path"], encoding="utf-8").read().splitlines()
    assert lines[0] == "Owned,Status,Section,Token,P/T,Colors,Text,Made by"
    assert len(lines) == 1 + len(result["tokens"])


def test_offline_is_reported_not_raised(decks, server, store, tmp_path, offline):
    put(store, [])
    result = run(server, tmp_path)
    assert result["tokens"] == []
    assert "incomplete" in result["warning"]

"""
Web backend routes, exercised as functions rather than over HTTP.

The web GUI and the MCP server write the SAME deck files, so the two have to
agree on what an omitted field means. Both regressions here are that
agreement breaking:

  2faef17 -- the deck editor's autosave sends no "assembled" field at all
             (see DeckEditorView.scheduleSave), so a PUT that treated a
             missing field as False would unbuild a deck on every keystroke.
  e686eba -- paste-to-replace rebuilt main/side from the pasted text, which
             carries no tags, and so threw away every per-card tag.

REQUIRES FASTAPI, which lives in deckforge_web/backend/venv, not in the MCP
venv. Under the MCP interpreter these skip rather than fail. Run them with:
    deckforge_web/backend/venv/bin/python3 -m pytest tests/
"""

import pytest

pytest.importorskip("fastapi", reason="web backend tests need deckforge_web/backend/venv")

from app import db  # noqa: E402
from app.routers import decks as routes  # noqa: E402
from app.schemas import DeckImportReplaceIn, DeckSaveIn, SwapActionIn  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from deckforge_shared import storage  # noqa: E402


@pytest.fixture(autouse=True)
def _db():
    db.init_db()


@pytest.fixture
def no_card_lookups(monkeypatch):
    """The routes decorate decks with cached card data; that is not under test."""
    from app import cache

    monkeypatch.setattr(cache, "get_cards_bulk", lambda names: {})
    monkeypatch.setattr(routes.cache, "get_cards_bulk", lambda names: {})


def save_in(**kwargs):
    return DeckSaveIn.model_validate(kwargs)


def save_deck(name, payload):
    """A save from a tab that has the latest copy."""
    payload.revision = storage.deck_revision(name)
    return routes.save_deck(name, payload)


# ==========================================================================
# assembled -- regression 2faef17
# ==========================================================================
def test_gui_autosave_without_the_field_keeps_the_flag(store, helpers):
    """REGRESSION 2faef17 on the web path.

    Reproduces the deck editor's autosave exactly: a PUT carrying main, side,
    theme and commander, and no "assembled" key at all.
    """
    store._save_deck_raw("Nelly", {
        "name": "Nelly", "main": [{"name": "Sol Ring", "qty": 1}], "side": [],
        "theme": "t", "commander": "Nelly Borca", "assembled": True,
    })

    out = save_deck("Nelly", save_in(
        main=[{"name": "Sol Ring", "qty": 1}, {"name": "War Room", "qty": 1}],
        side=[], theme="t", commander="Nelly Borca",
    ))

    saved = helpers.read_deck("Nelly")
    assert saved.get("assembled") is True, "the autosave unbuilt the deck"
    assert out.assembled is True
    assert len(saved["main"]) == 2, "the edit itself must still have landed"
    assert saved["commander"] == "Nelly Borca"


CONTEXT = "Plan: drain.\n\nWINCONS:\n1. Crawler\n- note\n"


def test_saving_deck_context_keeps_cards_tags_commander_assembled_and_link(store, helpers):
    store._save_deck_raw("Nelly", {
        "name": "Nelly", "theme": "old", "commander": "Nelly Borca", "assembled": True,
        "main": [{"name": "Nelly Borca", "qty": 1, "tags": ["commander"]}],
        "side": [{"name": "Sol Ring", "qty": 1, "tags": ["ramp"]}],
    })
    store.set_deck_moxfield_id("Nelly", "abc123")

    save_deck("Nelly", save_in(
        main=[{"name": "Nelly Borca", "qty": 1, "tags": ["commander"]}],
        side=[{"name": "Sol Ring", "qty": 1, "tags": ["ramp"]}],
        theme=CONTEXT, commander="Nelly Borca", allow_invalid_context=True,
    ))

    saved = helpers.read_deck("Nelly")
    assert saved["theme"] == CONTEXT, "line breaks and list markers must survive"
    assert saved["main"] == [{"name": "Nelly Borca", "qty": 1, "tags": ["commander"]}]
    assert saved["side"] == [{"name": "Sol Ring", "qty": 1, "tags": ["ramp"]}]
    assert saved["commander"] == "Nelly Borca"
    assert saved["assembled"] is True
    assert store.deck_moxfield_id("Nelly") == "abc123"


def test_assembled_false_from_the_api_clears_it(store, helpers):
    store._save_deck_raw("Nelly", {"name": "Nelly", "main": [], "side": [], "theme": "",
                                   "assembled": True})
    out = save_deck("Nelly", save_in(main=[], side=[], theme="", assembled=False))
    assert "assembled" not in helpers.read_deck("Nelly")
    assert out.assembled is False


def test_assembled_true_from_the_api_sets_it(helpers):
    save_deck("Nelly", save_in(main=[], side=[], theme="", assembled=True))
    assert helpers.read_deck("Nelly").get("assembled") is True


def test_a_deck_created_fresh_from_the_gui_has_no_assembled_key(helpers):
    save_deck("Brand New", save_in(main=[], side=[], theme=""))
    assert "assembled" not in helpers.read_deck("Brand New")


def test_the_web_and_mcp_paths_agree_on_an_omitted_flag(server, store, helpers):
    """Both writers, same file, same rule -- which is the whole point."""
    server.deck_save("Shared", helpers.cards(("Sol Ring", 1)), assembled=True)
    save_deck("Shared", save_in(main=[{"name": "Sol Ring", "qty": 1}], side=[],
                                       theme=""))
    assert helpers.read_deck("Shared").get("assembled") is True

    server.deck_save("Shared", helpers.cards(("Sol Ring", 1)))
    assert helpers.read_deck("Shared").get("assembled") is True


# ==========================================================================
# paste-to-replace -- regression e686eba
# ==========================================================================
def test_import_replace_keeps_tags_matched_by_name(store, helpers, no_card_lookups):
    """REGRESSION e686eba on the web path: a paste carries no tags."""
    store._save_deck_raw("Nelly", {
        "name": "Nelly",
        "main": [
            {"name": "Sol Ring", "qty": 1, "tags": ["ramp"]},
            {"name": "Lightning Bolt", "qty": 1, "tags": ["burn"]},
        ],
        "side": [], "theme": "t", "commander": "Nelly Borca", "assembled": True,
    })

    routes.import_replace_deck(
        "Nelly",
        DeckImportReplaceIn(text="Deck\n1 Lightning Bolt\n1 Sol Ring\n1 Mana Crypt"),
    )

    saved = helpers.read_deck("Nelly")
    by_name = {c["name"]: c for c in saved["main"]}
    assert by_name["Sol Ring"]["tags"] == ["ramp"]
    assert by_name["Lightning Bolt"]["tags"] == ["burn"], "tags matched by position"
    assert not by_name["Mana Crypt"].get("tags"), "a new card arrives untagged"


def test_import_replace_keeps_theme_commander_and_assembled(store, helpers,
                                                            no_card_lookups):
    store._save_deck_raw("Nelly", {
        "name": "Nelly", "main": [{"name": "Sol Ring", "qty": 1}], "side": [],
        "theme": "t", "commander": "Nelly Borca", "assembled": True,
    })
    routes.import_replace_deck("Nelly", DeckImportReplaceIn(text="Deck\n1 Sol Ring"))

    saved = helpers.read_deck("Nelly")
    assert saved.get("assembled") is True
    assert saved["theme"] == "t"
    assert saved["commander"] == "Nelly Borca"


def test_import_replace_of_an_unknown_deck_is_a_404(no_card_lookups):

    with pytest.raises(HTTPException) as excinfo:
        routes.import_replace_deck("nope", DeckImportReplaceIn(text="Deck\n1 Sol Ring"))
    assert excinfo.value.status_code == 404


# ==========================================================================
# Export -- regression 9c9e791 on the web path
# ==========================================================================
def test_web_export_emits_a_commander_section(store):
    """The download button must produce a Moxfield-importable list too."""
    store._save_deck_raw("Greed", {
        "name": "Greed", "commander": "Smaug the Magnificent", "side": [],
        "main": [{"name": "Smaug the Magnificent", "qty": 1}, {"name": "Sol Ring", "qty": 1}],
        "theme": "",
    })
    response = routes.export_deck("Greed")
    text = bytes(response.body).decode()

    assert text.startswith("Commander\n1 Smaug the Magnificent\n")
    assert text.count("Smaug the Magnificent") == 1
    assert "Deck\n1 Sol Ring" in text


def test_export_filename_is_sanitised(store):
    store._save_deck_raw("You Sure about that?", {"name": "x", "main": [], "side": [],
                                                  "theme": ""})
    response = routes.export_deck("You Sure about that?")
    assert 'filename="You_Sure_about_that_.txt"' in response.headers["content-disposition"]


# ==========================================================================
# The rest of the deck routes
# ==========================================================================
def test_list_decks_reports_counts_and_assembled(server, helpers):
    server.deck_save("A", helpers.cards(("Sol Ring", 1), ("Island", 9)), theme="ramp",
                     assembled=True)
    (summary,) = routes.list_decks()
    assert (summary.name, summary.theme, summary.main_count, summary.assembled) == (
        "A", "ramp", 10, True,
    )


def test_create_deck_then_conflict(no_card_lookups):
    from app.schemas import DeckCreateIn

    assert routes.create_deck(DeckCreateIn(name="New", theme="t")).name == "New"
    with pytest.raises(HTTPException) as excinfo:
        routes.create_deck(DeckCreateIn(name="New", theme="t"))
    assert excinfo.value.status_code == 409


def test_get_deck_returns_tags_and_commander(store, no_card_lookups):
    store._save_deck_raw("D", {
        "name": "D", "main": [{"name": "Sol Ring", "qty": 1, "tags": ["ramp"]}],
        "side": [], "theme": "t", "commander": "Smaug", "assembled": True,
    })
    out = routes.get_deck("D")
    assert out.commander == "Smaug"
    assert out.assembled is True
    assert out.main[0].tags == ["ramp"]


def test_get_unknown_deck_is_a_404(no_card_lookups):

    with pytest.raises(HTTPException) as excinfo:
        routes.get_deck("nope")
    assert excinfo.value.status_code == 404


def test_delete_deck(server, helpers, store):
    server.deck_save("A", helpers.cards(("Sol Ring", 1)))
    assert routes.delete_deck("A") == {"deleted": "A"}
    assert not store._deck_path("A").exists()


def test_import_new_deck_parses_the_paste(no_card_lookups, helpers):
    from app.schemas import DeckImportCreateIn

    routes.import_new_deck(DeckImportCreateIn(name="Fresh",
                                              text="Deck\n1 Sol Ring\n\nSideboard\n2 Negate"))
    saved = helpers.read_deck("Fresh")
    assert saved["main"] == [{"name": "Sol Ring", "qty": 1}]
    assert saved["side"] == [{"name": "Negate", "qty": 2}]


# ==========================================================================
# CARDS_MENTIONED parsing (the command bar's card gallery)
# ==========================================================================
from app.routers.command import _extract_cards_mentioned as extract  # noqa: E402


def test_trailing_marker_line_is_split_off():
    assert extract(
        "Here is your deck.\n"
        "CARDS_MENTIONED: Atraxa, Praetors' Voice | Sol Ring | Jace, the Mind Sculptor"
    ) == (
        "Here is your deck.",
        ["Atraxa, Praetors' Voice", "Sol Ring", "Jace, the Mind Sculptor"],
    )


def test_commas_inside_names_survive_the_bar_separator():
    _, names = extract("x\nCARDS_MENTIONED: Atraxa, Praetors' Voice | Sol Ring")
    assert names == ["Atraxa, Praetors' Voice", "Sol Ring"]


def test_comma_separator_is_accepted_as_a_fallback():
    assert extract("Try these.\nCARDS_MENTIONED: Sol Ring, Lightning Bolt, Counterspell") == (
        "Try these.",
        ["Sol Ring", "Lightning Bolt", "Counterspell"],
    )


def test_a_mid_reply_marker_must_not_truncate_the_answer():
    """Truncating real content is worse than showing no gallery."""
    text = ("Intro line.\nCARDS_MENTIONED: Sol Ring | Mana Crypt\n"
            "But then I kept talking about the deck.")
    assert extract(text) == (text, [])


def test_no_marker_leaves_the_text_untouched():
    assert extract("Just a normal reply.") == ("Just a normal reply.", [])


@pytest.mark.parametrize("line", ["CARDS_MENTIONED:", "CARDS_MENTIONED:    ",
                                  "CARDS_MENTIONED: | | |"])
def test_a_marker_with_no_names_is_still_stripped(line):
    assert extract("All done.\n" + line) == ("All done.", [])


@pytest.mark.parametrize("marker", ["cards_mentioned", "Cards_Mentioned", "CARDS_MENTIONED"])
def test_the_marker_is_case_insensitive(marker):
    assert extract(f"Reply.\n   {marker}:   Sol Ring   |   Mana Crypt   ") == (
        "Reply.", ["Sol Ring", "Mana Crypt"],
    )


def test_trailing_blank_lines_after_the_marker():
    assert extract("Reply.\nCARDS_MENTIONED: Sol Ring\n\n\n   ") == ("Reply.", ["Sol Ring"])


def test_a_blank_line_before_the_marker_is_trimmed():
    assert extract("Reply body.\n\nCARDS_MENTIONED: Sol Ring") == ("Reply body.", ["Sol Ring"])


def test_names_are_deduplicated_case_insensitively_in_order():
    """Fuzzy resolution would otherwise render one card twice in the gallery."""
    assert extract("Reply.\nCARDS_MENTIONED: Sol Ring | sol ring | Mana Crypt | Sol Ring") == (
        "Reply.", ["Sol Ring", "Mana Crypt"],
    )


def test_empty_entries_between_separators_are_dropped():
    assert extract("Reply.\nCARDS_MENTIONED: Sol Ring || Mana Crypt |") == (
        "Reply.", ["Sol Ring", "Mana Crypt"],
    )


def test_empty_string():
    assert extract("") == ("", [])


def test_a_reply_that_is_only_the_marker():
    assert extract("CARDS_MENTIONED: Sol Ring") == ("", ["Sol Ring"])


def test_marker_like_text_mid_sentence_is_not_the_marker():
    text = "I would not say CARDS_MENTIONED: anything here mid-sentence, sorry."
    assert extract(text) == (text, [])


# ==========================================================================
# Deck context format
# ==========================================================================
BAD_CONTEXT = "Summary.\n\nNOTES:\n- x"


def test_save_rejects_a_bad_context_and_writes_nothing(store, helpers):

    store._save_deck_raw("D", {"name": "D", "main": [], "side": [], "theme": "Good."})
    with pytest.raises(HTTPException) as excinfo:
        save_deck("D", save_in(main=[], side=[], theme=BAD_CONTEXT))
    assert excinfo.value.status_code == 422
    assert "NOTES" in excinfo.value.detail
    assert helpers.read_deck("D")["theme"] == "Good."


def test_save_context_override_then_ordinary_autosave(store, helpers):
    save_deck("D", save_in(main=[], side=[], theme=BAD_CONTEXT, allow_invalid_context=True))
    save_deck("D", save_in(main=[{"name": "Sol Ring", "qty": 1}], side=[], theme=BAD_CONTEXT))
    saved = helpers.read_deck("D")
    assert saved["theme"] == BAD_CONTEXT and len(saved["main"]) == 1


# ==========================================================================
# stale tabs -- an old copy must never overwrite a newer one
# ==========================================================================
@pytest.mark.parametrize("revision", ["old", None])
def test_a_save_from_a_stale_tab_is_refused(store, helpers, revision):
    store._save_deck_raw("D", {"name": "D", "main": [{"name": "New", "qty": 1}], "side": []})
    with pytest.raises(HTTPException) as e:
        routes.save_deck("D", save_in(main=[{"name": "Old", "qty": 1}], revision=revision))
    assert e.value.status_code == 409
    assert helpers.read_deck("D")["main"] == [{"name": "New", "qty": 1}]


def test_consecutive_saves_follow_the_revision_each_returns(store, helpers, no_card_lookups):
    store._save_deck_raw("D", {"name": "D", "main": [], "side": []})
    revision = routes.get_deck("D").revision
    for qty in (1, 2):
        out = routes.save_deck("D", save_in(main=[{"name": "A", "qty": qty}], revision=revision))
        assert out.revision != revision
        revision = out.revision
    assert helpers.read_deck("D")["main"][0]["qty"] == 2


# ==========================================================================
# swaps
# ==========================================================================
def swap_in(**kwargs):
    return SwapActionIn.model_validate(kwargs)


def test_swap_round_trip_and_autosave_keeps_it(store, helpers, no_card_lookups):
    store._save_deck_raw("D", {"name": "D", "main": [{"name": "A", "qty": 1}], "side": []})
    out = routes.change_swap("D", swap_in(action="propose", out="A", **{"in": "B"}, reason="r"))
    assert out.model_dump()["swaps"] == [{"out": "A", "in": "B", "reason": "r", "status": "proposed"}]
    save_deck("D", save_in(
        main=[c.model_dump(exclude={"card"}) for c in out.main],
        side=[c.model_dump(exclude={"card"}) for c in out.side],
    ))
    assert routes.get_deck("D").swaps == out.swaps


def test_a_failed_swap_is_a_409_and_saves_nothing(store, no_card_lookups):
    store._save_deck_raw("D", {"name": "D", "main": [], "side": []})
    before = store.deck_revision("D")
    with pytest.raises(HTTPException) as e:
        routes.change_swap("D", swap_in(action="make", out="A", **{"in": "B"}))
    assert e.value.status_code == 409
    assert store.deck_revision("D") == before


def test_replacements_are_in_color_not_in_the_deck_and_easiest_first(store, monkeypatch):
    def card(name, identity):
        return {"name": name, "name_key": name, "color_identity": identity,
                "fetched_at": "", "price_updated_at": ""}

    store._save_deck_raw("D", {"name": "D", "commander": "Boss", "side": [],
                               "main": [{"name": "Have", "qty": 1}, {"name": "Swamp", "qty": 1}]})
    store._save_collection([{"name": "Mine", "qty": 1}])
    store._save_collection([{"name": "Lent", "qty": 1}], "friend_x")
    monkeypatch.setattr(routes.cache, "get_cards_bulk", lambda names: {"boss": card("Boss", ["B"])})
    searched = []

    def search(q, limit, scryfall_filter):
        searched.append(scryfall_filter)
        return [card("Shop", ["B"]), card("Lent", []), card("Blue", ["U"]), card("Have", ["B"]),
                card("Swamp", ["B"]), card("Mine", ["B"])]

    monkeypatch.setattr(routes.cache, "search_cards", search)
    found = routes.find_replacements("D", "x")
    assert [(r.card.name, r.status) for r in found] == [
        ("Swamp", "owned"), ("Mine", "owned"), ("Lent", "friend"), ("Shop", "buy"),
    ]
    assert searched == ["id<=B f:commander"]


def test_cards_cached_before_layouts_were_stored_are_fetched_again(monkeypatch):
    from app import cache

    with db.get_conn() as conn:
        conn.execute("DELETE FROM cards")
        conn.execute("ALTER TABLE cards DROP COLUMN layout")
        conn.executemany(
            "INSERT INTO cards (name_key, name, fetched_at, price_updated_at) VALUES (?, ?, '', '')",
            [("a // b", "A // B"), ("plain", "Plain")],
        )
    db.init_db()
    posted = []

    class Response:
        ok, status_code = True, 200

        def json(self):
            return {"data": [{"name": "A // B", "layout": "transform"}]}

    def post(url, json, **kwargs):
        posted.append(json["identifiers"])
        return Response()

    monkeypatch.setattr(cache.requests, "post", post)
    cards = cache.get_cards_bulk(["A // B", "Plain"])
    assert posted == [[{"name": "A // B"}]]
    assert cards["a // b"]["layout"] == "transform"


# ==========================================================================
# two-sided cards
# ==========================================================================
@pytest.mark.parametrize("layout, flips", [("modal_dfc", True), ("transform", True),
                                           ("adventure", False), ("normal", False), (None, False)])
def test_only_two_sided_cards_have_a_back_image(monkeypatch, layout, flips):
    from app import cache

    front = "https://img.example/normal/front/a/b/x.jpg"
    downloaded = []

    def download(name_key, scryfall_id, url):
        downloaded.append(url)
        return "file.jpg" if url else None

    monkeypatch.setattr(cache, "_download_image", download)
    card = cache._upsert_card({"name": "A // B", "scryfall_id": "x", "image_url": front, "layout": layout})
    assert downloaded == [front], "the back is only fetched when someone flips the card"
    assert (card["back_image_url"] == f"{card['image_url']}&face=back") is flips
    assert bool(cache.back_image(card)) is flips
    if flips:
        assert downloaded[-1] == front.replace("/front/", "/back/")


# ==========================================================================
# friend wish lists
# ==========================================================================
def test_wishlist_routes_cut_and_restore(store, no_card_lookups):
    from app.routers import friends

    store._save_collection([{"name": "Lent", "qty": 1}], "friend_chad")
    store._save_deck_raw("D", {"name": "D", "main": [{"name": "Lent", "qty": 1}], "side": [], "theme": ""})
    assert friends.list_friends() == [{"key": "friend_chad", "name": "Chad"}]
    assert [c["name"] for c in friends.get_wishlist("friend_chad")["cards"]] == ["Lent"]

    after = friends.cut_card("friend_chad", friends.CutIn(name="Lent", cut=True))
    assert after["cards"] == [] and [c["name"] for c in after["cut"]] == ["Lent"]
    restored = friends.cut_card("friend_chad", friends.CutIn(name="Lent", cut=False))
    assert [c["name"] for c in restored["cards"]] == ["Lent"]

    with pytest.raises(HTTPException) as missing:
        friends.get_wishlist("friend_nobody")
    assert missing.value.status_code == 404

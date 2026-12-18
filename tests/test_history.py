"""
Deck version history: every write is recorded, bursts are folded together,
and any version can be compared against another or put back -- including
after the deck was deleted.

The clock is storage._now, patched per test, so "ten minutes later" is a
number rather than a sleep.
"""

import json

import pytest

from deckforge_shared import history, storage


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        t = 1_800_000_000.0

        def advance(self, minutes):
            self.t += minutes * 60

    c = Clock()
    monkeypatch.setattr(storage, "_now", lambda: c.t)
    return c


def write(name, main, source="claude", **extra):
    storage._save_deck_raw(name, {"name": name, "main": main, "side": [], "theme": "", **extra}, source=source)


def versions(name):
    return history.list_versions(name)["versions"]


# ==========================================================================
# Recording
# ==========================================================================
def test_every_write_is_a_version_newest_first(clock):
    write("D", [{"name": "Sol Ring", "qty": 1}], source="import")
    clock.advance(30)
    write("D", [{"name": "Sol Ring", "qty": 1}, {"name": "Island", "qty": 1}])
    listed = versions("D")
    assert [v["version"] for v in listed] == [2, 1]
    assert [v["source"] for v in listed] == ["claude", "import"]
    assert listed[0]["main_count"] == 2
    assert history.list_versions("D")["current_version"] == 2


def test_a_burst_of_edits_from_one_writer_is_one_version(clock):
    write("D", [{"name": "A", "qty": 1}], source="import")
    for qty in range(2, 7):
        clock.advance(1)
        write("D", [{"name": "A", "qty": qty}], source="web")
    listed = versions("D")
    assert len(listed) == 2, "autosave should not make a version per keystroke"
    assert listed[0]["edits"] == 5
    # The state before the burst survives as its own version.
    assert history.get_version("D", 1)["deck"]["main"] == [{"name": "A", "qty": 1}]
    assert history.get_version("D", 2)["deck"]["main"] == [{"name": "A", "qty": 6}]


def test_a_pause_or_a_different_writer_starts_a_new_version(clock):
    write("D", [{"name": "A", "qty": 1}], source="web")
    clock.advance(11)  # past the idle gap
    write("D", [{"name": "A", "qty": 2}], source="web")
    clock.advance(1)
    write("D", [{"name": "A", "qty": 3}], source="claude")  # GUI edit, then Claude retags
    assert [v["source"] for v in versions("D")] == ["claude", "web", "web"]
    # So "undo what Claude just did" has a version to go back to.
    assert history.get_version("D", 2)["deck"]["main"][0]["qty"] == 2


def test_folding_stops_after_an_hour_even_with_no_pause(clock):
    write("D", [{"name": "A", "qty": 0}], source="web")
    for qty in range(1, 15):
        clock.advance(5)
        write("D", [{"name": "A", "qty": qty}], source="web")
    assert len(versions("D")) == 2


def test_imports_never_fold_together(clock):
    write("D", [{"name": "A", "qty": 1}], source="import")
    clock.advance(1)
    write("D", [{"name": "A", "qty": 2}], source="import")
    assert len(versions("D")) == 2


def test_a_save_that_changes_nothing_is_not_a_version(clock):
    write("D", [{"name": "A", "qty": 1}], source="import")
    clock.advance(30)
    write("D", [{"name": "A", "qty": 1}], source="web")
    assert len(versions("D")) == 1


def test_a_deck_from_before_history_keeps_its_old_state(clock, helpers):
    """A deck file written before this feature existed has no history; the
    first edit must not be the first thing on record, or it can't be undone."""
    storage._deck_path("Old").write_text(json.dumps(
        {"name": "Old", "main": [{"name": "Rhystic Study", "qty": 1}], "side": [], "theme": ""}))
    write("Old", [{"name": "Island", "qty": 1}])
    listed = versions("Old")
    assert [v["source"] for v in listed] == ["claude", "before-history"]
    assert history.get_version("Old", 1)["deck"]["main"][0]["name"] == "Rhystic Study"


def test_listing_an_untouched_old_deck_shows_its_current_state():
    storage._deck_path("Old").write_text(json.dumps({"name": "Old", "main": [], "side": []}))
    listed = history.list_versions("Old")
    assert listed["current_version"] == 1
    assert listed["versions"][0]["source"] == "before-history"


def test_unlabelled_versions_are_pruned_labelled_ones_kept(clock, monkeypatch):
    monkeypatch.setattr(storage, "MAX_VERSIONS", 5)
    write("D", [{"name": "A", "qty": 1}], source="import")
    history.checkpoint("D", "the original")
    for qty in range(2, 12):
        write("D", [{"name": "A", "qty": qty}], source="import")
    listed = versions("D")
    labelled = [v for v in listed if v["label"]]
    assert [v["label"] for v in labelled] == ["the original"]
    assert len(listed) - len(labelled) == 5
    assert listed[0]["main_count"] == 11, "the current deck is never pruned"
    # Numbers are never reused after pruning.
    assert listed[0]["version"] == 11


def test_checkpoint_labels_the_current_version_or_adds_one(clock):
    write("D", [{"name": "A", "qty": 1}], source="import")
    first = history.checkpoint("D", "v1 build")
    assert first["version"] == 1 and first["label"] == "v1 build"
    second = history.checkpoint("D", "same cards, second name")
    assert second["version"] == 2, "an existing label is never overwritten"
    assert history.get_version("D", 1)["label"] == "v1 build"


def test_a_checkpoint_stops_later_edits_folding_into_it(clock):
    write("D", [{"name": "A", "qty": 1}], source="web")
    history.checkpoint("D", "keep this")
    clock.advance(1)
    write("D", [{"name": "A", "qty": 2}], source="web")
    assert history.get_version("D", 1)["deck"]["main"][0]["qty"] == 1


def test_checkpoint_needs_a_label():
    write("D", [])
    with pytest.raises(ValueError):
        history.checkpoint("D", "  ")


# ==========================================================================
# Comparing
# ==========================================================================
def test_diff_reports_cards_tags_and_deck_fields(clock):
    storage._save_deck_raw("D", {
        "name": "D", "theme": "Old plan.", "commander": "Nelly Borca, Impulsive Accuser",
        "main": [{"name": "Sol Ring", "qty": 1, "tags": ["ramp"]}, {"name": "Mountain", "qty": 10},
                 {"name": "Treasure Map // Treasure Cove", "qty": 1}],
        "side": [{"name": "Negate", "qty": 1}],
    }, source="import")
    storage._save_deck_raw("D", {
        "name": "D", "theme": "New plan.", "commander": "Nelly Borca, Impulsive Accuser", "assembled": True,
        "main": [{"name": "Sol Ring", "qty": 1, "tags": ["ramp", "staple"]}, {"name": "Mountain", "qty": 8},
                 {"name": "treasure map", "qty": 1}, {"name": "Arcane Signet", "qty": 1}],
        "side": [],
    }, source="import")
    d = history.diff_versions("D", 1)
    assert d["main"]["added"] == [{"name": "Arcane Signet", "qty": 1}]
    assert d["main"]["removed"] == [], "a front-face/case spelling is the same card"
    assert d["main"]["qty_changed"] == [{"name": "Mountain", "from": 10, "to": 8}]
    assert d["side"]["removed"] == [{"name": "Negate", "qty": 1}]
    assert d["tags_changed"] == [{"name": "Sol Ring", "added": ["staple"], "removed": []}]
    assert d["theme_changed"] is True
    assert "commander" not in d
    assert d["assembled"] == {"from": False, "to": True}
    assert "mainboard: +1 new, 1 count change" in d["summary"]
    assert d["from"]["version"] == 1 and d["to"]["version"] == 2


def test_diff_of_identical_versions_says_so(clock):
    write("D", [{"name": "A", "qty": 1}], source="import")
    history.checkpoint("D", "x")
    history.checkpoint("D", "y")
    assert history.diff_versions("D", 1, 2)["summary"] == "no changes"


def test_unknown_version_names_the_ones_that_exist(clock):
    write("D", [{"name": "A", "qty": 1}], source="import")
    with pytest.raises(history.HistoryError, match="Versions on record: 1"):
        history.diff_versions("D", 7)


# ==========================================================================
# Restoring
# ==========================================================================
def test_restore_puts_the_old_cards_back_as_a_new_version(clock, helpers):
    write("D", [{"name": "Rhystic Study", "qty": 1, "tags": ["draw"]}], source="import", commander="Baral")
    write("D", [{"name": "Island", "qty": 30}], source="import", assembled=True)
    result = history.restore_version("D", 1)
    saved = helpers.read_deck("D")
    assert saved["main"] == [{"name": "Rhystic Study", "qty": 1, "tags": ["draw"]}]
    assert saved["commander"] == "Baral"
    assert "assembled" not in saved, "restore is the whole deck, flags included"
    assert result["changes"]["main"]["added"] == [{"name": "Rhystic Study", "qty": 1}]
    listed = versions("D")
    assert listed[0]["version"] == 3 and listed[0]["source"] == "restore"
    assert listed[0]["restored_from"] == 1
    # ...and the restore can itself be undone.
    history.restore_version("D", 2)
    assert helpers.read_deck("D")["main"] == [{"name": "Island", "qty": 30}]


def test_restore_keeps_swap_rejections_and_the_moxfield_link(clock, helpers):
    write("D", [{"name": "Sol Ring", "qty": 1}], source="import")
    rejection = {"out": "Sol Ring", "in": None, "reason": "never cutting it", "status": "rejected"}
    write("D", [{"name": "Sol Ring", "qty": 1}, {"name": "Island", "qty": 1}], swaps=[rejection])
    storage.set_deck_moxfield_id("D", "abc123")
    history.restore_version("D", 1)
    assert helpers.read_deck("D")["swaps"] == [rejection]
    assert storage.deck_moxfield_id("D") == "abc123"


def test_a_deleted_deck_keeps_its_history_and_can_be_restored(clock, helpers):
    write("D", [{"name": "A", "qty": 1}], source="import")
    write("D", [{"name": "B", "qty": 1}], source="import")
    assert storage.delete_deck("D")
    assert not storage._deck_path("D").exists()

    listed = history.list_versions("D")
    assert listed["deleted"] is True and listed["current_version"] is None
    assert [v["version"] for v in listed["versions"]] == [2, 1]

    result = history.restore_version("D", 1)
    assert result["recreated_deleted_deck"] is True
    assert helpers.read_deck("D")["main"] == [{"name": "A", "qty": 1}]
    after = history.list_versions("D")
    assert after["deleted"] is False
    assert [v["version"] for v in after["versions"]] == [3, 2, 1], "the old history came back with it"


def test_delete_records_edits_made_outside_the_history_first(clock):
    write("D", [{"name": "A", "qty": 1}], source="import")
    # Someone edits the file by hand, then deletes the deck.
    storage._deck_path("D").write_text(json.dumps({"name": "D", "main": [{"name": "Hand", "qty": 1}], "side": []}))
    storage.delete_deck("D")
    assert history.get_version("D", 2)["deck"]["main"][0]["name"] == "Hand"


def test_a_new_deck_reusing_a_deleted_name_starts_a_clean_history(clock):
    write("D", [{"name": "Old", "qty": 1}], source="import")
    storage.delete_deck("D")
    clock.advance(1)
    write("D", [{"name": "New", "qty": 1}], source="import")
    listed = history.list_versions("D")
    assert listed["deleted"] is False
    assert [v["version"] for v in listed["versions"]] == [1]
    assert history.get_version("D", 1)["deck"]["main"][0]["name"] == "New"


def test_no_deck_and_no_history_is_an_error():
    with pytest.raises(history.HistoryError, match="No deck named"):
        history.list_versions("never existed")


def test_rename_carries_the_history(clock):
    write("Before", [{"name": "A", "qty": 1}], source="import")
    write("Before", [{"name": "B", "qty": 1}], source="import")
    storage.rename_deck("Before", "After")
    listed = history.list_versions("After")
    assert [v["source"] for v in listed["versions"]] == ["rename", "import", "import"]
    with pytest.raises(history.HistoryError):
        history.list_versions("Before")


# ==========================================================================
# The MCP tools
# ==========================================================================
def test_mcp_tools_round_trip(server, clock, helpers):
    server.deck_save("D", [{"name": "Sol Ring", "qty": 1}])
    clock.advance(30)
    server.deck_save("D", [{"name": "Sol Ring", "qty": 1}, {"name": "Arcane Signet", "qty": 1}])
    assert [v["source"] for v in server.deck_history("D")["versions"]] == ["claude", "claude"]
    assert server.deck_diff("D", 1)["main"]["added"] == [{"name": "Arcane Signet", "qty": 1}]
    assert server.deck_checkpoint("D", "two rocks")["label"] == "two rocks"
    assert server.deck_restore("D", 1)["restored_version"] == 1
    assert helpers.read_deck("D")["main"] == [{"name": "Sol Ring", "qty": 1}]


def test_mcp_tools_return_errors_not_exceptions(server):
    assert "error" in server.deck_history("nope")
    assert "error" in server.deck_diff("nope", 1)
    assert "error" in server.deck_restore("nope", 1)
    assert "error" in server.deck_checkpoint("nope", "x")


def test_mcp_delete_then_restore(server, clock, helpers):
    server.deck_save("D", [{"name": "Sol Ring", "qty": 1}])
    server.deck_delete("D")
    assert server.deck_history("D")["deleted"] is True
    server.deck_restore("D", 1)
    assert helpers.read_deck("D")["main"] == [{"name": "Sol Ring", "qty": 1}]


# ==========================================================================
# The web routes (need fastapi; skip under the MCP venv)
# ==========================================================================
@pytest.fixture
def routes(monkeypatch):
    pytest.importorskip("fastapi", reason="web backend tests need deckforge_web/backend/venv")
    from app import cache, db
    from app.routers import decks

    db.init_db()
    monkeypatch.setattr(cache, "get_cards_bulk", lambda names: {})
    monkeypatch.setattr(decks.cache, "get_cards_bulk", lambda names: {})
    return decks


def test_web_autosaves_fold_and_restore_returns_the_deck(routes, clock):
    from app.schemas import DeckSaveIn

    write("D", [{"name": "A", "qty": 1}], source="import")
    for qty in (2, 3, 4):
        clock.advance(1)
        routes.save_deck("D", DeckSaveIn.model_validate({
            "main": [{"name": "A", "qty": qty}], "side": [], "theme": "",
            "revision": storage.deck_revision("D"),
        }))
    listed = routes.get_history("D")
    assert [v.source for v in listed.versions] == ["web", "import"]
    assert listed.versions[0].edits == 3

    diff = routes.get_history_diff("D", 1)
    assert diff["main"]["qty_changed"] == [{"name": "A", "from": 1, "to": 4}]

    before = storage.deck_revision("D")
    out = routes.restore_history_version("D", 1)
    assert [line.qty for line in out.main] == [1]
    assert out.revision != before, "an open editor must see the deck changed under it"


def test_web_checkpoint_and_delete_keep_history(routes, clock):
    from app.schemas import CheckpointIn
    from fastapi import HTTPException

    write("D", [{"name": "A", "qty": 1}], source="import")
    assert routes.create_checkpoint("D", CheckpointIn(label="good")).label == "good"
    assert routes.delete_deck("D") == {"deleted": "D"}
    assert routes.get_history("D").deleted is True

    with pytest.raises(HTTPException) as excinfo:
        routes.restore_history_version("D", 99)
    assert excinfo.value.status_code == 404
    with pytest.raises(HTTPException) as excinfo:
        routes.get_history("never")
    assert excinfo.value.status_code == 404
    with pytest.raises(HTTPException) as excinfo:
        routes.create_checkpoint("never", CheckpointIn(label="x"))
    assert excinfo.value.status_code == 404

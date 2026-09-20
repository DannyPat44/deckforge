"""
purchase_plan: the two halves of a buy, each in the shape it gets used in.

REGRESSION 1d328b6: the plan handed back one undifferentiated paste blob.
A friend needs a file they can open, sort and tick off; the TCGplayer half
needs to be on the clipboard ready to paste. Both halves need prices -- you
cannot see what you are asking a friend for otherwise -- which is why one
batched Scryfall lookup covers to_buy AND from_friend.

REGRESSION 5f035b7: tcgplayer_share_url, a Mass Entry link built from
product ids, as a fallback for when a name paste is rejected; and
non_ascii_names, which flags the names that get rejected.

REGRESSION 113f413: include_sideboard defaults to False.

Scryfall is stubbed. Nothing here writes to the real clipboard or to
~/Downloads: copy_tcgplayer_to_clipboard is turned off or the subprocess
call is patched, and out_dir always points at tmp_path.
"""

import csv
import json

import pytest

SCRYFALL_COLLECTION = "api.scryfall.com/cards/collection"

PRICES = {
    "Sol Ring": ("1.50", 1234),
    "Black Lotus": ("25000.00", 5678),
    "War Room": ("4.00", 4321),
    "Rogue's Passage": ("0.75", 9999),
    "Mjölnir, Hammer of Thor": ("3.25", 8888),
    "Séance": ("0.50", None),
}


@pytest.fixture
def scryfall(http):
    """Stubs the batched cards/collection lookup from the PRICES table."""
    from conftest import FakeResponse

    def handler(method, url, kwargs):
        identifiers = (kwargs.get("json") or {}).get("identifiers", [])
        data = []
        for identifier in identifiers:
            name = identifier["name"]
            if name not in PRICES:
                continue
            price, tcg_id = PRICES[name]
            data.append({
                "name": name,
                "prices": {"usd": price},
                "tcgplayer_id": tcg_id,
                "cmc": 1.0,
            })
        return FakeResponse({"data": data})

    http.add(SCRYFALL_COLLECTION, handler, method="POST")
    return http


@pytest.fixture
def no_clipboard(monkeypatch, server):
    """Never touches the real system clipboard."""
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)

        class Proc:
            returncode = 1  # "no clipboard on this box"

        return Proc()

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    return calls


@pytest.fixture
def working_clipboard(monkeypatch, server):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["text"] = kwargs.get("input", b"").decode("utf-8")

        class Proc:
            returncode = 0

        return Proc()

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    return captured


def plan(server, tmp_path, **kwargs):
    kwargs.setdefault("out_dir", str(tmp_path))
    return server.purchase_plan(**kwargs)


# ==========================================================================
# The three-way split
# ==========================================================================
@pytest.fixture
def split_setup(server, helpers):
    server.deck_save("Nelly", helpers.cards(("Rogue's Passage", 1), ("War Room", 1)),
                     assembled=True)
    server.deck_save("Plan", helpers.cards(("Rogue's Passage", 1), ("War Room", 1),
                                           ("Sol Ring", 1), ("Black Lotus", 1)))
    helpers.put_collection([("Rogue's Passage", 1), ("War Room", 1)])
    helpers.put_collection([("Rogue's Passage", 1), ("Sol Ring", 1)], "friend_chad")


def test_the_gap_splits_into_friend_and_buy(split_setup, server, tmp_path, no_clipboard,
                                            offline):
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad",
                  include_prices=False)
    from_friend = {c["name"]: c["qty"] for c in result["from_friend"]}
    to_buy = {c["name"]: c["qty"] for c in result["to_buy"]}

    assert from_friend == {"Rogue's Passage": 1, "Sol Ring": 1}
    assert to_buy == {"War Room": 1, "Black Lotus": 1}


def test_committed_cards_are_named_alongside_the_split(split_setup, server, tmp_path,
                                                       no_clipboard, offline):
    """REGRESSION 2faef17 on the plan path."""
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad",
                  include_prices=False)
    assert {c["name"] for c in result["committed_elsewhere"]} == {"Rogue's Passage", "War Room"}
    assert result["accounted_for_assembled"] is True


def test_a_friends_collection_is_not_reduced_by_my_assembled_decks(server, helpers,
                                                                   tmp_path, no_clipboard,
                                                                   offline):
    server.deck_save("Nelly", helpers.cards(("Rogue's Passage", 1)), assembled=True)
    server.deck_save("Plan", helpers.cards(("Rogue's Passage", 1)))
    helpers.put_collection([("Rogue's Passage", 1)], "friend_chad")

    result = plan(server, tmp_path, deck_name="Plan", my_collection="friend_chad",
                  include_prices=False)
    assert result["accounted_for_assembled"] is False
    assert result["to_buy"] == []


# ==========================================================================
# The friend CSV -- regression 1d328b6
# ==========================================================================
def test_the_friend_half_is_written_as_a_csv(split_setup, server, tmp_path, scryfall,
                                             no_clipboard):
    """REGRESSION 1d328b6: a friend needs a file, not a paste blob."""
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad")

    path = result["friend_csv_path"]
    assert path is not None
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    assert [r["Name"] for r in rows] == ["Rogue's Passage", "Sol Ring"]
    assert [r["Count"] for r in rows] == ["1", "1"]
    assert [r["Market Price USD"] for r in rows] == ["0.75", "1.50"]


def test_the_friend_csv_lands_in_out_dir_and_names_deck_and_friend(split_setup, server,
                                                                   tmp_path, scryfall,
                                                                   no_clipboard):
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad")
    name = result["friend_csv_path"].rsplit("/", 1)[-1]
    assert result["friend_csv_path"].startswith(str(tmp_path))
    assert name.startswith("friend_chad_wants_Plan_")
    assert name.endswith(".csv")


def test_both_halves_are_priced(split_setup, server, tmp_path, scryfall, no_clipboard):
    """REGRESSION 1d328b6: from_friend was left unpriced."""
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad")

    assert all("price_usd" in c for c in result["from_friend"]), result["from_friend"]
    assert all("price_usd" in c for c in result["to_buy"]), result["to_buy"]
    assert {c["name"]: c["price_usd"] for c in result["from_friend"]} == {
        "Rogue's Passage": 0.75,
        "Sol Ring": 1.50,
    }


def test_the_estimated_total_covers_only_what_must_be_bought(split_setup, server, tmp_path,
                                                             scryfall, no_clipboard):
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad")
    assert result["estimated_total_usd"] == 25004.00  # Black Lotus + War Room


def test_one_batched_lookup_covers_both_halves(split_setup, server, tmp_path, scryfall,
                                               no_clipboard):
    plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad")
    posts = [a for a in scryfall.attempts if SCRYFALL_COLLECTION in a["url"]]
    assert len(posts) == 1
    asked = {i["name"] for i in posts[0]["json"]["identifiers"]}
    assert asked == {"War Room", "Black Lotus", "Rogue's Passage", "Sol Ring"}


def test_write_friend_csv_false_writes_nothing(split_setup, server, tmp_path, scryfall,
                                               no_clipboard):
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad",
                  write_friend_csv=False)
    assert result["friend_csv_path"] is None
    assert list(tmp_path.glob("*.csv")) == []


def test_nothing_to_ask_for_means_no_csv(server, helpers, tmp_path, no_clipboard, offline):
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)))
    helpers.put_collection([("Sol Ring", 1)])
    result = plan(server, tmp_path, deck_name="Plan", include_prices=False)
    assert result["friend_csv_path"] is None


def test_no_friend_collection_means_everything_is_to_buy(server, helpers, tmp_path,
                                                         no_clipboard, offline):
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1), ("Black Lotus", 1)))
    result = plan(server, tmp_path, deck_name="Plan", include_prices=False)
    assert result["from_friend"] == []
    assert {c["name"] for c in result["to_buy"]} == {"Sol Ring", "Black Lotus"}


# ==========================================================================
# The clipboard half -- regression 1d328b6
# ==========================================================================
def test_the_buy_half_goes_to_the_clipboard(split_setup, server, tmp_path, scryfall,
                                            working_clipboard):
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad")
    assert result["clipboard_copied"] is True
    assert working_clipboard["text"] == result["tcgplayer_paste"]
    assert set(working_clipboard["text"].splitlines()) == {"1 War Room", "1 Black Lotus"}


def test_a_failed_clipboard_is_reported_not_raised(split_setup, server, tmp_path, scryfall,
                                                   no_clipboard):
    """Best-effort by design: a headless box still gets a usable plan."""
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad")
    assert result["clipboard_copied"] is False
    assert result["tcgplayer_paste"], "the paste text must be returned either way"


def test_the_clipboard_can_be_left_alone(split_setup, server, tmp_path, scryfall,
                                         working_clipboard):
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad",
                  copy_tcgplayer_to_clipboard=False)
    assert result["clipboard_copied"] is False
    assert working_clipboard == {}, "no clipboard command should have run"
    assert result["tcgplayer_paste"]


def test_the_paste_is_in_mass_entry_format(server, helpers, tmp_path, no_clipboard, offline):
    server.deck_save("Plan", helpers.cards(("Sol Ring", 2)))
    result = plan(server, tmp_path, deck_name="Plan", include_prices=False)
    assert result["tcgplayer_paste"] == "2 Sol Ring"
    assert result["tcgplayer_url"] == server.TCGPLAYER_MASS_ENTRY_URL


# ==========================================================================
# The product-id link -- regression 5f035b7
# ==========================================================================
def test_the_share_url_prefills_by_product_id(server, helpers, tmp_path, scryfall,
                                              no_clipboard):
    """REGRESSION 5f035b7: a fallback for when the name paste is rejected."""
    server.deck_save("Plan", helpers.cards(("Sol Ring", 4), ("Black Lotus", 1)))
    result = plan(server, tmp_path, deck_name="Plan")

    url = result["tcgplayer_share_url"]
    assert url.startswith(server.TCGPLAYER_MASS_ENTRY_URL + "&c=")
    assert "4-1234" in url and "1-5678" in url
    assert "%7C%7C" in url, "the || separator must be percent-encoded"
    assert result["tcgplayer_share_omitted"] == []


def test_cards_without_a_product_id_are_named_as_omitted(server, helpers, tmp_path,
                                                         scryfall, no_clipboard):
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1), ("Séance", 1)))
    result = plan(server, tmp_path, deck_name="Plan")
    assert result["tcgplayer_share_omitted"] == ["Séance"]
    assert "1-1234" in result["tcgplayer_share_url"]


def test_no_product_ids_at_all_means_no_link(server, helpers, tmp_path, scryfall,
                                             no_clipboard):
    server.deck_save("Plan", helpers.cards(("Séance", 1)))
    result = plan(server, tmp_path, deck_name="Plan")
    assert result["tcgplayer_share_url"] is None
    assert result["tcgplayer_share_omitted"] == ["Séance"]


def test_no_prices_means_no_share_url(server, helpers, tmp_path, no_clipboard, offline):
    """Product ids only come back with the priced lookup."""
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)))
    result = plan(server, tmp_path, deck_name="Plan", include_prices=False)
    assert result["tcgplayer_share_url"] is None
    assert offline.attempts == []


# ==========================================================================
# Non-ASCII names -- regression 5f035b7
# ==========================================================================
def test_non_ascii_names_are_flagged(server, helpers, tmp_path, scryfall, no_clipboard):
    """REGRESSION 5f035b7: Mass Entry can fail to match an accented name."""
    server.deck_save("Plan", helpers.cards(("Mjölnir, Hammer of Thor", 1),
                                           ("Sol Ring", 1)))
    result = plan(server, tmp_path, deck_name="Plan")
    assert result["non_ascii_names"] == ["Mjölnir, Hammer of Thor"]


def test_an_all_ascii_plan_flags_nothing(split_setup, server, tmp_path, scryfall,
                                         no_clipboard):
    assert plan(server, tmp_path, deck_name="Plan",
                friend_collection="friend_chad")["non_ascii_names"] == []


def test_non_ascii_covers_only_the_buy_half(server, helpers, tmp_path, scryfall,
                                            no_clipboard):
    """The friend list is not pasted into Mass Entry, so it is not flagged."""
    server.deck_save("Plan", helpers.cards(("Mjölnir, Hammer of Thor", 1)))
    helpers.put_collection([("Mjölnir, Hammer of Thor", 1)], "friend_chad")
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad")
    assert result["to_buy"] == []
    assert result["non_ascii_names"] == []


# ==========================================================================
# include_sideboard -- regression 113f413
# ==========================================================================
def test_plan_excludes_the_sideboard_by_default(server, helpers, tmp_path, no_clipboard,
                                                offline):
    """REGRESSION 113f413: Moxfield's Commander sideboard is a maybeboard."""
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)),
                     sideboard=helpers.cards(("Black Lotus", 1)))
    result = plan(server, tmp_path, deck_name="Plan", include_prices=False)
    assert {c["name"] for c in result["to_buy"]} == {"Sol Ring"}


def test_plan_include_sideboard_true_adds_it(server, helpers, tmp_path, no_clipboard,
                                             offline):
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)),
                     sideboard=helpers.cards(("Black Lotus", 1)))
    result = plan(server, tmp_path, deck_name="Plan", include_prices=False,
                  include_sideboard=True)
    assert {c["name"] for c in result["to_buy"]} == {"Sol Ring", "Black Lotus"}


def test_the_sideboard_default_matches_purchase_list(server, helpers, tmp_path,
                                                     no_clipboard, offline):
    import inspect

    for tool in (server.purchase_list, server.purchase_plan):
        assert inspect.signature(tool).parameters["include_sideboard"].default is False


# ==========================================================================
# Shape
# ==========================================================================
def test_to_buy_sorted_by_quantity_and_from_friend_by_name(server, helpers, tmp_path,
                                                           no_clipboard, offline):
    server.deck_save("Plan", helpers.cards(("A Card", 1), ("B Card", 4), ("C Card", 2),
                                           ("Z Card", 1), ("M Card", 1)))
    helpers.put_collection([("Z Card", 1), ("M Card", 1)], "friend_chad")
    result = plan(server, tmp_path, deck_name="Plan", friend_collection="friend_chad",
                  include_prices=False)

    assert [c["qty"] for c in result["to_buy"]] == [4, 2, 1]
    assert [c["name"] for c in result["from_friend"]] == ["M Card", "Z Card"]


def test_format_tcgplayer_mass_entry(server):
    assert server.format_tcgplayer_mass_entry(
        [{"name": "Sol Ring", "qty": 2}, {"name": "Ponder", "qty": 1}]
    ) == "2 Sol Ring\n1 Ponder"


def test_a_scryfall_outage_currently_sinks_a_priced_plan(server, helpers, tmp_path,
                                                          offline, no_clipboard):
    """CHARACTERISATION, not an endorsement.

    _scryfall_collection has no `except requests.RequestException`, unlike
    cache.get_card_cached on the web side (f715990). So with Scryfall
    unreachable, a priced purchase_plan/purchase_list raises and the caller
    gets nothing -- not even the unpriced split, which is fully computed by
    that point and would still be useful.

    This test pins the behaviour so a fix is a deliberate, visible change
    rather than a surprise. include_prices=False is the working offline path.
    """
    import requests

    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)))
    with pytest.raises(requests.RequestException):
        plan(server, tmp_path, deck_name="Plan", include_prices=True)

    result = plan(server, tmp_path, deck_name="Plan", include_prices=False)
    assert [c["name"] for c in result["to_buy"]] == ["Sol Ring"]


def test_purchase_list_priced_also_raises_when_scryfall_is_down(server, helpers, offline):
    """The same gap on the purchase_list path."""
    import requests

    server.deck_save("Plan", helpers.cards(("Sol Ring", 1)))
    with pytest.raises(requests.RequestException):
        server.purchase_list("Plan", include_prices=True)


def test_a_card_scryfall_does_not_know_is_priced_as_none(server, helpers, tmp_path,
                                                          scryfall, no_clipboard):
    """A missing price must not be read as free."""
    server.deck_save("Plan", helpers.cards(("Sol Ring", 1), ("Not A Real Card", 3)))
    result = plan(server, tmp_path, deck_name="Plan")
    by_name = {c["name"]: c for c in result["to_buy"]}
    assert by_name["Not A Real Card"]["price_usd"] is None
    assert result["estimated_total_usd"] == 1.50, "unpriced cards contribute nothing"

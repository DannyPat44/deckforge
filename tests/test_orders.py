"""
Order tracking: TCGplayer orders in, arrivals read off the collection.

The fixture is an order-history page in the layout text extraction gives
(fields space-separated), with placeholder names and addresses. It carries
the cases that broke the first hand-written parser: a TCGplayer Direct order
whose items each name their own seller, a printing suffix
("(Borderless)"), an unaccented name Moxfield spells with an accent
("Gloin" / "Glóin"), a price over $1,000, and one card (Counterspell) in
two orders.

Nothing here reaches TCGplayer or Moxfield: every tool call passes
refresh_collection=False, or runs under the offline stub to prove a failed
pull degrades rather than raises.
"""


import pytest
from conftest import FIXTURES

from deckforge_shared import orders as order_store

PAGE = (FIXTURES / "tcgplayer_order_history.txt").read_text()


def by_number(orders):
    return {o["number"]: o for o in orders}


# ==========================================================================
# Parsing
# ==========================================================================
def test_every_order_and_item_is_read():
    parsed = order_store.parse_order_history(PAGE)
    orders = by_number(parsed["orders"])

    assert parsed["warnings"] == []
    assert list(orders) == [
        "04D47C30-9D922D-FA73F", "089C84E2-5D7D6C-8735E", "260922-E137", "65230068-577510-1BEE5",
    ]
    first = orders["04D47C30-9D922D-FA73F"]
    assert first["seller"] == "Game Underground"
    assert first["date"] == "2026-09-22"
    assert first["eta"] == "October 07, 2026"
    assert first["tracking"] == "9300111043900387011034"
    assert first["total"] == 32.46
    assert [(i["name"], i["qty"]) for i in first["items"]] == [
        ("Cavern-Hoard Dragon", 1), ("Counterspell", 2), ("Hellkite Charger", 1),
    ]
    assert first["items"][0]["condition"] == "Lightly Played"
    assert orders["089C84E2-5D7D6C-8735E"]["tracking"] is None


def test_a_direct_order_keeps_each_items_own_seller():
    direct = by_number(order_store.parse_order_history(PAGE)["orders"])["260922-E137"]
    assert direct["direct"] is True
    assert direct["seller"] == "TCGplayer Direct"
    assert [i["sold_by"] for i in direct["items"]] == ["WFGamingCo", "Lore Alley", "Frost Giant Games"]
    assert direct["items"][2]["price"] == 1023.39
    assert direct["total"] == 1030.93


def test_a_tab_separated_copy_reads_the_same():
    """A browser's innerText puts tabs between table cells and extra blank
    lines between blocks; the page is the same page."""
    tabbed = (PAGE.replace("Condition: Near Mint $", "Condition: Near Mint\t$")
                  .replace("Played $", "Played\t$")
                  .replace("ITEMS DETAILS PRICE QUANTITY", "ITEMS\tDETAILS\tPRICE\tQUANTITY")
                  .replace("Quantity: ", "Quantity:\t")
                  .replace("\nRarity", "\n\tRarity")
                  .replace("\n\n", "\n\n\n"))
    tabbed = "\n".join(
        line[:-2] + "\t" + line[-1] if line.startswith("Condition:") else line
        for line in tabbed.splitlines()
    )
    assert order_store.parse_order_history(tabbed) == order_store.parse_order_history(PAGE)


def test_an_order_whose_items_did_not_all_parse_is_flagged():
    broken = PAGE.replace("Quantity: 1\nSubtotal: $6.25", "Quantity: 2\nSubtotal: $6.25")
    warnings = order_store.parse_order_history(broken)["warnings"]
    assert len(warnings) == 1 and "089C84E2-5D7D6C-8735E" in warnings[0]


def test_pages_pasted_twice_are_read_once():
    assert len(order_store.parse_order_history(PAGE + "\n" + PAGE)["orders"]) == 4


def test_ordered_names_match_collection_names():
    key = order_store.order_card_key
    assert key("Dragon-Cursed Halls (Borderless)") == key("Dragon-Cursed Halls")
    assert key("Thorin, Company's Leader (Extended Art)") == key("Thorin, Company's Leader")
    assert key("Gloin, Dwarf Emissary") == key("Glóin, Dwarf Emissary")
    assert key("Treasure Map") == key("Treasure Map // Treasure Cove")
    assert key("Orb of the Emissary - Alhammarret's Archive") == key("Alhammarret's Archive")


# ==========================================================================
# Arrival accounting
# ==========================================================================
def batch_with(baseline, orders=None):
    return {
        "batch": "b",
        "baseline": order_store.collection_counts([{"name": n, "qty": q} for n, q in baseline]),
        "orders": orders if orders is not None else order_store.parse_order_history(PAGE)["orders"],
    }


def counts(pairs):
    return order_store.collection_counts([{"name": n, "qty": q} for n, q in pairs])


def test_owning_a_copy_before_the_order_is_not_an_arrival():
    """The reason a batch keeps a baseline at all."""
    batch = batch_with([("Pirate's Pillage", 1), ("Treasure Map", 1)])
    status = order_store.batch_status(batch, counts([("Pirate's Pillage", 1), ("Treasure Map", 1)]))
    talon = by_number(status["orders"])["65230068-577510-1BEE5"]
    assert talon["state"] == order_store.OUTSTANDING


def test_states_follow_what_was_gained():
    batch = batch_with([])
    status = order_store.batch_status(batch, counts([
        ("Pirate's Pillage", 1), ("Treasure Map // Treasure Cove", 1),   # Talon: all of it
        ("Glóin, Dwarf Emissary", 1),                                      # Direct: 1 of 3
        ("Dragon-Cursed Halls", 1),                                        # Crimson: all
    ]))
    states = {n: o["state"] for n, o in by_number(status["orders"]).items()}
    assert states == {
        "04D47C30-9D922D-FA73F": order_store.OUTSTANDING,
        "089C84E2-5D7D6C-8735E": order_store.ARRIVED,
        "260922-E137": order_store.PARTIAL,
        "65230068-577510-1BEE5": order_store.ARRIVED,
    }
    direct = by_number(status["orders"])["260922-E137"]
    assert direct["missing"] == [{"name": "Counterspell", "qty": 1}, {"name": "Mox Diamond", "qty": 1}]


def test_one_gained_copy_is_never_counted_toward_two_orders():
    batch = batch_with([])
    status = order_store.batch_status(batch, counts([("Counterspell", 2)]))
    received = sum(r["qty"] for o in status["orders"] for r in o["received"] if r["name"] == "Counterspell")
    assert received == 2
    assert status["shared_cards"] == ["Counterspell"]


def test_gains_outside_any_order_and_losses_are_reported():
    batch = batch_with([("Otawara, Soaring City", 1)])
    status = order_store.batch_status(batch, counts([("Rhystic Study", 1)]))
    assert status["unmatched_gains"] == [{"key": "rhystic study", "qty": 1}]
    assert status["fewer_than_baseline"] == [{"key": "otawara, soaring city", "qty": 1}]


# ==========================================================================
# Tools
# ==========================================================================
def test_import_snapshots_the_collection_and_names_the_batch_by_date(server, helpers):
    helpers.put_collection([("Treasure Map", 1)])
    result = server.order_import_tcgplayer(text=PAGE, refresh_collection=False)

    assert result["batch"] == "2026-09-21"   # the earliest order on the page
    assert result["created"] is True
    assert result["orders_added"] == 4
    assert result["cards_added"] == 10
    assert result["added_with_tracking"] == 2
    stored = order_store.load_batch("2026-09-21")
    assert stored["baseline"] == {"treasure map": 1}


def test_reimporting_adds_orders_and_keeps_the_baseline(server, helpers, tmp_path):
    first_page, _, rest = PAGE.partition("ORDER DATE\nSeptember 21")
    helpers.put_collection([])
    server.order_import_tcgplayer(text=first_page, batch_name="sept", refresh_collection=False)

    helpers.put_collection([("Treasure Map", 1)])   # an arrival logged in between
    path = tmp_path / "page.txt"
    path.write_text(PAGE)
    result = server.order_import_tcgplayer(text_path=str(path), batch_name="sept", refresh_collection=False)

    assert result["created"] is False
    assert (result["orders_added"], result["orders_already_recorded"]) == (1, 3)
    assert order_store.load_batch("sept")["baseline"] == {}


def test_an_older_collection_can_stand_in_as_the_baseline(server, helpers):
    helpers.put_collection([("Treasure Map", 1)])
    helpers.put_collection([], "before_logging")
    server.order_import_tcgplayer(text=PAGE, baseline_collection="before_logging", refresh_collection=False)

    report = server.order_status(refresh_collection=False)["batches"][0]
    assert report["cards_received"] == 1


def test_status_names_what_arrived_since_the_last_check(server, helpers):
    helpers.put_collection([])
    server.order_import_tcgplayer(text=PAGE, refresh_collection=False)

    helpers.put_collection([("Dragon-Cursed Halls", 1)])
    first = server.order_status(refresh_collection=False)["batches"][0]
    assert [o["seller"] for o in first["newly_arrived"]] == ["Crimson Beherit"]

    helpers.put_collection([("Dragon-Cursed Halls", 1), ("Treasure Map", 1), ("Pirate's Pillage", 1)])
    second = server.order_status(refresh_collection=False)["batches"][0]
    assert [o["seller"] for o in second["newly_arrived"]] == ["TalonTCG"]
    assert second["arrived"] == 2 and second["outstanding"] == 2
    # Waiting orders come biggest first: that is the one worth chasing.
    assert second["waiting"][0]["number"] == "260922-E137"


def test_status_says_when_the_collection_could_not_be_pulled(server, helpers, store, offline):
    helpers.put_collection([])
    server.order_import_tcgplayer(text=PAGE, refresh_collection=False)

    store.LINKS_PATH.unlink(missing_ok=True)
    unlinked = server.order_status()
    assert unlinked["collection_refresh"]["refreshed"] is False
    assert "no Moxfield link" in unlinked["collection_refresh"]["reason"]

    store.set_collection_source("default", "https://moxfield.com/collection/abc", moxfield_id="abc")
    down = server.order_status()
    assert down["collection_refresh"]["refreshed"] is False
    assert "Moxfield pull failed" in down["collection_refresh"]["reason"]
    assert down["batches"][0]["orders"] == 4


def test_list_and_delete(server, helpers):
    helpers.put_collection([])
    server.order_import_tcgplayer(text=PAGE, refresh_collection=False)
    assert [(b["batch"], b["orders"], b["cards"]) for b in server.order_list()] == [("2026-09-21", 4, 10)]
    assert server.order_delete("2026-09-21") == {"deleted": "2026-09-21"}
    assert server.order_list() == []
    assert "error" in server.order_delete("2026-09-21")


# ==========================================================================
# purchase_plan: never buy a card that is already in the mail
# ==========================================================================
@pytest.fixture
def ordered_plan(server, helpers):
    server.deck_save("Plan", helpers.cards(("Treasure Map", 1), ("Mox Diamond", 1), ("Sol Ring", 1)))
    helpers.put_collection([])
    helpers.put_collection([("Mox Diamond", 1)], "friend_chad")
    server.order_import_tcgplayer(text=PAGE, refresh_collection=False)


def plan(server, tmp_path, **kwargs):
    return server.purchase_plan(
        deck_name="Plan", include_prices=False, copy_tcgplayer_to_clipboard=False,
        out_dir=str(tmp_path), **kwargs,
    )


def test_ordered_cards_are_on_order_not_to_buy(ordered_plan, server, tmp_path):
    result = plan(server, tmp_path, friend_collection="friend_chad")
    assert {c["name"] for c in result["on_order"]} == {"Treasure Map", "Mox Diamond"}
    mox = next(c for c in result["on_order"] if c["name"] == "Mox Diamond")
    assert mox["orders"] == [{"seller": "TCGplayer Direct", "number": "260922-E137"}]
    # Ordered comes before the friend: nobody should be asked for a card that is in the mail.
    assert result["from_friend"] == []
    assert [c["name"] for c in result["to_buy"]] == ["Sol Ring"]
    assert result["accounted_for_orders"] is True


def test_an_arrived_card_is_simply_owned(ordered_plan, server, helpers, tmp_path):
    helpers.put_collection([("Treasure Map", 1)])
    result = plan(server, tmp_path)
    assert [c["name"] for c in result["on_order"]] == ["Mox Diamond"]
    assert "Treasure Map" not in {c["name"] for c in result["to_buy"]}


def test_orders_can_be_left_out_of_the_plan(ordered_plan, server, tmp_path):
    result = plan(server, tmp_path, account_for_orders=False)
    assert result["on_order"] == []
    assert {c["name"] for c in result["to_buy"]} == {"Treasure Map", "Mox Diamond", "Sol Ring"}


def test_orders_do_not_fill_someone_elses_plan(ordered_plan, server, tmp_path):
    result = plan(server, tmp_path, my_collection="friend_chad")
    assert result["accounted_for_orders"] is False
    assert result["on_order"] == []

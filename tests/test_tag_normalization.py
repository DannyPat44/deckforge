"""Tags are stored lowercase, trimmed and de-duplicated, whichever writer saved the deck."""


def test_raw_save_lowercases_trims_and_dedupes_tags(store, helpers):
    store._save_deck_raw(
        "D",
        {
            "name": "D",
            "main": [{"name": "Opt", "qty": 1, "tags": ["Generator", " generator ", "Cantrip", "  "]}],
            "side": [{"name": "Spell Pierce", "qty": 1, "tags": ["Owned-Swap"]}],
        },
    )

    deck = helpers.read_deck("D")
    assert deck["main"][0]["tags"] == ["generator", "cantrip"]
    assert deck["side"][0]["tags"] == ["owned-swap"]


def test_mcp_deck_save_stores_lowercase_tags(server, helpers):
    server.deck_save("D", [{"name": "Opt", "qty": 1, "tags": ["WinCon", "Payoff"]}])

    assert helpers.read_deck("D")["main"][0]["tags"] == ["wincon", "payoff"]


def test_cards_without_tags_are_left_alone(store, helpers):
    store._save_deck_raw("D", {"name": "D", "main": [{"name": "Island", "qty": 30}], "side": []})

    assert "tags" not in helpers.read_deck("D")["main"][0]

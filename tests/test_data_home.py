"""
DECKFORGE_HOME moves the deck data (to a synced folder, say) while the
caches stay on the machine. Checked in a fresh interpreter, because storage
resolves its folders at import time.
"""

import json
import os
import subprocess
import sys

from conftest import REPO_ROOT

PROBE = (
    "import json, sys; sys.path.insert(0, sys.argv[1]);"
    "from deckforge_shared import storage, orders, wishlist, game_changers;"
    "print(json.dumps({k: str(v) for k, v in {"
    "'data': storage.DATA_DIR, 'decks': storage.DECKS_DIR, 'history': storage.HISTORY_DIR,"
    "'orders': orders.ORDERS_DIR, 'wishlists': wishlist.WISHLISTS_DIR,"
    "'cache': storage.CACHE_DIR, 'game_changers': game_changers.LIST_PATH}.items()}))"
)


def probe(tmp_path, data_home=None):
    env = {k: v for k, v in os.environ.items() if k != "DECKFORGE_HOME"}
    env["HOME"] = str(tmp_path / "home")
    if data_home is not None:
        env["DECKFORGE_HOME"] = data_home
    out = subprocess.run([sys.executable, "-c", PROBE, str(REPO_ROOT)], env=env,
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_without_it_everything_is_in_dot_deckforge(tmp_path):
    paths = probe(tmp_path)
    home = str(tmp_path / "home" / ".deckforge")
    assert paths["data"] == home and paths["cache"] == home


def test_it_moves_the_data_but_not_the_caches(tmp_path):
    synced = tmp_path / "Dropbox" / "DeckForge"
    paths = probe(tmp_path, str(synced))
    for key in ("data", "decks", "history", "orders", "wishlists"):
        assert paths[key].startswith(str(synced)), key
    local = str(tmp_path / "home" / ".deckforge")
    assert paths["cache"] == local
    assert paths["game_changers"].startswith(local)
    assert (synced / "decks").is_dir(), "the data folder is created on first use"


def test_a_tilde_path_is_expanded(tmp_path):
    paths = probe(tmp_path, "~/Sync/DeckForge")
    assert paths["data"] == str(tmp_path / "home" / "Sync" / "DeckForge")


def test_an_empty_value_means_the_default(tmp_path):
    assert probe(tmp_path, "")["data"] == str(tmp_path / "home" / ".deckforge")

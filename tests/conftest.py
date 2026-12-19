"""
Shared test harness for DeckForge.

Two things have to be true of every test in this suite, and both are set up
here rather than left to each test to remember:

1. NOTHING MAY TOUCH THE REAL DECK BOX. deckforge_shared.storage resolves
   ~/.deckforge at IMPORT time and mkdir()s it, so redirecting HOME after
   the import is too late. This module redirects HOME before importing
   anything from the project, then hard-asserts that the storage module's
   DECKS_DIR/COLLECTIONS_DIR landed inside the throwaway HOME and nowhere
   near the real one. If that assert ever fails, collection dies here and no
   test runs.

2. NO TEST MAY REACH THE NETWORK. Scryfall and Moxfield are both stubbed.
   The guard patches requests.sessions.Session.request -- the single choke
   point every requests call funnels through, including the module-level
   requests.get/post helpers and any requests.Session() a caller builds --
   so an unstubbed call raises ConnectionError exactly as it would on a box
   with the network unplugged. That is deliberate: production code catches
   requests.RequestException to degrade gracefully, and a guard that raised
   something else would hide whether that degradation actually works.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest
import requests

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"

# The real home, captured before we clobber it, so the guard below can assert
# we are pointed somewhere else entirely.
REAL_HOME = Path(os.path.expanduser("~")).resolve()
REAL_DATA_DIR = REAL_HOME / ".deckforge"

ISOLATED_HOME = Path(tempfile.mkdtemp(prefix="deckforge-tests-home-")).resolve()
os.environ["HOME"] = str(ISOLATED_HOME)
os.environ.pop("USERPROFILE", None)  # Windows' spelling of the same thing
# A machine set up to keep its decks in a synced folder would otherwise send
# every test's writes straight into the real, synced deck box.
os.environ.pop("DECKFORGE_HOME", None)

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "deckforge_web" / "backend"))

# Imported only AFTER HOME points at the throwaway directory.
from deckforge_shared import storage  # noqa: E402

# --- the guard rail -------------------------------------------------------
# Deliberately a bare assert at import time: if the redirect did not take,
# the next line of any test would write into the real deck box.
assert str(storage.DECKS_DIR).startswith(str(ISOLATED_HOME)), (
    f"REFUSING TO RUN: DECKS_DIR={storage.DECKS_DIR} is outside {ISOLATED_HOME}"
)
assert str(storage.COLLECTIONS_DIR).startswith(str(ISOLATED_HOME)), (
    f"REFUSING TO RUN: COLLECTIONS_DIR={storage.COLLECTIONS_DIR} is outside {ISOLATED_HOME}"
)
assert str(REAL_DATA_DIR) not in str(storage.DATA_DIR), (
    f"REFUSING TO RUN: DATA_DIR={storage.DATA_DIR} points at the real deck box"
)


def pytest_report_header(config):
    return [
        f"deckforge: isolated HOME = {ISOLATED_HOME}",
        f"deckforge: DECKS_DIR     = {storage.DECKS_DIR}",
        "deckforge: network        = blocked (requests.Session.request stubbed)",
    ]


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(ISOLATED_HOME, ignore_errors=True)


# ==========================================================================
# No-network guard
# ==========================================================================
class UnexpectedNetworkCall(requests.exceptions.ConnectionError):
    """Raised when a test reaches for a URL no stub was installed for.

    Subclassing ConnectionError is the point: the codebase's own
    `except requests.RequestException` paths then see exactly what they would
    see with the network unplugged, so a test can tell the difference between
    "degrades gracefully offline" and "never called out in the first place".
    """


class FakeResponse:
    """The slice of requests.Response the project actually reads."""

    def __init__(self, payload=None, status_code=200, text=None):
        self._payload = payload
        self.status_code = status_code
        self.text = text if text is not None else json.dumps(payload)
        self.content = self.text.encode("utf-8")
        self.headers = {"Content-Type": "application/json"}

    @property
    def ok(self):
        return self.status_code < 400

    def raise_for_status(self):
        if not self.ok:
            raise requests.exceptions.HTTPError(f"{self.status_code} error", response=self)

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON body")
        return self._payload


class HTTPStub:
    """Routes stubbed HTTP by substring match, and records every attempt.

    Routes are matched in registration order, so a later, narrower route has
    to be registered first. A request matching nothing raises, which is how a
    test that silently started hitting the real API gets caught.
    """

    def __init__(self):
        self.routes = []
        self.attempts = []

    def add(self, url_contains, handler, method=None):
        """handler(method, url, kwargs) -> FakeResponse."""
        self.routes.append((url_contains, method, handler))
        return self

    def json(self, url_contains, payload, status_code=200, method=None):
        return self.add(
            url_contains,
            lambda m, u, kw: FakeResponse(payload, status_code=status_code),
            method=method,
        )

    def dispatch(self, method, url, **kwargs):
        self.attempts.append({"method": method, "url": url, "params": kwargs.get("params"),
                              "json": kwargs.get("json")})
        for needle, want_method, handler in self.routes:
            if needle in url and (want_method is None or want_method == method.upper()):
                return handler(method, url, kwargs)
        raise UnexpectedNetworkCall(
            f"No stub for {method} {url}. Tests must not touch the network."
        )

    def urls(self):
        return [a["url"] for a in self.attempts]


_ACTIVE_STUB = HTTPStub()  # default: everything raises


def _install_network_guard():
    """Patches the one method every requests call funnels through.

    requests.get/post build a Session and call Session.request; Session.get
    calls self.request. Patching here therefore covers module-level helpers,
    hand-built Sessions (moxfield_fetch_collection uses one) and any adapter
    below it, with no way around it short of a test importing a different
    HTTP library -- which nothing in this project does.
    """
    original = requests.sessions.Session.request

    def guarded(self, method, url, *args, **kwargs):
        return _ACTIVE_STUB.dispatch(method, url, **kwargs)

    requests.sessions.Session.request = guarded
    return original


_ORIGINAL_SESSION_REQUEST = _install_network_guard()


@pytest.fixture
def http():
    """A fresh HTTP stub for one test. Unrouted URLs raise ConnectionError."""
    global _ACTIVE_STUB
    previous = _ACTIVE_STUB
    _ACTIVE_STUB = HTTPStub()
    try:
        yield _ACTIVE_STUB
    finally:
        _ACTIVE_STUB = previous


@pytest.fixture
def offline():
    """An explicitly empty stub: every call fails, as with no network at all."""
    global _ACTIVE_STUB
    previous = _ACTIVE_STUB
    _ACTIVE_STUB = HTTPStub()
    try:
        yield _ACTIVE_STUB
    finally:
        _ACTIVE_STUB = previous


# ==========================================================================
# Store isolation between tests
# ==========================================================================
@pytest.fixture(autouse=True)
def clean_store():
    """Empties the throwaway deck box before each test.

    Re-asserts the guard rail every time rather than trusting the import-time
    check to still hold: a test that monkeypatched storage paths and failed to
    undo it must not be allowed to unlink files in the real deck box.
    """
    assert str(storage.DECKS_DIR).startswith(str(ISOLATED_HOME)), storage.DECKS_DIR
    assert str(storage.COLLECTIONS_DIR).startswith(str(ISOLATED_HOME)), storage.COLLECTIONS_DIR
    orders_dir = storage.DATA_DIR / "orders"
    assert str(orders_dir).startswith(str(ISOLATED_HOME)), orders_dir
    for directory in (storage.DECKS_DIR, storage.COLLECTIONS_DIR, orders_dir):
        directory.mkdir(parents=True, exist_ok=True)
        for path in directory.glob("*.json"):
            path.unlink()
    # Version history is a tree of per-deck directories, not flat files.
    assert str(storage.HISTORY_DIR).startswith(str(ISOLATED_HOME)), storage.HISTORY_DIR
    shutil.rmtree(storage.HISTORY_DIR, ignore_errors=True)
    yield


# ==========================================================================
# Project modules
# ==========================================================================
@pytest.fixture(scope="session")
def server():
    """The MCP server module.

    FastMCP's @mcp.tool() returns the undecorated function (verified against
    mcp 1.28), so every tool is callable straight off the module with no
    unwrapping.

    The project keeps two venvs -- deckforge_mcp/venv has `mcp`, and
    deckforge_web/backend/venv has `fastapi`. Rather than demand one venv with
    both, tests needing a module the current interpreter lacks skip. `make
    test` runs the suite under both, so everything is covered.
    """
    pytest.importorskip("mcp", reason="MCP tests need deckforge_mcp/venv")
    from deckforge_mcp import server as module

    return module


@pytest.fixture(scope="session")
def store():
    return storage


# ==========================================================================
# Fixture data
# ==========================================================================
def load_fixture(name):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(scope="session")
def moxfield_deck_raw():
    """A real api2.moxfield.com/v2/decks/all/ response for deck
    CqATqMS440GHm68mz0pGqw ("Greed"), captured once and slimmed to the fields
    the importer reads. 1 commander + 79 mainboard entries (99 copies),
    22 sideboard, 70 maybeboard, 0 companions -- including two
    "Front // Back" cards, which is what makes the front-face matching real.
    """
    return load_fixture("moxfield_deck_greed.json")


@pytest.fixture(scope="session")
def moxfield_collection_page():
    """A real api2.moxfield.com/v1/collections/ page, slimmed. Its own totals
    say totalResults=6283 across the whole collection while this page carries
    25 rows -- the shape that made a naive single-request fetch import 25 of
    6,283 cards and report success.
    """
    return load_fixture("moxfield_collection_page.json")


# ==========================================================================
# Small builders, so tests read as what they are testing
# ==========================================================================
def cards(*pairs):
    """cards(("Sol Ring", 1), ...) -> [{"name": ..., "qty": ...}, ...]"""
    return [{"name": n, "qty": q} for n, q in pairs]


def tagged(*triples):
    return [{"name": n, "qty": q, "tags": list(t)} for n, q, t in triples]


def read_deck(name):
    return json.loads(storage._deck_path(name).read_text())


def put_collection(entries, name="default"):
    storage._save_collection([{"name": n, "qty": q} for n, q in entries], name)


@pytest.fixture
def helpers():
    class Helpers:
        cards = staticmethod(cards)
        tagged = staticmethod(tagged)
        read_deck = staticmethod(read_deck)
        put_collection = staticmethod(put_collection)

    return Helpers

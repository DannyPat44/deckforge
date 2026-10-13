"""
moxfield_fetch_collection.

REGRESSION 206accc: the collection endpoint pages its results. A single
request returns one page -- 25 rows by default -- however large a pageSize
you ask for, because the server caps it. A naive one-shot fetch of the real
6,283-row collection therefore imported 25 cards and reported success, and
every purchase list built on it was wrong in the buyer's favour.

The fake endpoint below reproduces exactly that: it caps pageSize at 100 and
recomputes totalPages from the cap, so a fetch that fails to walk the pages
gets a partial import rather than an error. The cached real response in
fixtures/ supplies the shape and the totals (totalResults 6283, pageSize 25).
"""

import copy

import pytest
import requests

COLLECTION_API = "api2.moxfield.com/v1/collections/"
SERVER_PAGE_CAP = 100


@pytest.fixture
def fake_collection(http, moxfield_collection_page, monkeypatch, server):
    """A paginated Moxfield collection endpoint that caps pageSize.

    Sleeps between pages are patched out: the production 0.25s courtesy delay
    would make a 63-page walk take 16 seconds.
    """
    from conftest import FakeResponse

    monkeypatch.setattr(server.time, "sleep", lambda *_: None)

    template = copy.deepcopy(moxfield_collection_page)
    row_template = template["data"][0]

    class Endpoint:
        def __init__(self):
            self.rows = []
            self.page_cap = SERVER_PAGE_CAP
            self.status = 200
            self.pages_served = []

        def with_rows(self, count, *, quantity=1, name=None, duplicate_ids=False):
            self.rows = []
            for i in range(count):
                row = copy.deepcopy(row_template)
                row["id"] = "row0" if duplicate_ids else f"row{i}"
                row["quantity"] = quantity
                row["card"] = dict(row["card"], name=name or f"Card {i}")
                self.rows.append(row)
            return self

        def with_explicit_rows(self, rows):
            self.rows = rows
            return self

        def handler(self, method, url, kwargs):
            if self.status != 200:
                return FakeResponse({}, status_code=self.status)
            params = kwargs.get("params") or {}
            requested = int(params.get("pageSize") or 25)
            size = min(requested, self.page_cap)  # the silent cap
            page = int(params.get("pageNumber") or 1)
            self.pages_served.append(page)
            start = (page - 1) * size
            body = dict(
                template,
                data=self.rows[start:start + size],
                pageNumber=page,
                pageSize=size,
                totalResults=len(self.rows),
                totalPages=max(1, -(-len(self.rows) // size)),
                totalOverall=sum(r["quantity"] for r in self.rows),
            )
            return FakeResponse(body)

    endpoint = Endpoint()
    # Routed through a lambda so a test can swap endpoint.handler afterwards.
    http.add(COLLECTION_API, lambda m, u, kw: endpoint.handler(m, u, kw))
    return endpoint


# ==========================================================================
# The fixture
# ==========================================================================
def test_cached_response_shows_the_shape_of_the_bug(moxfield_collection_page):
    """25 rows in hand, 6,283 in the collection -- and no error anywhere."""
    assert len(moxfield_collection_page["data"]) == 25
    assert moxfield_collection_page["pageSize"] == 25
    assert moxfield_collection_page["totalResults"] == 6283
    assert moxfield_collection_page["totalPages"] == 252


# ==========================================================================
# The regression
# ==========================================================================
def test_every_page_is_walked_for_a_6283_row_collection(fake_collection, server):
    """REGRESSION 206accc: a one-shot fetch imported 25 of 6,283."""
    fake_collection.with_rows(6283)
    result = server.moxfield_fetch_collection("abc123", "friend_chad")

    assert result["rows_fetched"] == 6283
    assert result["rows_reported"] == 6283
    assert result["unique_cards"] == 6283
    assert result["pages_fetched"] == 63  # 6283 / 100, rounded up
    assert "warning" not in result


def test_the_walk_requests_every_page_number_exactly_once(fake_collection, server):
    fake_collection.with_rows(6283)
    server.moxfield_fetch_collection("abc123", "friend_chad")
    assert fake_collection.pages_served == list(range(1, 64))


def test_a_single_page_fetch_would_have_been_short(fake_collection, server):
    """Proves the fake endpoint really does cap, so the walk is load-bearing."""
    fake_collection.with_rows(6283)
    page = fake_collection.handler("GET", COLLECTION_API, {"params": {"pageSize": 10000}}).json()
    assert len(page["data"]) == SERVER_PAGE_CAP
    assert page["totalResults"] == 6283


def test_copies_are_totalled_across_every_page(fake_collection, server):
    fake_collection.with_rows(250, quantity=4)
    result = server.moxfield_fetch_collection("abc123", "friend_chad")
    assert result["rows_fetched"] == 250
    assert result["total_copies"] == 1000
    assert result["copies_reported"] == 1000


def test_the_whole_collection_is_saved_not_just_the_first_page(fake_collection, server):
    fake_collection.with_rows(250)
    server.moxfield_fetch_collection("abc123", "friend_chad")
    assert len(server.collection_get("friend_chad")) == 250


def test_a_row_served_on_two_pages_is_counted_once(fake_collection, server):
    """A live collection shifts under the walk, so rows can repeat."""
    fake_collection.with_rows(150, quantity=2, name="Sol Ring", duplicate_ids=True)
    result = server.moxfield_fetch_collection("abc123", "friend_chad")
    assert result["rows_fetched"] == 1
    assert result["total_copies"] == 2


def test_quantities_sum_for_repeated_card_names(fake_collection, server):
    """Three separate printings of one card are one entry of six copies."""
    fake_collection.with_rows(3, quantity=2, name="Sol Ring")
    result = server.moxfield_fetch_collection("abc123", "friend_chad")
    assert result["rows_fetched"] == 3
    assert result["unique_cards"] == 1
    assert server.collection_get("friend_chad")[0]["qty"] == 6


# ==========================================================================
# Mismatch reporting
# ==========================================================================
def test_a_short_import_is_reported_as_a_warning(fake_collection, server):
    """If the walk comes up short of Moxfield's own totals, that must be said.

    This is the backstop for the same class of bug: whatever else goes wrong
    with paging, an import that does not match the server's stated row and
    copy counts announces itself instead of passing for complete.
    """
    fake_collection.with_rows(300)
    real_handler = fake_collection.handler

    def overstating(method, url, kwargs):
        from conftest import FakeResponse

        body = dict(real_handler(method, url, kwargs).json())
        body["totalResults"] = 999  # the server claims more than it serves
        body["totalOverall"] = 4242
        return FakeResponse(body)

    fake_collection.handler = overstating

    result = server.moxfield_fetch_collection("abc123", "friend_chad")
    assert "warning" in result
    assert "300" in result["warning"] and "999" in result["warning"]
    assert "4242" in result["warning"]


# ==========================================================================
# Argument and error handling
# ==========================================================================
def test_collection_name_is_required(server):
    with pytest.raises(ValueError) as excinfo:
        server.moxfield_fetch_collection("abc123", "   ")
    assert "collection_name is required" in str(excinfo.value)
    assert "default" in str(excinfo.value)


@pytest.mark.parametrize(
    "url",
    [
        "abc123",
        "https://moxfield.com/collection/abc123",
        "https://www.moxfield.com/collection/abc123/",
        "https://moxfield.com/collection/abc123?sortType=name",
        "https://moxfield.com/collection/abc123#top",
    ],
)
def test_collection_id_is_read_out_of_a_share_link(fake_collection, server, http, url):
    fake_collection.with_rows(3)
    server.moxfield_fetch_collection(url, "friend_chad")
    assert "collections/abc123" in http.urls()[0]


@pytest.mark.parametrize("status", [401, 403, 404])
def test_a_private_collection_says_to_ask_for_a_csv(fake_collection, server, status):
    fake_collection.status = status
    with pytest.raises(ValueError) as excinfo:
        server.moxfield_fetch_collection("abc123", "friend_chad")
    message = str(excinfo.value)
    assert str(status) in message
    assert "collection_import_csv" in message


def test_an_absurd_page_count_is_refused_rather_than_walked(fake_collection, server):
    """A malformed totalPages must not turn into an unbounded request loop."""
    from conftest import FakeResponse

    fake_collection.handler = lambda m, u, kw: FakeResponse(
        {"data": [], "totalPages": 100000, "totalResults": 10}
    )

    with pytest.raises(ValueError) as excinfo:
        server.moxfield_fetch_collection("abc123", "friend_chad")
    assert "safety limit" in str(excinfo.value)


def test_the_owner_name_is_reported(fake_collection, server):
    fake_collection.with_rows(3)
    result = server.moxfield_fetch_collection("abc123", "friend_chad")
    assert result["owner"] == "example-collector"
    assert result["collection"] == "friend_chad"


def test_an_unreachable_moxfield_raises(offline, server):
    with pytest.raises(requests.RequestException):
        server.moxfield_fetch_collection("abc123", "friend_chad")


def test_each_printing_records_which_printing_it_is(fake_collection, server, moxfield_collection_page):
    """deck_tokens matches owned tokens by exact printing: a name alone
    can't tell a 1/1 Spirit token from a 3/1, or a token from the card."""
    import copy
    row = copy.deepcopy(moxfield_collection_page["data"][0])
    row["card"] = dict(row["card"], name="Spirit", set="tmh3", cn="4", scryfall_id="abc-123", isToken=True)
    fake_collection.with_explicit_rows([row])
    server.moxfield_fetch_collection("abc123", "friend_chad")

    printing = server._load_collection("friend_chad")[0]["printings"][0]
    assert (printing["set"], printing["cn"], printing["scryfall_id"], printing["is_token"]) == (
        "tmh3", "4", "abc-123", True)

"""Stage 1, against recorded feeds and a real Postgres.

The HTTP layer is an ``httpx.MockTransport``, not a stub of our own fetch
function. That distinction matters: the conditional-GET headers, the retry loop
and the 304 handling are the parts of this stage most likely to be wrong, so the
tests drive the code that actually ships and assert on the requests it really
put on the wire.

The feeds in ``tests/fixtures`` are trimmed recordings of real ones. Nothing
here reaches the network; the transport serves those bytes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import ingest as ingest_module
from earbrief.ingest import (
    FETCHABLE_KINDS,
    Failed,
    Fetched,
    NotModified,
    RetryPolicy,
    Source,
    SourceStatus,
    content_hash,
    fetch_source,
    ingest,
    load_fetchable_sources,
    parse_feed,
)

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent / "fixtures"

GUARDIAN = "https://www.theguardian.com/world/rss"
VERGE = "https://www.theverge.com/rss/tech/index.xml"
PREMIER_LEAGUE = "https://www.premierleague.com/news/rss"

# Never retries, never sleeps. Retry behaviour gets its own tests, where the
# policy is stated explicitly, so it cannot slow the rest of the suite down.
NO_RETRY = RetryPolicy(attempts=1, backoff_s=0.0)


def feed(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


# ── Test doubles ────────────────────────────────────────────────────────────


class RecordedFeeds:
    """A transport that serves recorded feeds and remembers every request.

    Routes on URL. A route is either bytes to serve, a status code to fail with,
    or an exception to raise, which is how a timing-out source is expressed.
    """

    def __init__(self, routes: dict[str, object], *, etag: str | None = None) -> None:
        self._routes = routes
        self._etag = etag
        self.requests: list[httpx.Request] = []

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def requests_to(self, url: str) -> list[httpx.Request]:
        return [request for request in self.requests if str(request.url) == url]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        route = self._routes[str(request.url)]

        if isinstance(route, Exception):
            raise route
        if isinstance(route, int):
            return httpx.Response(route)

        assert isinstance(route, bytes)
        headers = {"Content-Type": "application/rss+xml"}
        if self._etag:
            # A well-behaved feed offers a validator; the source row stores it
            # and the next run sends it back.
            headers["ETag"] = self._etag
            if request.headers.get("If-None-Match") == self._etag:
                return httpx.Response(304, headers=headers)
        return httpx.Response(200, content=route, headers=headers)


# A client over a recorded transport. There is nothing to close: MockTransport
# opens no sockets and holds no pool, so a client built on one has no resource
# to release, and a teardown that pretended otherwise would only mislead.
def client_for(feeds: RecordedFeeds) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=feeds.transport)


def raw_item_count(conn: Connection, source_id: int | None = None) -> int:
    if source_id is None:
        return conn.execute(text("SELECT count(*) FROM raw_items")).scalar_one()
    return conn.execute(
        text("SELECT count(*) FROM raw_items WHERE source_id = :id"), {"id": source_id}
    ).scalar_one()


def source_row(conn: Connection, source_id: int) -> dict:
    return dict(
        conn.execute(
            text("""
                SELECT enabled, fail_count, etag, last_modified, last_ok_at
                FROM sources WHERE id = :id
            """),
            {"id": source_id},
        )
        .mappings()
        .one()
    )


# ── Parsing, with no database and no network ─────────────────────────────────


def test_rss_entries_parse_into_raw_item_shape() -> None:
    items = parse_feed(feed("guardian_world.xml"))

    assert len(items) == 3
    first = items[0]
    assert first.raw_title == "Eurozone inflation falls to 1.8% as energy prices ease"
    assert first.url == (
        "https://www.theguardian.com/business/2026/sep/20/eurozone-inflation-falls"
    )
    # The feed's own guid, not a hash of it: that is what the publisher keeps
    # stable when it edits the article.
    assert first.external_id == "business/2026/sep/20/eurozone-inflation-falls"
    assert first.author == "Phillip Inman"
    assert first.published_at == datetime(2026, 9, 20, 18, 30, tzinfo=UTC)
    assert "European Central Bank" in (first.raw_body or "")


def test_atom_entries_parse_the_same_way() -> None:
    """Both shapes have to land in the same columns, or stage 2 sees two schemas."""
    items = parse_feed(feed("verge_tech.xml"))

    assert len(items) == 2
    first = items[0]
    assert first.raw_title == "Arm says its next server core doubles performance per watt"
    assert first.external_id == "https://www.theverge.com/2026/9/20/arm-neoverse-server-core"
    assert first.author == "Sean Hollister"
    # Atom's offset date, normalized to UTC: 19:45 at -04:00.
    assert first.published_at == datetime(2026, 9, 20, 23, 45, tzinfo=UTC)
    assert "process node" in (first.raw_body or "")


def test_entries_without_a_guid_fall_back_to_the_link() -> None:
    """Plenty of official feeds omit it. Dropping those entries would lose a source."""
    items = parse_feed(feed("no_guid.xml"))

    assert len(items) == 2
    assert all(item.external_id.startswith("url:") for item in items)
    # Distinct links, so distinct ids — the fallback cannot collapse two entries.
    assert len({item.external_id for item in items}) == 2


def test_parsing_a_feed_twice_gives_identical_content_hashes() -> None:
    """The hash is stage 2's cache key, so it has to be a function of the text alone."""
    first = parse_feed(feed("guardian_world.xml"))
    second = parse_feed(feed("guardian_world.xml"))

    assert [item.content_hash for item in first] == [item.content_hash for item in second]


def test_content_hash_separates_fields_that_would_otherwise_run_together() -> None:
    assert content_hash("ab", "", "u") != content_hash("a", "b", "u")


def test_garbage_is_not_mistaken_for_a_feed() -> None:
    assert parse_feed(b"<html><body>404 Not Found</body></html>") == []


# ── Conditional GET, retries and timeouts, at the fetch boundary ────────────


async def test_a_stored_validator_is_sent_back_as_a_conditional_request() -> None:
    feeds = RecordedFeeds({GUARDIAN: feed("guardian_world.xml")})
    source = Source(
        id=1,
        name="Guardian",
        url=GUARDIAN,
        etag='W/"abc123"',
        last_modified="Sun, 20 Sep 2026 22:14:08 GMT",
    )

    await fetch_source(client_for(feeds), source, retry=NO_RETRY)

    sent = feeds.requests_to(GUARDIAN)[0].headers
    assert sent["If-None-Match"] == 'W/"abc123"'
    assert sent["If-Modified-Since"] == "Sun, 20 Sep 2026 22:14:08 GMT"


async def test_a_304_keeps_the_validators_it_did_not_repeat() -> None:
    """A 304 may omit ETag. Forgetting it would make the next request unconditional."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(304)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    source = Source(id=1, name="Guardian", url=GUARDIAN, etag='W/"abc123"')

    result = await fetch_source(client, source, retry=NO_RETRY)

    assert result == NotModified(etag='W/"abc123"', last_modified=None)


async def test_a_timeout_is_retried_and_then_succeeds() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("too slow", request=request)
        return httpx.Response(200, content=feed("guardian_world.xml"))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    source = Source(id=1, name="Guardian", url=GUARDIAN)

    result = await fetch_source(client, source, retry=RetryPolicy(attempts=3, backoff_s=0.0))

    assert isinstance(result, Fetched)
    assert attempts == 2


async def test_a_source_that_keeps_timing_out_comes_back_as_failed() -> None:
    """Three attempts, per design section 7: one try and two retries."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectTimeout("never answered", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    result = await fetch_source(
        client,
        Source(id=1, name="Guardian", url=GUARDIAN),
        retry=RetryPolicy(attempts=3, backoff_s=0.0),
    )

    assert isinstance(result, Failed)
    assert "ConnectTimeout" in result.error
    assert attempts == 3


async def test_a_404_is_not_retried() -> None:
    """It is a statement about our URL. Two more identical requests learn nothing."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    result = await fetch_source(
        client,
        Source(id=1, name="Guardian", url=GUARDIAN),
        retry=RetryPolicy(attempts=3, backoff_s=0.0),
    )

    assert result == Failed(error="HTTP 404")
    assert attempts == 1


async def test_a_503_is_retried() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    await fetch_source(
        client,
        Source(id=1, name="Guardian", url=GUARDIAN),
        retry=RetryPolicy(attempts=3, backoff_s=0.0),
    )

    assert attempts == 3


# ── Which sources the stage will fetch at all ───────────────────────────────


def test_only_enabled_fetchable_sources_are_loaded(conn: Connection, new_source: NewSource) -> None:
    """A disabled source stays off, and an email source has nothing to GET.

    Newsletters arrive by webhook under an ``email`` source. Fetching one here
    would either 404 or, worse, pull a login page and store it as news.
    """
    wanted = new_source("Guardian", url=GUARDIAN)
    new_source("Dead feed", url="https://example.invalid/gone", enabled=False)
    new_source("Newsletter", kind="email", source_class="newsletter", url=None)

    loaded = load_fetchable_sources(conn)

    assert [source.id for source in loaded] == [wanted]
    assert FETCHABLE_KINDS == ("rss",)


# ── The four Done-when clauses ──────────────────────────────────────────────


async def test_a_second_run_inserts_no_new_raw_items(
    conn: Connection,
    new_source: NewSource,
) -> None:
    """Idempotency. ON CONFLICT DO NOTHING against UNIQUE (source_id, external_id).

    The feed is served without a validator, so the second run really does
    re-fetch and re-parse the same three entries — this is the insert path being
    idempotent, not the conditional-GET path avoiding the question.
    """
    source_id = new_source("Guardian", url=GUARDIAN)
    feeds = RecordedFeeds({GUARDIAN: feed("guardian_world.xml")})
    client = client_for(feeds)

    first = await ingest(conn, client, retry=NO_RETRY)
    second = await ingest(conn, client, retry=NO_RETRY)

    assert first.items_inserted == 3
    assert second.items_seen == 3, "the second run should still have parsed the entries"
    assert second.items_inserted == 0
    assert raw_item_count(conn, source_id) == 3
    assert len(feeds.requests_to(GUARDIAN)) == 2


async def test_a_304_is_recorded_without_reparsing(
    conn: Connection,
    new_source: NewSource,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cheap path has to actually be cheap.

    Counting parses is the assertion that matters: a 304 carries no body, so any
    parse at all would mean the stage went back for content it was told it
    already had.
    """
    source_id = new_source("Guardian", url=GUARDIAN)
    feeds = RecordedFeeds({GUARDIAN: feed("guardian_world.xml")}, etag='W/"v1"')
    client = client_for(feeds)

    await ingest(conn, client, retry=NO_RETRY)
    assert source_row(conn, source_id)["etag"] == 'W/"v1"'

    parses = 0
    real_parse = ingest_module.parse_feed

    def counting_parse(body: bytes) -> list:
        nonlocal parses
        parses += 1
        return real_parse(body)

    monkeypatch.setattr(ingest_module, "parse_feed", counting_parse)
    second = await ingest(conn, client, retry=NO_RETRY)

    assert parses == 0, "a 304 must not be parsed"
    outcome = second.for_source(source_id)
    assert outcome.status is SourceStatus.NOT_MODIFIED
    assert outcome.items_seen == 0
    assert second.items_inserted == 0
    assert raw_item_count(conn, source_id) == 3

    # It was recorded, not merely skipped: the validator survives and the source
    # counts as alive, so a feed that never changes is never mistaken for dead.
    row = source_row(conn, source_id)
    assert row["etag"] == 'W/"v1"'
    assert row["fail_count"] == 0
    assert row["enabled"] is True
    assert row["last_ok_at"] is not None
    assert feeds.requests_to(GUARDIAN)[1].headers["If-None-Match"] == 'W/"v1"'


async def test_one_source_timing_out_does_not_fail_the_run(
    conn: Connection,
    new_source: NewSource,
) -> None:
    """Section 11: partial data is a shorter episode, never a failed run.

    Three sources, one of which never answers. The run has to come back with the
    other two ingested rather than raise — which is also why the fetch of a
    single source can never be allowed to cancel the pool around it.
    """
    dead = new_source("Dead wire", url=PREMIER_LEAGUE)
    guardian = new_source("Guardian", url=GUARDIAN)
    verge = new_source("Verge", url=VERGE)

    feeds = RecordedFeeds(
        {
            PREMIER_LEAGUE: httpx.ConnectTimeout("never answered"),
            GUARDIAN: feed("guardian_world.xml"),
            VERGE: feed("verge_tech.xml"),
        }
    )

    report = await ingest(conn, client_for(feeds), retry=NO_RETRY)

    assert report.items_inserted == 5  # three Guardian, two Verge
    assert raw_item_count(conn, guardian) == 3
    assert raw_item_count(conn, verge) == 2
    assert raw_item_count(conn, dead) == 0

    failed = report.with_status(SourceStatus.FAILED)
    assert [outcome.source_id for outcome in failed] == [dead]
    assert "ConnectTimeout" in (failed[0].error or "")

    # The healthy sources are untouched by their neighbour's failure.
    assert source_row(conn, guardian)["fail_count"] == 0
    assert source_row(conn, dead)["fail_count"] == 1
    assert source_row(conn, dead)["enabled"] is True


async def test_five_consecutive_failures_disable_the_source(
    conn: Connection,
    new_source: NewSource,
) -> None:
    """Section 11's dead-source rule, counted by running the stage five times."""
    source_id = new_source("Dead wire", url=PREMIER_LEAGUE)
    feeds = RecordedFeeds({PREMIER_LEAGUE: httpx.ConnectTimeout("never answered")})
    client = client_for(feeds)

    for expected in (1, 2, 3, 4):
        report = await ingest(conn, client, retry=NO_RETRY)
        row = source_row(conn, source_id)
        assert row["fail_count"] == expected
        assert row["enabled"] is True, f"disabled after only {expected} failures"
        assert report.disabled == ()

    report = await ingest(conn, client, retry=NO_RETRY)

    row = source_row(conn, source_id)
    assert row["fail_count"] == 5
    assert row["enabled"] is False
    assert [outcome.source_id for outcome in report.disabled] == [source_id]

    # And once disabled it is not fetched again, which is the point of disabling.
    requests_before = len(feeds.requests_to(PREMIER_LEAGUE))
    after = await ingest(conn, client, retry=NO_RETRY)
    assert len(feeds.requests_to(PREMIER_LEAGUE)) == requests_before
    assert after.outcomes == ()


async def test_a_success_clears_the_failure_streak(
    conn: Connection,
    new_source: NewSource,
) -> None:
    """*Consecutive* is the whole rule.

    Without the reset, a source that fails once a fortnight would eventually
    switch itself off despite being perfectly healthy.
    """
    source_id = new_source("Guardian", url=GUARDIAN, fail_count=4)
    feeds = RecordedFeeds({GUARDIAN: feed("guardian_world.xml")})

    await ingest(conn, client_for(feeds), retry=NO_RETRY)

    row = source_row(conn, source_id)
    assert row["fail_count"] == 0
    assert row["enabled"] is True


# ── The run as a whole ──────────────────────────────────────────────────────


async def test_a_run_with_no_sources_is_not_a_failure(
    conn: Connection,
) -> None:
    report = await ingest(conn, client_for(RecordedFeeds({})), retry=NO_RETRY)

    assert report.outcomes == ()
    assert report.items_inserted == 0


async def test_the_same_guid_from_two_sources_is_two_items(
    conn: Connection,
    new_source: NewSource,
) -> None:
    """Deduplication is clustering's job (stage 3), not ingest's.

    Two outlets syndicating one wire story must both be stored, or
    ``independent_source_count`` has nothing to count.
    """
    first = new_source("Guardian", url=GUARDIAN)
    second = new_source("Guardian mirror", url=VERGE)
    feeds = RecordedFeeds({GUARDIAN: feed("guardian_world.xml"), VERGE: feed("guardian_world.xml")})

    report = await ingest(conn, client_for(feeds), retry=NO_RETRY)

    assert report.items_inserted == 6
    assert raw_item_count(conn, first) == 3
    assert raw_item_count(conn, second) == 3


async def test_nothing_is_fetched_beyond_the_feed_url(
    conn: Connection,
    new_source: NewSource,
) -> None:
    """Design section 7's hard line: no article scraping, ever.

    The recorded feeds carry real article links. If any future change followed
    one, this transport would be asked for a URL it has no route for and the run
    would visibly stop ingesting — so the assertion is on the request log.
    """
    new_source("Guardian", url=GUARDIAN)
    feeds = RecordedFeeds({GUARDIAN: feed("guardian_world.xml")})

    await ingest(conn, client_for(feeds), retry=NO_RETRY)

    assert [str(request.url) for request in feeds.requests] == [GUARDIAN]


async def test_bodies_are_stored_as_the_feed_gave_them(
    conn: Connection,
    new_source: NewSource,
) -> None:
    """raw_items is the replay substrate, so it holds the feed's text, not ours."""
    source_id = new_source("Guardian", url=GUARDIAN)
    feeds = RecordedFeeds({GUARDIAN: feed("guardian_world.xml")})

    await ingest(conn, client_for(feeds), retry=NO_RETRY)

    row = (
        conn.execute(
            text("""
                SELECT raw_title, raw_body, author, published_at, content_hash
                FROM raw_items
                WHERE source_id = :id AND external_id = :external_id
            """),
            {"id": source_id, "external_id": "world/2026/sep/20/bavaria-flooding-evacuations"},
        )
        .mappings()
        .one()
    )

    assert row["raw_title"] == "Flooding in Bavaria forces 4,000 from their homes"
    assert "Danube crested" in row["raw_body"]
    assert row["author"] == "Kate Connolly"
    assert row["published_at"] == datetime(2026, 9, 20, 16, 5, tzinfo=UTC)
    assert len(row["content_hash"]) == 64

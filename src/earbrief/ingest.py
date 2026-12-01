"""Stage 1 — ingest.

Fetch every enabled feed concurrently, parse what comes back into ``raw_items``,
and keep a per-source record of whether the source is still alive. Design
section 7 fixes the shape: a bounded pool, conditional GET so an unchanged feed
costs nothing, a 10-second per-source timeout with two retries, and a source
that fails five times in a row switching itself off.

Three things this deliberately does not do:

**It never fetches beyond the feed.** No article scraping, ever (section 7). A
feed that carries only a headline produces a thin item, and that thinness is
reflected in ranking rather than compensated for by going and getting the page.

**It does not decide which sources exist.** The allowlist is hand-curated and
lives in the ``sources`` table; this reads it. Adding or checking sources is its
own story.

**It does not fetch email sources.** Newsletters arrive by webhook under an
``email`` source, so there is nothing here to GET — see ``FETCHABLE_KINDS``.

A failed fetch is a return value, not an exception. That is the whole mechanism
behind "one dead source does not fail the run": nothing raised by one source's
fetch ever escapes its own task, so it cannot cancel the pool around it.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from time import struct_time
from typing import Any

import anyio
import feedparser
import httpx
from sqlalchemy import Connection, text

log = logging.getLogger(__name__)

# Only feeds are fetched here. ``email`` sources are delivered to us by a
# webhook and have no URL to GET; ``api`` and ``sitemap`` are in the schema's
# CHECK constraint but arrive with the sources that actually need them, and
# fetching one as if it were RSS would produce silent garbage.
FETCHABLE_KINDS: tuple[str, ...] = ("rss",)

# Section 7: bounded pool of about ten, 10s per source, two retries.
MAX_CONCURRENCY = 10
TIMEOUT_S = 10.0
MAX_ATTEMPTS = 3

# Section 11, "dead source": five consecutive failures auto-disable it.
FAILURES_BEFORE_DISABLE = 5

# Retried: the source might still be alive and just having a bad minute. A 4xx
# is a statement about our request, so it is not retried — it is recorded.
RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})

# Some publishers refuse httpx's default agent outright. Naming ourselves is the
# polite version of getting through, and it is the same string on every request
# so a publisher who wants to block us can.
USER_AGENT = "earbrief/0.1 (private daily news brief; feed reader)"


@dataclass(frozen=True)
class RetryPolicy:
    """How hard to try one source before giving up on it for the night."""

    attempts: int = MAX_ATTEMPTS
    timeout_s: float = TIMEOUT_S
    # Doubled per attempt. Tests set it to zero; nothing else should.
    backoff_s: float = 0.5


#: The policy every caller gets unless it says otherwise. A module-level
#: singleton rather than a default-argument call, which ruff rightly flags.
DEFAULT_RETRY = RetryPolicy()


@dataclass(frozen=True)
class Source:
    """The columns ingest needs, not the whole row."""

    id: int
    name: str
    url: str
    etag: str | None = None
    last_modified: str | None = None


@dataclass(frozen=True)
class FeedItem:
    """One parsed entry, in the shape ``raw_items`` stores."""

    external_id: str
    url: str
    raw_title: str
    content_hash: str
    raw_body: str | None = None
    author: str | None = None
    published_at: datetime | None = None


@dataclass(frozen=True)
class Fetched:
    """The feed came back with a body to parse."""

    body: bytes
    etag: str | None = None
    last_modified: str | None = None


@dataclass(frozen=True)
class NotModified:
    """304. The feed has not changed since ``etag``/``last_modified``.

    There is no body, so there is nothing to parse and nothing to insert. The
    source is alive, which is why this resets ``fail_count`` like a 200 does.
    """

    etag: str | None = None
    last_modified: str | None = None


@dataclass(frozen=True)
class Failed:
    """We did not get a usable feed. Says why, for the log and the report."""

    error: str


FetchResult = Fetched | NotModified | Failed


class SourceStatus(StrEnum):
    OK = "ok"
    NOT_MODIFIED = "not_modified"
    FAILED = "failed"


@dataclass(frozen=True)
class SourceOutcome:
    """What one source contributed to one run."""

    source_id: int
    name: str
    status: SourceStatus
    items_seen: int = 0
    items_inserted: int = 0
    error: str | None = None
    fail_count: int = 0
    disabled: bool = False


@dataclass(frozen=True)
class IngestReport:
    """What the run did, per source and in total."""

    outcomes: tuple[SourceOutcome, ...] = field(default_factory=tuple)

    @property
    def items_inserted(self) -> int:
        return sum(outcome.items_inserted for outcome in self.outcomes)

    @property
    def items_seen(self) -> int:
        return sum(outcome.items_seen for outcome in self.outcomes)

    def with_status(self, status: SourceStatus) -> tuple[SourceOutcome, ...]:
        return tuple(outcome for outcome in self.outcomes if outcome.status is status)

    @property
    def disabled(self) -> tuple[SourceOutcome, ...]:
        return tuple(outcome for outcome in self.outcomes if outcome.disabled)

    def for_source(self, source_id: int) -> SourceOutcome:
        for outcome in self.outcomes:
            if outcome.source_id == source_id:
                return outcome
        raise KeyError(f"source {source_id} was not part of this run")


# ── Fetching ────────────────────────────────────────────────────────────────


def new_client() -> httpx.AsyncClient:
    """The client every fetch goes through, ingest and ``sources check`` alike.

    One constructor so the check command verifies the requests ingest will really
    make: a feed that answers a browser but refuses this agent should fail the
    check, not the first night.
    """
    return httpx.AsyncClient(headers={"User-Agent": USER_AGENT})


def conditional_headers(source: Source) -> dict[str, str]:
    """The validators this source last gave us, echoed back.

    Both are stored verbatim rather than parsed: ``ETag`` is an opaque token by
    definition, and ``Last-Modified`` has to go back byte-identical to be
    compared, so reformatting it through a datetime could only lose.
    """
    headers = {}
    if source.etag:
        headers["If-None-Match"] = source.etag
    if source.last_modified:
        headers["If-Modified-Since"] = source.last_modified
    return headers


async def fetch_source(
    client: httpx.AsyncClient,
    source: Source,
    *,
    retry: RetryPolicy = DEFAULT_RETRY,
) -> FetchResult:
    """Fetch one feed. Never raises; a failure comes back as :class:`Failed`."""
    last_error = "not attempted"

    for attempt in range(retry.attempts):
        if attempt:
            await anyio.sleep(retry.backoff_s * 2 ** (attempt - 1))
        try:
            response = await client.get(
                source.url,
                headers=conditional_headers(source),
                timeout=retry.timeout_s,
                follow_redirects=True,
            )
        except httpx.HTTPError as exc:
            # Includes TimeoutException. Worth another go: a timeout says
            # nothing about whether the source is healthy.
            last_error = f"{type(exc).__name__}: {exc}"
            continue

        etag = response.headers.get("ETag")
        last_modified = response.headers.get("Last-Modified")

        if response.status_code == httpx.codes.NOT_MODIFIED:
            # Keep the validators we sent if the 304 omits them: RFC 9110 lets
            # it, and dropping them would make the next request unconditional.
            return NotModified(
                etag=etag or source.etag,
                last_modified=last_modified or source.last_modified,
            )

        if response.is_success:
            return Fetched(body=response.content, etag=etag, last_modified=last_modified)

        last_error = f"HTTP {response.status_code}"
        if response.status_code not in RETRYABLE_STATUS:
            break

    return Failed(error=last_error)


# ── Parsing ─────────────────────────────────────────────────────────────────


def _as_datetime(parsed: struct_time | None) -> datetime | None:
    """A feedparser time tuple as an aware datetime.

    feedparser normalizes every date format it accepts to UTC, so the tuple is
    always UTC even when the feed wrote an offset.
    """
    if not parsed:
        return None
    return datetime(*parsed[:6], tzinfo=UTC)


def _body_of(entry: Any) -> str | None:
    """The richest text the entry offers, without going to fetch more.

    Atom ``content`` beats ``summary`` when both are present; an RSS
    ``description`` arrives as ``summary``. Whatever this returns is all the
    text this item will ever have — there is no scraping fallback by design.
    """
    contents = entry.get("content") or ()
    for content in contents:
        value = content.get("value")
        if value:
            return str(value)
    return entry.get("summary") or None


def _external_id(entry: Any, url: str) -> str:
    """A stable per-source identity for the entry.

    The feed's own ``guid``/``<id>`` when it has one, since that is what the
    publisher promises to keep stable across edits. Feeds that omit it — plenty
    of official and club feeds do — fall back to a hash of the link, which is
    stable for as long as the URL is.
    """
    declared = entry.get("id") or ""
    if declared:
        return str(declared)
    return "url:" + hashlib.sha256(url.encode()).hexdigest()


def content_hash(title: str, body: str | None, url: str) -> str:
    """The cache key stage 2 reuses (section 6's design notes).

    Over the text a re-normalize would read, so an unchanged entry re-ingested
    under a new ``fetched_at`` still hashes the same and costs nothing.
    """
    digest = hashlib.sha256()
    for part in (title, body or "", url):
        digest.update(part.encode())
        digest.update(b"\x00")  # so ("ab", "") and ("a", "b") differ
    return digest.hexdigest()


def parse_feed(body: bytes) -> list[FeedItem]:
    """Parse feed bytes into items. Entries too broken to store are dropped.

    feedparser is lenient by design and sets ``bozo`` on malformed input while
    still returning whatever it recovered. We keep the recovered entries: a
    missing closing tag is not a reason to lose a day of a source. An entry with
    no link or no title is dropped, because both are NOT NULL downstream and a
    placeholder would be worse than the gap.
    """
    parsed = feedparser.parse(body)
    items: list[FeedItem] = []

    for entry in parsed.entries:
        url = (entry.get("link") or "").strip()
        title = (entry.get("title") or "").strip()
        if not url or not title:
            continue

        entry_body = _body_of(entry)
        items.append(
            FeedItem(
                external_id=_external_id(entry, url),
                url=url,
                raw_title=title,
                raw_body=entry_body,
                author=(entry.get("author") or "").strip() or None,
                published_at=_as_datetime(entry.get("published_parsed"))
                or _as_datetime(entry.get("updated_parsed")),
                content_hash=content_hash(title, entry_body, url),
            )
        )

    return items


# ── The database side ───────────────────────────────────────────────────────

_SELECT_SOURCES = text("""
    SELECT id, name, url, etag, last_modified
    FROM sources
    WHERE enabled
      AND url IS NOT NULL
      AND kind = ANY(:kinds)
    ORDER BY id
""")

# ON CONFLICT DO NOTHING against UNIQUE (source_id, external_id) is what makes
# a re-run cost nothing: the second sighting of an entry is not an error and not
# an update. raw_items is append-only — there is no UPDATE path here on purpose.
_INSERT_RAW_ITEM = text("""
    INSERT INTO raw_items
        (source_id, external_id, url, raw_title, raw_body, author, published_at, content_hash,
         listener_id)
    VALUES
        (:source_id, :external_id, :url, :raw_title, :raw_body, :author, :published_at,
         :content_hash, :listener_id)
    ON CONFLICT (source_id, external_id) DO NOTHING
    RETURNING id
""")

_RECORD_OK = text("""
    UPDATE sources
    SET etag = :etag,
        last_modified = :last_modified,
        last_ok_at = now(),
        fail_count = 0
    WHERE id = :source_id
""")

# The increment and the disable are one statement so a source can never be left
# at five failures and still enabled.
_RECORD_FAILURE = text("""
    UPDATE sources
    SET fail_count = fail_count + 1,
        enabled = (fail_count + 1) < :limit
    WHERE id = :source_id
    RETURNING fail_count, enabled
""")


def load_fetchable_sources(conn: Connection) -> list[Source]:
    """The enabled sources this stage knows how to fetch."""
    rows = conn.execute(_SELECT_SOURCES, {"kinds": list(FETCHABLE_KINDS)}).mappings()
    return [Source(**row) for row in rows]


def _store_items(
    conn: Connection, source_id: int, items: Sequence[FeedItem], *, listener_id: int | None = None
) -> int:
    """Insert what is new and return how many rows that was.

    One statement per item, each reporting whether it landed. About 150 items a
    night makes the round-trips irrelevant, and an exact count is the only
    honest way to assert that a second run inserted nothing.

    ``listener_id`` makes the items private to that listener (EAR-50); feeds leave it NULL.
    """
    inserted = 0
    for item in items:
        row = conn.execute(
            _INSERT_RAW_ITEM,
            {
                "source_id": source_id,
                "external_id": item.external_id,
                "url": item.url,
                "raw_title": item.raw_title,
                "raw_body": item.raw_body,
                "author": item.author,
                "published_at": item.published_at,
                "content_hash": item.content_hash,
                "listener_id": listener_id,
            },
        ).scalar()
        if row is not None:
            inserted += 1
    return inserted


def _record_alive(
    conn: Connection, source: Source, etag: str | None, last_modified: str | None
) -> None:
    conn.execute(
        _RECORD_OK,
        {"source_id": source.id, "etag": etag, "last_modified": last_modified},
    )


def _record_failure(conn: Connection, source: Source, error: str) -> tuple[int, bool]:
    fail_count, enabled = conn.execute(
        _RECORD_FAILURE, {"source_id": source.id, "limit": FAILURES_BEFORE_DISABLE}
    ).one()

    if not enabled:
        # Section 11 pairs auto-disable with a notification; ``ingest`` sends the
        # push once every source's row is written (EAR-41).
        log.warning(
            "source %s (%s) disabled after %d consecutive failures; last error: %s",
            source.id,
            source.name,
            fail_count,
            error,
        )
    else:
        log.warning(
            "source %s (%s) failed (%d of %d before disable): %s",
            source.id,
            source.name,
            fail_count,
            FAILURES_BEFORE_DISABLE,
            error,
        )

    return fail_count, enabled


# ── The stage ───────────────────────────────────────────────────────────────


async def fetch_all(
    client: httpx.AsyncClient,
    sources: Sequence[Source],
    *,
    retry: RetryPolicy,
    concurrency: int,
) -> dict[int, FetchResult]:
    """Fetch every source through a bounded pool.

    ``fetch_source`` is total — it returns :class:`Failed` rather than raising —
    so no child task can cancel the group and take the healthy sources with it.
    """
    results: dict[int, FetchResult] = {}
    limiter = anyio.CapacityLimiter(concurrency)

    async def worker(source: Source) -> None:
        async with limiter:
            results[source.id] = await fetch_source(client, source, retry=retry)

    async with anyio.create_task_group() as tasks:
        for source in sources:
            tasks.start_soon(worker, source)

    return results


async def ingest(
    conn: Connection,
    client: httpx.AsyncClient,
    *,
    retry: RetryPolicy = DEFAULT_RETRY,
    concurrency: int = MAX_CONCURRENCY,
) -> IngestReport:
    """Run stage 1 and report what each source did.

    The caller owns the transaction. The run holds it across the fetching, which
    costs nothing at one writer and ten sources, and is what lets a test roll a
    whole run back — including a second run asserting it inserted nothing.

    A run with no usable feeds is a run that inserted nothing, not a failure:
    section 11 would rather publish a short episode than fail the night.
    """
    sources = load_fetchable_sources(conn)
    if not sources:
        return IngestReport()

    results = await fetch_all(client, sources, retry=retry, concurrency=concurrency)

    outcomes = []
    for source in sources:
        result = results[source.id]

        match result:
            case Fetched(body=body, etag=etag, last_modified=last_modified):
                # A 200 counts as alive even if it parsed to nothing. fail_count
                # tracks reachability, and a feed that answers is reachable; an
                # outlet serving an error page under a 200 for a week is a
                # content problem, and the place to notice it is the metrics
                # dashboard, not a counter that would then disable a live source.
                items = parse_feed(body)
                inserted = _store_items(conn, source.id, items)
                _record_alive(conn, source, etag, last_modified)
                outcomes.append(
                    SourceOutcome(
                        source_id=source.id,
                        name=source.name,
                        status=SourceStatus.OK,
                        items_seen=len(items),
                        items_inserted=inserted,
                    )
                )

            case NotModified(etag=etag, last_modified=last_modified):
                # Nothing is parsed and nothing is inserted; a 304 has no body.
                # The point of the conditional request is that this is the cheap
                # path, so doing any work here would defeat it.
                _record_alive(conn, source, etag, last_modified)
                outcomes.append(
                    SourceOutcome(
                        source_id=source.id,
                        name=source.name,
                        status=SourceStatus.NOT_MODIFIED,
                    )
                )

            case Failed(error=error):
                fail_count, enabled = _record_failure(conn, source, error)
                outcomes.append(
                    SourceOutcome(
                        source_id=source.id,
                        name=source.name,
                        status=SourceStatus.FAILED,
                        error=error,
                        fail_count=fail_count,
                        disabled=not enabled,
                    )
                )

    report = IngestReport(outcomes=tuple(outcomes))
    await _alert_disabled(client, report.disabled)
    return report


async def _alert_disabled(client: httpx.AsyncClient, disabled: Sequence[SourceOutcome]) -> None:
    """Push one notification per source this run disabled (design section 11, EAR-41).

    Sent after the bookkeeping so no database write waits on, or is lost to, the
    network. An alert is never allowed to raise out of ingest (EI-11), so anything
    it throws is logged by type only: the message must not carry the topic (EI-8).
    """
    if not disabled:
        return
    # Imported here because guards imports this module (for ``new_client``).
    from earbrief.guards import alert_best_effort

    for outcome in disabled:
        message = (
            f"Source {outcome.source_id} ({outcome.name}) was disabled after "
            f"{FAILURES_BEFORE_DISABLE} consecutive failures. Last error: {outcome.error}"
        )
        try:
            await alert_best_effort(client, message, title="earbrief: source disabled")
        except Exception as exc:  # an alert must never stop ingest
            log.error("source-disabled alert not delivered (%s)", type(exc).__name__)

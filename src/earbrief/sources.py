"""The source allowlist: ``config/sources.yaml``, and the commands that check it
and load it into the ``sources`` table.

Design section 3 makes the allowlist the whole credibility model — nothing enters
the system unless it was added by hand with a trust score — so the file is
validated against the same constraints the ``sources`` table enforces, and the
check proves every enabled feed actually answers before a night depends on it.

The check does not have its own HTTP or parsing code. It calls ingest's
``fetch_all`` and ``parse_feed`` through ingest's ``new_client``, so "the check
passed" means "ingest would have got items from this source", not that some
other fetcher could.

Ingest reads ``sources``, not the file, so ``sync`` is what turns an edit to the
allowlist into a change to what tonight's run fetches.

    uv run python -m earbrief.sources check [--config PATH] [--max-age-days N]
    uv run python -m earbrief.sources sync [--config PATH] [--topics PATH] [--reenable NAME ...]

``sync`` also loads the topic catalog (``config/topics.yaml``, ``earbrief.topics``) in the same
transaction; ``check --max-age-days N`` fails a feed whose newest dated entry is older than N days
(EAR-51).
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import anyio
import httpx
import yaml
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from earbrief.db import database_url, display_database_url
from earbrief.ingest import (
    DEFAULT_RETRY,
    FAILURES_BEFORE_DISABLE,
    FETCHABLE_KINDS,
    MAX_CONCURRENCY,
    Failed,
    Fetched,
    NotModified,
    RetryPolicy,
    Source,
    fetch_all,
    new_client,
    parse_feed,
)

log = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "sources.yaml"
TOPICS_PATH = DEFAULT_PATH.parent / "topics.yaml"

# The CHECK constraints on ``sources`` in migration 0001, restated so a bad
# entry is caught when the file is read rather than when the row is inserted.
# tests/test_sources.py inserts the real file into the real table, which is
# what keeps these from drifting from the schema.
KINDS = frozenset({"rss", "api", "email", "sitemap"})
CLASSES = frozenset({"wire", "outlet", "primary", "reporter", "newsletter"})

_REQUIRED = ("name", "kind", "class", "url", "trust_score", "topics")
_OPTIONAL = ("enabled", "publisher", "primary_only")


class SourceConfigError(ValueError):
    """The allowlist file is malformed. The message names the offending entry."""


@dataclass(frozen=True)
class SourceSpec:
    """One allowlist entry, in the shape of a ``sources`` row."""

    name: str
    kind: str
    source_class: str
    url: str | None
    trust_score: Decimal
    topics: tuple[str, ...]
    enabled: bool = True
    # The outlet as a reader would name it, shared by all of its feeds. None
    # means the source's own name (docs/decisions/0001).
    publisher: str | None = None
    # Its terms allow Peter's own feed only (or are unread): items from it are seen by the
    # primary listener and nobody else (EAR-70, docs/source-terms.md, decision 0025).
    primary_only: bool = False


# ── Loading ─────────────────────────────────────────────────────────────────


def _spec(index: int, entry: Any) -> SourceSpec:
    where = f"sources[{index}]"
    if not isinstance(entry, dict):
        raise SourceConfigError(f"{where}: expected a mapping, got {type(entry).__name__}")
    if isinstance(entry.get("name"), str):
        where = f"{where} ({entry['name']})"

    missing = [key for key in _REQUIRED if key not in entry]
    if missing:
        raise SourceConfigError(f"{where}: missing {', '.join(missing)}")
    unknown = sorted(set(entry) - set(_REQUIRED) - set(_OPTIONAL))
    if unknown:
        # A typo'd ``enabeld: false`` would otherwise leave a source switched on.
        raise SourceConfigError(f"{where}: unknown key(s) {', '.join(unknown)}")

    name = entry["name"]
    if not isinstance(name, str) or not name.strip():
        raise SourceConfigError(f"{where}: name must be a non-empty string")

    kind = entry["kind"]
    if kind not in KINDS:
        raise SourceConfigError(f"{where}: kind {kind!r} is not one of {sorted(KINDS)}")

    source_class = entry["class"]
    if source_class not in CLASSES:
        raise SourceConfigError(f"{where}: class {source_class!r} is not one of {sorted(CLASSES)}")

    url = entry["url"]
    if kind == "email":
        # Newsletters are delivered to us; there is nothing to GET.
        if url is not None:
            raise SourceConfigError(f"{where}: an email source has no url; set it to null")
    elif not isinstance(url, str) or not url.startswith("https://"):
        raise SourceConfigError(f"{where}: url must be an https:// URL, got {url!r}")

    # Through str() so the YAML float 0.8 becomes Decimal("0.8"), not its
    # binary expansion. numeric(3,2) holds two decimal places and no more.
    raw_score = entry["trust_score"]
    try:
        if isinstance(raw_score, bool):
            raise InvalidOperation
        trust_score = Decimal(str(raw_score))
    except InvalidOperation:
        raise SourceConfigError(f"{where}: trust_score {raw_score!r} is not a number") from None
    if not Decimal(0) <= trust_score <= Decimal(1) or trust_score.as_tuple().exponent < -2:
        raise SourceConfigError(
            f"{where}: trust_score {raw_score!r} must be between 0 and 1, to two places"
        )

    topics = entry["topics"]
    if (
        not isinstance(topics, list)
        or not topics
        or not all(isinstance(topic, str) and topic.strip() for topic in topics)
    ):
        raise SourceConfigError(f"{where}: topics must be a non-empty list of strings")

    enabled = entry.get("enabled", True)
    if not isinstance(enabled, bool):
        raise SourceConfigError(f"{where}: enabled must be true or false, got {enabled!r}")

    primary_only = entry.get("primary_only", False)
    if not isinstance(primary_only, bool):
        raise SourceConfigError(
            f"{where}: primary_only must be true or false, got {primary_only!r}"
        )

    publisher = entry.get("publisher")
    if publisher is not None and (not isinstance(publisher, str) or not publisher.strip()):
        raise SourceConfigError(f"{where}: publisher must be a non-empty string")

    return SourceSpec(
        name=name,
        kind=kind,
        source_class=source_class,
        url=url,
        trust_score=trust_score,
        topics=tuple(topics),
        enabled=enabled,
        publisher=publisher,
        primary_only=primary_only,
    )


def parse_sources(document: str) -> list[SourceSpec]:
    """Validate an allowlist document. Raises :class:`SourceConfigError`."""
    loaded = yaml.safe_load(document)
    if not isinstance(loaded, dict) or not isinstance(loaded.get("sources"), list):
        raise SourceConfigError("expected a top-level 'sources:' list")

    specs = [_spec(index, entry) for index, entry in enumerate(loaded["sources"])]

    # Two entries for one feed would count it twice toward corroboration, which
    # is exactly the laundering section 3 rule 5 exists to stop.
    for field_name in ("name", "url"):
        seen: set[str] = set()
        for spec in specs:
            value = getattr(spec, field_name)
            if value is None:
                continue
            if value in seen:
                raise SourceConfigError(f"duplicate {field_name}: {value}")
            seen.add(value)

    return specs


def load_sources(path: Path = DEFAULT_PATH) -> list[SourceSpec]:
    """Read and validate the allowlist file."""
    return parse_sources(path.read_text(encoding="utf-8"))


# ── Checking ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class CheckResult:
    """Whether one enabled source would give ingest something tonight."""

    spec: SourceSpec
    items: int = 0
    error: str | None = None
    # When the feed's newest dated entry was published; None if no entry has a date.
    newest: dt.datetime | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


async def check_sources(
    specs: Sequence[SourceSpec],
    client: httpx.AsyncClient,
    *,
    retry: RetryPolicy = DEFAULT_RETRY,
    concurrency: int = MAX_CONCURRENCY,
    max_age_days: int | None = None,
    now: dt.datetime | None = None,
) -> list[CheckResult]:
    """Fetch every enabled source once and report which ones yield items.

    A pass is exactly what ingest needs: a 200 whose body parses to at least one
    item. A 200 with nothing in it passes ingest's reachability test but would
    contribute nothing, so here it fails. Disabled and email sources are not
    fetched and not reported.

    The requests are unconditional — no stored ``etag`` is sent — so a 304 can
    only mean a server that answers 304 to everything, and is a failure.
    """
    results: dict[int, CheckResult] = {}
    to_fetch: list[Source] = []

    for index, spec in enumerate(specs):
        if not spec.enabled or spec.kind == "email":
            continue
        if spec.kind not in FETCHABLE_KINDS:
            # Ingest's query filters on FETCHABLE_KINDS, so this source would be
            # skipped every night without a single log line. Say so here.
            results[index] = CheckResult(
                spec, error=f"ingest does not fetch kind {spec.kind!r} yet"
            )
            continue
        assert spec.url is not None  # _spec guarantees it for every non-email kind
        to_fetch.append(Source(id=index, name=spec.name, url=spec.url))

    now = now or dt.datetime.now(dt.UTC)
    fetched = await fetch_all(client, to_fetch, retry=retry, concurrency=concurrency)
    for index, outcome in fetched.items():
        spec = specs[index]
        match outcome:
            case Fetched(body=body):
                parsed = parse_feed(body)
                dates = [item.published_at for item in parsed if item.published_at]
                newest = max(dates) if dates else None
                error = None if parsed else "200 but no parseable items"
                if error is None and max_age_days is not None:
                    error = _stale(newest, now, max_age_days)
                results[index] = CheckResult(spec, items=len(parsed), error=error, newest=newest)
            case NotModified():
                results[index] = CheckResult(spec, error="304 to an unconditional request")
            case Failed(error=error):
                results[index] = CheckResult(spec, error=error)

    return [results[index] for index in sorted(results)]


def _stale(newest: dt.datetime | None, now: dt.datetime, max_age_days: int) -> str | None:
    """Why a feed fails ``--max-age-days``: nothing dated, or nothing recent enough."""
    if newest is None:
        return "no dated entries"
    age = _age_days(newest, now)
    if age > max_age_days:
        return f"newest entry is {age:.1f} days old (limit {max_age_days})"
    return None


def _age_days(newest: dt.datetime, now: dt.datetime) -> float:
    if newest.tzinfo is None:
        newest = newest.replace(tzinfo=dt.UTC)
    return (now - newest).total_seconds() / 86400


# ── Syncing ─────────────────────────────────────────────────────────────────


class SyncError(ValueError):
    """The sync was asked to do something the file does not support."""


# Matched by name (UNIQUE since migration 0002). The fetch state — etag,
# last_modified, last_ok_at, fail_count — is ingest's, so it is never in SET.
#
# ``enabled`` is the file's word only while the row is healthy. Ingest disables
# a source after FAILURES_BEFORE_DISABLE straight failures, which the file has
# no way to know about; taking ``enabled: true`` at its word would resurrect
# every dead feed on every deploy. Re-enabling one is ``--reenable NAME``.
#
# The WHERE makes an unchanged entry a no-op rather than a rewrite, which is
# what lets a second sync report — and be asserted to make — zero changes.
_UPSERT_SOURCE = text("""
    INSERT INTO sources AS s (name, kind, class, url, trust_score, topics, enabled, publisher,
                              primary_only)
    VALUES (:name, :kind, :class, :url, :trust_score, :topics, :enabled, :publisher,
            :primary_only)
    ON CONFLICT (name) DO UPDATE
    SET kind = excluded.kind,
        class = excluded.class,
        url = excluded.url,
        trust_score = excluded.trust_score,
        topics = excluded.topics,
        publisher = excluded.publisher,
        primary_only = excluded.primary_only,
        enabled = excluded.enabled AND s.fail_count < :limit
    WHERE (s.kind, s.class, s.url, s.trust_score, s.topics, s.publisher, s.primary_only,
           s.enabled)
          IS DISTINCT FROM
          (excluded.kind, excluded.class, excluded.url, excluded.trust_score, excluded.topics,
           excluded.publisher, excluded.primary_only, excluded.enabled AND s.fail_count < :limit)
    RETURNING (xmax = 0) AS inserted
""")

# Never DELETE: raw_items references sources and is append-only, so a source
# dropped from the file keeps its row and its history, switched off.
_DISABLE_REMOVED = text("""
    UPDATE sources
    SET enabled = false
    WHERE enabled AND NOT (name = ANY(:names))
    RETURNING name
""")

_REENABLE = text("""
    UPDATE sources
    SET fail_count = 0
    WHERE name = ANY(:names) AND fail_count <> 0
    RETURNING name
""")

_HELD_OFF = text("""
    SELECT name, fail_count
    FROM sources
    WHERE name = ANY(:names) AND NOT enabled
    ORDER BY name
""")


@dataclass(frozen=True)
class SyncReport:
    """What one sync changed, by source name."""

    inserted: tuple[str, ...] = ()
    updated: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    reenabled: tuple[str, ...] = ()
    # Enabled in the file, left disabled because ingest gave up on them.
    held_off: tuple[tuple[str, int], ...] = ()

    @property
    def changed(self) -> int:
        return len(self.inserted) + len(self.updated) + len(self.removed) + len(self.reenabled)


def sync_sources(
    conn: Connection, specs: Sequence[SourceSpec], *, reenable: Collection[str] = ()
) -> SyncReport:
    """Make ``sources`` match the allowlist, without touching ingest's state.

    ``reenable`` names auto-disabled sources to give another chance: their
    ``fail_count`` goes back to zero, so the upsert switches them back on.
    """
    if not specs:
        # Every row would be disabled as "removed from the file". An empty
        # allowlist is far likelier to be a mistake than an intent.
        raise SyncError("the allowlist has no sources; refusing to disable every row")

    by_name = {spec.name: spec for spec in specs}
    for name in reenable:
        if name not in by_name:
            raise SyncError(f"--reenable {name}: no source by that name in the allowlist")
        if not by_name[name].enabled:
            raise SyncError(f"--reenable {name}: the allowlist itself says enabled: false")

    reenabled = conn.execute(_REENABLE, {"names": list(reenable)}).scalars().all()

    inserted: list[str] = []
    updated: list[str] = []
    for spec in specs:
        row = conn.execute(
            _UPSERT_SOURCE,
            {
                "name": spec.name,
                "kind": spec.kind,
                "class": spec.source_class,
                "url": spec.url,
                "trust_score": spec.trust_score,
                "topics": list(spec.topics),
                "enabled": spec.enabled,
                "publisher": spec.publisher,
                "primary_only": spec.primary_only,
                "limit": FAILURES_BEFORE_DISABLE,
            },
        ).scalar()
        if row is not None:
            (inserted if row else updated).append(spec.name)

    removed = conn.execute(_DISABLE_REMOVED, {"names": list(by_name)}).scalars().all()
    wanted_on = [spec.name for spec in specs if spec.enabled]
    held_off = conn.execute(_HELD_OFF, {"names": wanted_on}).tuples().all()

    return SyncReport(
        inserted=tuple(inserted),
        updated=tuple(updated),
        removed=tuple(sorted(removed)),
        reenabled=tuple(sorted(reenabled)),
        held_off=tuple((name, fail_count) for name, fail_count in held_off),
    )


def _sync_report(report: SyncReport) -> str:
    lines = [f"inserted  {name}" for name in report.inserted]
    lines += [f"updated   {name}" for name in report.updated]
    lines += [f"disabled  {name} (no longer in the allowlist)" for name in report.removed]
    lines += [f"reenabled {name}" for name in report.reenabled]
    lines += [
        f"held off  {name} (auto-disabled after {fail_count} failures; --reenable {name!r})"
        for name, fail_count in report.held_off
    ]
    lines.append(
        f"\n{report.changed} rows changed: {len(report.inserted)} inserted, "
        f"{len(report.updated)} updated, {len(report.removed)} disabled, "
        f"{len(report.reenabled)} reenabled"
    )
    return "\n".join(lines)


@contextmanager
def _begin() -> Iterator[Connection]:
    """One transaction for the whole sync: the table never holds half a file."""
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.begin() as conn:
            yield conn
    finally:
        engine.dispose()


def _sync(path: Path, reenable: Sequence[str], topics_path: Path | None = None) -> int:
    # Imported here: topics imports this module for the allowlist.
    from earbrief.topics import TopicsError, load_topics, sync_topics

    try:
        specs = load_sources(path)
    except (OSError, SourceConfigError) as exc:
        print(f"{path}: {exc}", file=sys.stderr)
        return 2

    # An invalid catalog stops the sync before anything is written; a missing one is skipped.
    topics = None
    # Default: topics.yaml beside the allowlist (config/topics.yaml for the checked-in one).
    topics_path = topics_path or path.parent / TOPICS_PATH.name
    if topics_path.exists():
        try:
            topics = load_topics(topics_path, specs)
        except (OSError, TopicsError) as exc:
            print(f"{topics_path}: {exc}", file=sys.stderr)
            return 2
    else:
        log.info("topics: %s does not exist; catalog skipped", topics_path)
        print(f"topics: {topics_path} does not exist; catalog skipped")

    topics_line = None
    try:
        with _begin() as conn:
            report = sync_sources(conn, specs, reenable=reenable)
            if topics is not None:
                topics_line = sync_topics(conn, topics).line
    except (SyncError, TopicsError) as exc:
        print(exc, file=sys.stderr)
        return 2
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        # The transaction rolled back: nothing changed. One line, not a traceback.
        reason = str(getattr(exc, "orig", None) or exc).strip().splitlines()[0]
        print(f"sync failed, nothing changed: {type(exc).__name__}: {reason}", file=sys.stderr)
        return 2

    print(_sync_report(report))
    if topics_line:
        print(topics_line)
    return 0


def _newest(newest: dt.datetime | None, now: dt.datetime) -> str:
    return "undated" if newest is None else f"{_age_days(newest, now):.1f}d ago"


def _report(results: Sequence[CheckResult], now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now(dt.UTC)
    width = max((len(result.spec.name) for result in results), default=0)
    lines = []
    for result in results:
        status = f"ok    {result.items:>4} items" if result.ok else f"FAIL  {result.error}"
        if result.ok or result.newest:
            status += f"  newest {_newest(result.newest, now)}"
        lines.append(f"{result.spec.name:<{width}}  {status}")
    failed = sum(not result.ok for result in results)
    lines.append(f"\n{len(results) - failed} of {len(results)} enabled sources ok")
    return "\n".join(lines)


async def _check(path: Path, max_age_days: int | None = None) -> int:
    try:
        specs = load_sources(path)
    except (OSError, SourceConfigError) as exc:
        print(f"{path}: {exc}", file=sys.stderr)
        return 2

    async with new_client() as client:
        results = await check_sources(specs, client, max_age_days=max_age_days)

    print(_report(results))
    if not results:
        print("no enabled sources to check", file=sys.stderr)
        return 1
    return 0 if all(result.ok for result in results) else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m earbrief.sources")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="fetch every enabled source and report")
    check.add_argument("--config", type=Path, default=DEFAULT_PATH, help="allowlist file")
    check.add_argument(
        "--max-age-days",
        type=int,
        default=None,
        metavar="N",
        help="also fail a feed whose newest dated entry is older than N days, or has no dates",
    )
    sync = commands.add_parser("sync", help="load the allowlist into the sources table")
    sync.add_argument("--config", type=Path, default=DEFAULT_PATH, help="allowlist file")
    sync.add_argument(
        "--topics",
        type=Path,
        default=None,
        help="topic catalog file (default: topics.yaml beside --config; skipped if missing)",
    )
    sync.add_argument(
        "--reenable",
        action="append",
        default=[],
        metavar="NAME",
        help="reset an auto-disabled source's failures so it is fetched again (repeatable)",
    )
    args = parser.parse_args(argv)

    if args.command == "check":
        return anyio.run(_check, args.config, args.max_age_days)
    if args.command == "sync":
        return _sync(args.config, args.reenable, args.topics)
    raise AssertionError(f"unhandled command {args.command}")  # argparse rejects others


if __name__ == "__main__":
    sys.exit(main())

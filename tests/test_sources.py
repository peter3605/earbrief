"""The allowlist file and ``python -m earbrief.sources check``.

The checked-in ``config/sources.yaml`` is tested as data: it must load, satisfy
the real ``sources`` table's constraints, and use only topics from
``config/interests.md``. The check command is tested against an
``httpx.MockTransport`` serving the recorded fixtures, so nothing here touches
the network — the live run is the command itself. The sync is tested against
the real Postgres, inside the rolled-back ``conn``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import yaml
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from earbrief import sources as sources_module
from earbrief.ingest import FAILURES_BEFORE_DISABLE, USER_AGENT, RetryPolicy, new_client
from earbrief.sources import (
    DEFAULT_PATH,
    SourceConfigError,
    SourceSpec,
    SyncError,
    SyncReport,
    check_sources,
    load_sources,
    main,
    parse_sources,
    sync_sources,
)

FIXTURES = Path(__file__).parent / "fixtures"
INTERESTS = DEFAULT_PATH.parent / "interests.md"

NO_RETRY = RetryPolicy(attempts=1, backoff_s=0.0)

GOOD_FEED = "https://good.example/feed"
EMPTY_FEED = "https://empty.example/feed"
MISSING_FEED = "https://missing.example/feed"

EMPTY_RSS = b'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title></channel></rss>'


def entry(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "name": "Example",
        "kind": "rss",
        "class": "outlet",
        "url": GOOD_FEED,
        "trust_score": 0.80,
        "topics": ["world news"],
    }
    base.update(overrides)
    return base


def document(*entries: dict[str, object]) -> str:
    return yaml.safe_dump({"sources": list(entries)})


# ── The checked-in allowlist ────────────────────────────────────────────────


def test_the_allowlist_loads_with_at_least_ten_enabled_sources() -> None:
    specs = load_sources()

    assert len([spec for spec in specs if spec.enabled]) >= 10


def test_every_allowlist_topic_comes_from_the_interests_file() -> None:
    section = INTERESTS.read_text(encoding="utf-8").split("## Topics", 1)[1].split("\n## ", 1)[0]
    # "- DC-area traffic (see note below)" lists the topic, not the parenthetical.
    known = {
        re.sub(r"\s*\(.*\)$", "", line[2:].strip())
        for line in section.splitlines()
        if line.startswith("- ")
    }

    used = {topic for spec in load_sources() for topic in spec.topics}

    assert used <= known, f"topics not in interests.md: {sorted(used - known)}"


def test_every_allowlist_entry_satisfies_the_sources_table(conn: Connection) -> None:
    # The loader restates the table's CHECK constraints; syncing the real file
    # into the real table is what proves the restatement has not drifted.
    specs = load_sources()

    report = sync_sources(conn, specs)

    assert len(report.inserted) == len(specs)
    stored = conn.execute(text("SELECT count(*) FROM sources")).scalar_one()
    assert stored == len(specs)


def test_syncing_the_allowlist_twice_changes_nothing_the_second_time(conn: Connection) -> None:
    sync_sources(conn, load_sources())

    again = sync_sources(conn, load_sources())

    assert again.changed == 0
    assert again == SyncReport()


SPORTS_CORROBORATORS = (
    "New York Post NFL",
    "New York Post NBA",
    "New York Post NHL",
    "Pro Football Talk",
)


def test_sync_adds_the_sports_corroborating_outlets_and_a_second_sync_changes_nothing(
    conn: Connection,
) -> None:
    """EAR-38: ESPN alone is below the single-source bar, so a second outlet is listed."""
    first = sync_sources(conn, load_sources())

    assert set(SPORTS_CORROBORATORS) <= set(first.inserted)
    for name in SPORTS_CORROBORATORS:
        row = stored(conn, name)
        assert row["class"] == "outlet"
        assert str(row["trust_score"]) == "0.80"
        assert row["enabled"] is True
    assert str(stored(conn, "ESPN NFL")["trust_score"]) == "0.80"
    assert sync_sources(conn, load_sources()) == SyncReport()


def test_sync_writes_the_publisher_and_a_second_sync_changes_nothing(conn: Connection) -> None:
    """docs/decisions/0001: feeds of one outlet share a publisher; single-feed ones have none."""
    sync_sources(conn, load_sources())

    assert stored(conn, "ESPN NFL")["publisher"] == "ESPN"
    assert stored(conn, "ESPN NBA")["publisher"] == "ESPN"
    assert stored(conn, "Pro Football Talk")["publisher"] == "NBC Sports"
    assert stored(conn, "The Guardian World")["publisher"] == "The Guardian"  # EAR-73
    assert stored(conn, "Ars Technica")["publisher"] is None
    assert sync_sources(conn, load_sources()) == SyncReport()


def test_a_changed_publisher_is_an_update(conn: Connection) -> None:
    (spec,) = parse_sources(document(entry(publisher="Example Media")))
    sync_sources(conn, [spec])
    (changed,) = parse_sources(document(entry(publisher="Other Media")))

    assert sync_sources(conn, [changed]).updated == ("Example",)
    assert stored(conn, "Example")["publisher"] == "Other Media"


def test_a_blank_publisher_is_rejected() -> None:
    with pytest.raises(SourceConfigError, match="publisher must be a non-empty string"):
        parse_sources(document(entry(publisher="  ")))


# ── Validation ──────────────────────────────────────────────────────────────


def test_a_valid_entry_parses_into_a_spec() -> None:
    (spec,) = parse_sources(document(entry(trust_score=0.8)))

    assert spec.source_class == "outlet"
    assert str(spec.trust_score) == "0.8"  # not 0.8000000000000000444...
    assert spec.topics == ("world news",)
    assert spec.enabled is True


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"class": "blog"}, "class 'blog'"),
        ({"kind": "atom"}, "kind 'atom'"),
        ({"trust_score": 1.5}, "between 0 and 1"),
        ({"trust_score": 0.805}, "two places"),
        ({"trust_score": "high"}, "not a number"),
        ({"url": "http://insecure.example/feed"}, "https://"),
        ({"kind": "email"}, "email source has no url"),
        ({"topics": []}, "non-empty list"),
        ({"enabeld": False}, "unknown key(s) enabeld"),
        ({"enabled": "no"}, "true or false"),
    ],
)
def test_a_malformed_entry_is_rejected_by_name(overrides: dict[str, object], message: str) -> None:
    with pytest.raises(SourceConfigError, match=re.escape(message)) as raised:
        parse_sources(document(entry(**overrides)))

    assert "(Example)" in str(raised.value)


def test_a_missing_field_is_named() -> None:
    bad = entry()
    del bad["trust_score"]

    with pytest.raises(SourceConfigError, match="missing trust_score"):
        parse_sources(document(bad))


def test_an_email_source_needs_no_url() -> None:
    (spec,) = parse_sources(document(entry(kind="email", url=None, **{"class": "newsletter"})))

    assert spec.url is None


@pytest.mark.parametrize("field", ["name", "url"])
def test_the_same_feed_cannot_be_listed_twice(field: str) -> None:
    first = entry(name="One", url="https://one.example/feed")
    second = entry(name="Two", url="https://two.example/feed")
    second[field] = first[field]

    with pytest.raises(SourceConfigError, match=f"duplicate {field}"):
        parse_sources(document(first, second))


# ── Checking ────────────────────────────────────────────────────────────────


class Feeds:
    """Serves a body or a status per URL and remembers what was asked for."""

    def __init__(self, routes: dict[str, bytes | int]) -> None:
        self.routes = routes
        self.requested: list[str] = []

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requested.append(str(request.url))
        route = self.routes[str(request.url)]
        if isinstance(route, int):
            return httpx.Response(route)
        return httpx.Response(200, content=route)


def spec(name: str, url: str | None, **overrides: object) -> SourceSpec:
    (parsed,) = parse_sources(document(entry(name=name, url=url, **overrides)))
    return parsed


ROUTES: dict[str, bytes | int] = {
    GOOD_FEED: (FIXTURES / "guardian_world.xml").read_bytes(),
    EMPTY_FEED: EMPTY_RSS,
    MISSING_FEED: 404,
}


@pytest.mark.anyio
async def test_a_source_passes_only_with_items_to_give() -> None:
    feeds = Feeds(ROUTES)
    specs = [
        spec("Good", GOOD_FEED),
        spec("Empty", EMPTY_FEED),
        spec("Missing", MISSING_FEED),
    ]

    async with feeds.client() as client:
        results = await check_sources(specs, client, retry=NO_RETRY)

    by_name = {result.spec.name: result for result in results}
    assert by_name["Good"].ok
    assert by_name["Good"].items > 0
    assert by_name["Empty"].error == "200 but no parseable items"
    assert by_name["Missing"].error == "HTTP 404"


@pytest.mark.anyio
async def test_disabled_email_and_unfetchable_sources_are_never_requested() -> None:
    feeds = Feeds(ROUTES)
    specs = [
        spec("Off", GOOD_FEED, enabled=False),
        spec("Inbox", None, kind="email", **{"class": "newsletter"}),
        spec("Sitemap", "https://sitemap.example/sitemap.xml", kind="sitemap"),
    ]

    async with feeds.client() as client:
        results = await check_sources(specs, client, retry=NO_RETRY)

    assert feeds.requested == []
    # Off and Inbox are silent by design; the sitemap would be silently skipped
    # by ingest, so the check is where it gets said out loud.
    assert [(result.spec.name, result.error) for result in results] == [
        ("Sitemap", "ingest does not fetch kind 'sitemap' yet")
    ]


def test_the_check_sends_the_agent_ingest_sends() -> None:
    assert new_client().headers["User-Agent"] == USER_AGENT


# ── The command ─────────────────────────────────────────────────────────────


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> Feeds:
    feeds = Feeds(ROUTES)
    monkeypatch.setattr(sources_module, "new_client", feeds.client)
    return feeds


def write(tmp_path: Path, *entries: dict[str, object]) -> str:
    path = tmp_path / "sources.yaml"
    path.write_text(document(*entries), encoding="utf-8")
    return str(path)


def test_the_command_exits_zero_when_every_source_has_items(
    served: Feeds, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = write(tmp_path, entry(name="Good", url=GOOD_FEED))

    assert main(["check", "--config", config]) == 0
    assert "1 of 1 enabled sources ok" in capsys.readouterr().out


def test_the_command_exits_one_when_any_source_fails(
    served: Feeds, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = write(
        tmp_path,
        entry(name="Good", url=GOOD_FEED),
        entry(name="Missing", url=MISSING_FEED),
    )

    assert main(["check", "--config", config]) == 1
    out = capsys.readouterr().out
    assert "FAIL  HTTP 404" in out
    assert "1 of 2 enabled sources ok" in out


def test_the_command_exits_two_on_a_malformed_file(
    served: Feeds, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = write(tmp_path, entry(**{"class": "blog"}))

    assert main(["check", "--config", config]) == 2
    assert "class 'blog'" in capsys.readouterr().err
    assert served.requested == []


# ── Syncing ─────────────────────────────────────────────────────────────────


def stored(conn: Connection, name: str) -> dict[str, object]:
    return dict(
        conn.execute(
            text("""
                SELECT id, kind, class, url, trust_score, topics, enabled, publisher,
                       etag, last_modified, last_ok_at, fail_count
                FROM sources WHERE name = :name
            """),
            {"name": name},
        )
        .mappings()
        .one()
    )


def specs(*entries: dict[str, object]) -> list[SourceSpec]:
    return parse_sources(document(*entries))


def fetched_once(conn: Connection, name: str, *, fail_count: int = 0, enabled: bool = True) -> None:
    """Give a row the fetch state ingest would have left on it."""
    conn.execute(
        text("""
            UPDATE sources
            SET etag = 'W/"abc"', last_modified = 'Tue, 27 Oct 2026 04:00:00 GMT',
                last_ok_at = '2026-10-27T04:00:00Z', fail_count = :fail_count,
                enabled = :enabled
            WHERE name = :name
        """),
        {"name": name, "fail_count": fail_count, "enabled": enabled},
    )


def test_a_new_entry_inserts_a_row(conn: Connection) -> None:
    report = sync_sources(conn, specs(entry(name="Example")))

    assert report.inserted == ("Example",)
    row = stored(conn, "Example")
    assert row["class"] == "outlet"
    assert row["url"] == GOOD_FEED
    assert str(row["trust_score"]) == "0.80"
    assert row["topics"] == ["world news"]
    assert row["enabled"] is True
    assert row["fail_count"] == 0


@pytest.mark.parametrize(
    ("change", "column", "expected"),
    [
        ({"trust_score": 0.65}, "trust_score", Decimal("0.65")),
        ({"topics": ["tech", "AI"]}, "topics", ["tech", "AI"]),
        ({"url": "https://moved.example/feed"}, "url", "https://moved.example/feed"),
        ({"class": "primary"}, "class", "primary"),
    ],
)
def test_an_edited_entry_updates_its_row_in_place_and_keeps_fetch_state(
    conn: Connection, change: dict[str, object], column: str, expected: object
) -> None:
    sync_sources(conn, specs(entry(name="Example")))
    fetched_once(conn, "Example", fail_count=2)
    before = stored(conn, "Example")

    report = sync_sources(conn, specs(entry(name="Example", **change)))

    assert report.updated == ("Example",)
    after = stored(conn, "Example")
    assert after[column] == expected
    # Same row, so raw_items.source_id still points at this source's history.
    assert after["id"] == before["id"]
    for owned_by_ingest in ("etag", "last_modified", "last_ok_at", "fail_count"):
        assert after[owned_by_ingest] == before[owned_by_ingest], owned_by_ingest


def test_an_entry_removed_from_the_file_is_disabled_not_deleted(conn: Connection) -> None:
    sync_sources(conn, specs(entry(name="Kept"), entry(name="Dropped", url=EMPTY_FEED)))
    dropped_id = stored(conn, "Dropped")["id"]

    report = sync_sources(conn, specs(entry(name="Kept")))

    assert report.removed == ("Dropped",)
    assert stored(conn, "Dropped")["id"] == dropped_id
    assert stored(conn, "Dropped")["enabled"] is False
    assert stored(conn, "Kept")["enabled"] is True
    # And it stays that way: it is already off, so a re-run has nothing to do.
    assert sync_sources(conn, specs(entry(name="Kept"))).changed == 0


def test_an_auto_disabled_source_stays_disabled_while_the_file_says_enabled(
    conn: Connection,
) -> None:
    sync_sources(conn, specs(entry(name="Dead")))
    fetched_once(conn, "Dead", fail_count=FAILURES_BEFORE_DISABLE, enabled=False)

    report = sync_sources(conn, specs(entry(name="Dead", enabled=True)))

    assert report.changed == 0
    assert report.held_off == (("Dead", FAILURES_BEFORE_DISABLE),)
    assert stored(conn, "Dead")["enabled"] is False
    assert stored(conn, "Dead")["fail_count"] == FAILURES_BEFORE_DISABLE


def test_an_auto_disabled_source_stays_disabled_through_an_edit(conn: Connection) -> None:
    # A moved feed is the likeliest reason a source died, and the likeliest edit
    # to follow. The edit lands; switching it back on is still a separate act.
    sync_sources(conn, specs(entry(name="Dead")))
    fetched_once(conn, "Dead", fail_count=FAILURES_BEFORE_DISABLE, enabled=False)

    report = sync_sources(conn, specs(entry(name="Dead", url="https://moved.example/feed")))

    assert report.updated == ("Dead",)
    assert stored(conn, "Dead")["url"] == "https://moved.example/feed"
    assert stored(conn, "Dead")["enabled"] is False


def test_reenable_resets_failures_and_switches_the_source_back_on(conn: Connection) -> None:
    sync_sources(conn, specs(entry(name="Dead")))
    fetched_once(conn, "Dead", fail_count=FAILURES_BEFORE_DISABLE, enabled=False)

    report = sync_sources(conn, specs(entry(name="Dead")), reenable=["Dead"])

    assert report.reenabled == ("Dead",)
    assert report.updated == ("Dead",)
    assert report.held_off == ()
    assert stored(conn, "Dead")["enabled"] is True
    assert stored(conn, "Dead")["fail_count"] == 0


@pytest.mark.parametrize(
    ("entries", "name", "message"),
    [
        ((entry(name="Example"),), "Typo", "no source by that name"),
        ((entry(name="Example", enabled=False),), "Example", "says enabled: false"),
    ],
)
def test_reenable_refuses_what_the_file_does_not_want_on(
    conn: Connection, entries: tuple[dict[str, object], ...], name: str, message: str
) -> None:
    with pytest.raises(SyncError, match=message):
        sync_sources(conn, specs(*entries), reenable=[name])


def test_the_file_can_switch_a_healthy_source_off_and_on(conn: Connection) -> None:
    sync_sources(conn, specs(entry(name="Example")))

    off = sync_sources(conn, specs(entry(name="Example", enabled=False)))
    assert off.updated == ("Example",)
    assert stored(conn, "Example")["enabled"] is False

    on = sync_sources(conn, specs(entry(name="Example", enabled=True)))
    assert on.updated == ("Example",)
    assert stored(conn, "Example")["enabled"] is True


def test_an_empty_allowlist_is_refused_rather_than_disabling_everything(
    conn: Connection,
) -> None:
    sync_sources(conn, specs(entry(name="Example")))

    with pytest.raises(SyncError, match="no sources"):
        sync_sources(conn, [])

    assert stored(conn, "Example")["enabled"] is True


def test_two_rows_cannot_share_a_name(conn: Connection) -> None:
    sync_sources(conn, specs(entry(name="Example")))

    with pytest.raises(IntegrityError, match="sources_name_key"):
        conn.execute(
            text("""
                INSERT INTO sources (name, kind, class, url, trust_score)
                VALUES ('Example', 'rss', 'outlet', 'https://other.example/feed', 0.5)
            """)
        )


@pytest.fixture
def in_test_transaction(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> Connection:
    """Point the command's transaction at the test's, so its writes roll back too."""

    @contextmanager
    def begin() -> Iterator[Connection]:
        yield conn

    monkeypatch.setattr(sources_module, "_begin", begin)
    return conn


def test_the_sync_command_reports_changes_then_none(
    in_test_transaction: Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = write(tmp_path, entry(name="Good", url=GOOD_FEED))

    assert main(["sync", "--config", config]) == 0
    assert "1 rows changed: 1 inserted" in capsys.readouterr().out

    assert main(["sync", "--config", config]) == 0
    assert "0 rows changed" in capsys.readouterr().out


def test_the_sync_command_exits_two_on_a_bad_reenable(
    in_test_transaction: Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = write(tmp_path, entry(name="Good", url=GOOD_FEED))

    assert main(["sync", "--config", config, "--reenable", "Typo"]) == 2
    assert "no source by that name" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("prefix", "publisher"),
    [
        ("ESPN ", "ESPN"),
        ("New York Post ", "New York Post"),
        ("BBC ", "BBC"),
        ("NPR ", "NPR"),
        ("CNBC ", "CNBC"),
    ],
)
def test_every_feed_of_a_multi_feed_publisher_names_that_publisher(
    prefix: str, publisher: str
) -> None:
    """docs/decisions/0001: a missing publisher on one feed would let it count as its own outlet."""
    feeds = [spec for spec in load_sources() if spec.name.startswith(prefix)]

    assert len(feeds) >= 2
    assert {spec.publisher for spec in feeds} == {publisher}


# ── check --max-age-days (EAR-51) ───────────────────────────────────────────


def dated_feed(*published: str | None) -> bytes:
    items = "".join(
        f"<item><title>T{n}</title><link>https://x.example/{n}</link><guid>g{n}</guid>"
        + (f"<pubDate>{date}</pubDate>" if date else "")
        + "</item>"
        for n, date in enumerate(published)
    )
    return (
        '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>'
        + items
        + "</channel></rss>"
    ).encode()


def rfc822(days_ago: float) -> str:
    import datetime as dt
    from email.utils import format_datetime

    return format_datetime(dt.datetime.now(dt.UTC) - dt.timedelta(days=days_ago))


AGE_ROUTES: dict[str, bytes | int] = {
    "https://fresh.example/f": dated_feed(rfc822(1), rfc822(40)),
    "https://stale.example/f": dated_feed(rfc822(30), rfc822(60)),
    "https://undated.example/f": dated_feed(None, None),
}


@pytest.fixture
def aged(monkeypatch: pytest.MonkeyPatch) -> Feeds:
    feeds = Feeds(AGE_ROUTES)
    monkeypatch.setattr(sources_module, "new_client", feeds.client)
    return feeds


def aged_config(tmp_path: Path, *names: str) -> str:
    return write(tmp_path, *(entry(name=n, url=f"https://{n}.example/f") for n in names))


def test_check_without_max_age_ignores_how_old_a_feed_is(
    aged: Feeds, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = aged_config(tmp_path, "fresh", "stale", "undated")

    assert main(["check", "--config", config]) == 0
    out = capsys.readouterr().out
    assert "3 of 3 enabled sources ok" in out
    assert "newest 1.0d ago" in out and "newest undated" in out


def test_check_with_max_age_passes_a_fresh_feed(
    aged: Feeds, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = aged_config(tmp_path, "fresh")

    assert main(["check", "--config", config, "--max-age-days", "14"]) == 0
    assert "1 of 1 enabled sources ok" in capsys.readouterr().out


def test_check_with_max_age_fails_a_stale_feed(
    aged: Feeds, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = aged_config(tmp_path, "fresh", "stale")

    assert main(["check", "--config", config, "--max-age-days", "14"]) == 1
    out = capsys.readouterr().out
    assert "30.0 days old (limit 14)" in out
    assert "1 of 2 enabled sources ok" in out


def test_check_with_max_age_fails_an_undated_feed(
    aged: Feeds, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = aged_config(tmp_path, "undated")

    assert main(["check", "--config", config, "--max-age-days", "14"]) == 1
    assert "FAIL  no dated entries" in capsys.readouterr().out

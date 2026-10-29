"""The allowlist file and ``python -m earbrief.sources check``.

The checked-in ``config/sources.yaml`` is tested as data: it must load, satisfy
the real ``sources`` table's constraints, and use only topics from
``config/interests.md``. The check command is tested against an
``httpx.MockTransport`` serving the recorded fixtures, so nothing here touches
the network — the live run is the command itself.
"""

from __future__ import annotations

import re
from pathlib import Path

import httpx
import pytest
import yaml
from sqlalchemy import Connection, text

from earbrief import sources as sources_module
from earbrief.ingest import USER_AGENT, RetryPolicy, new_client
from earbrief.sources import (
    DEFAULT_PATH,
    SourceConfigError,
    SourceSpec,
    check_sources,
    load_sources,
    main,
    parse_sources,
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
    # The loader restates the table's CHECK constraints; inserting the real file
    # into the real table is what proves the restatement has not drifted.
    for spec in load_sources():
        conn.execute(
            text("""
                INSERT INTO sources (name, kind, class, url, trust_score, topics, enabled)
                VALUES (:name, :kind, :class, :url, :trust_score, :topics, :enabled)
            """),
            {
                "name": spec.name,
                "kind": spec.kind,
                "class": spec.source_class,
                "url": spec.url,
                "trust_score": spec.trust_score,
                "topics": list(spec.topics),
                "enabled": spec.enabled,
            },
        )

    stored = conn.execute(text("SELECT count(*) FROM sources")).scalar_one()
    assert stored >= len(load_sources())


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

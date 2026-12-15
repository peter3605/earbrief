"""The staging check's commands (EAR-64, docs/specs/staging.md): reset, probe, alert.

Covers: reset refuses without EARBRIEF_STAGING=1 or for a database not ending ``_staging``, and
(against a throwaway ``*_staging`` database, never the test database's own schema) empties the
schema and AUDIO_DIR; probe passes on a feed with the date's audio and fails with one line for
each missing piece, never printing the token; alert sends one push, exit 2 without a topic.
HTTP is mocked; sleeps and the clock are injected.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from earbrief import staging
from earbrief.db import database_url
from earbrief.publish import episode_title

TOKEN = "tok-SECRET-feed-token"
DAY = dt.date(2026, 12, 9)


# --- reset -----------------------------------------------------------------


def test_refusal_rule() -> None:
    ok = {"EARBRIEF_STAGING": "1"}
    assert staging.refusal(ok, "postgresql+psycopg://u:p@h/earbrief_staging") is None
    assert staging.refusal({}, "postgresql+psycopg://u:p@h/earbrief_staging")
    assert staging.refusal({"EARBRIEF_STAGING": "0"}, "postgresql://u:p@h/earbrief_staging")
    assert staging.refusal(ok, "postgresql://u:p@h/earbrief")
    assert staging.refusal(ok, "postgresql://u:p@h/earbrief_staging_old")
    assert staging.refusal(ok, "postgresql://u:p@h/staging")  # ends in "staging", not "_staging"


def test_reset_refuses_without_flag_and_runs_no_sql(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:pw@h/earbrief_staging")
    monkeypatch.delenv("EARBRIEF_STAGING", raising=False)

    def boom(*a: object, **k: object) -> None:
        raise AssertionError("an engine was created")

    monkeypatch.setattr(staging, "create_engine", boom)
    assert staging.main(["reset"]) == 2
    assert "pw" not in capsys.readouterr().err


def test_reset_refuses_production_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/earbrief")
    monkeypatch.setenv("EARBRIEF_STAGING", "1")
    monkeypatch.setattr(
        staging, "create_engine", lambda *a, **k: pytest.fail("an engine was created")
    )
    assert staging.main(["reset"]) == 2


@pytest.fixture
def throwaway_url(engine: Engine) -> Iterator[str]:
    """A scratch ``*_staging`` database on the test server, dropped afterwards."""
    base = make_url(database_url())
    name = f"ear64_{uuid.uuid4().hex[:8]}_staging"
    admin = create_engine(base, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield base.set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_reset_empties_schema_and_audio(
    throwaway_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    audio = tmp_path / "audio"
    (audio / "episodes").mkdir(parents=True)
    (audio / "episodes" / "1.mp3").write_bytes(b"x")
    (audio / "stray.txt").write_text("y")
    monkeypatch.setenv("DATABASE_URL", throwaway_url)
    monkeypatch.setenv("EARBRIEF_STAGING", "1")
    monkeypatch.setenv("AUDIO_DIR", str(audio))
    eng = create_engine(throwaway_url, poolclass=NullPool)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE leftover (id int)"))

    assert staging.main(["reset"]) == 0

    with eng.connect() as c:
        tables = c.execute(
            text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")
        ).scalar_one()
    eng.dispose()
    assert tables == 0
    assert audio.is_dir() and list(audio.iterdir()) == []
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    assert "postgresql" not in out and "earbrief" not in out.replace("staging reset", "")


# --- probe -----------------------------------------------------------------


def feed_xml(
    day: dt.date = DAY, enclosure: str | None = "http://localhost:8000/audio/7.mp3"
) -> str:
    enc = f'<enclosure url="{enclosure}" length="3" type="audio/mpeg"/>' if enclosure else ""
    return (
        f'<rss version="2.0"><channel><title>earbrief</title><item><title>{episode_title(day)}'
        f"</title>{enc}</item></channel></rss>"
    )


def make_client(
    *,
    health: int = 200,
    feed: tuple[int, str] | None = None,
    audio: tuple[int, bytes, str] = (200, b"ID3data", "audio/mpeg"),
) -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    feed = feed or (200, feed_xml())

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == "/healthz":
            return httpx.Response(health)
        if path == "/feed.xml":
            assert request.url.params["t"] == TOKEN
            return httpx.Response(feed[0], text=feed[1])
        if path == "/audio/7.mp3":
            return httpx.Response(audio[0], content=audio[1], headers={"content-type": audio[2]})
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def run_probe(client: httpx.Client) -> None:
    ticks = iter(range(0, 10_000, 2))
    staging.probe(
        DAY,
        base_url="http://localhost:8000",
        token=TOKEN,
        client=client,
        sleep=lambda s: None,
        clock=lambda: float(next(ticks)),
    )


def test_probe_passes() -> None:
    client, seen = make_client()
    run_probe(client)
    assert [r.url.path for r in seen] == ["/healthz", "/feed.xml", "/audio/7.mp3"]


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"health": 503}, "/healthz"),
        ({"feed": (404, "")}, "/feed.xml answered 404"),
        ({"feed": (200, feed_xml(dt.date(2026, 12, 8)))}, "no item for 2026-12-09"),
        ({"feed": (200, feed_xml(enclosure=None))}, "no enclosure"),
        ({"feed": (200, "not xml")}, "not valid XML"),
        ({"audio": (404, b"", "text/html")}, "answered 404"),
        ({"audio": (200, b"", "audio/mpeg")}, "is empty"),
        ({"audio": (200, b"<html>", "text/html")}, "is not audio"),
    ],
)
def test_probe_fails_with_one_line(kwargs: dict, reason: str) -> None:
    client, _ = make_client(**kwargs)
    with pytest.raises(staging.StagingError) as exc:
        run_probe(client)
    assert reason in str(exc.value)
    assert "\n" not in str(exc.value)
    assert TOKEN not in str(exc.value)


def test_probe_retries_health_then_gives_up() -> None:
    client, seen = make_client(health=503)
    with pytest.raises(staging.StagingError):
        run_probe(client)
    assert len(seen) > 1
    assert all(r.url.path == "/healthz" for r in seen)


def test_probe_cli_never_prints_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FEED_TOKEN", TOKEN)
    client, _ = make_client(feed=(404, ""))
    assert staging.main(["probe", "--date", "2026-12-09"], client=client) == 1
    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err
    assert captured.out.startswith("staging probe: failed:")

    client, _ = make_client()
    assert staging.main(["probe", "--date", "2026-12-09"], client=client) == 0
    out = capsys.readouterr()
    assert out.out.strip() == "staging probe: ok 2026-12-09"
    assert TOKEN not in out.out + out.err


def test_probe_scrubs_token_in_enclosure_path() -> None:
    xml = feed_xml(enclosure=f"http://localhost:8000/audio/{TOKEN}.mp3")
    client, _ = make_client(feed=(200, xml))
    with pytest.raises(staging.StagingError) as exc:
        run_probe(client)
    assert TOKEN not in str(exc.value)
    assert "***" in str(exc.value)


# --- alert -----------------------------------------------------------------


def test_alert_sends_one_push(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NTFY_TOPIC", "secret-topic")
    monkeypatch.delenv("NTFY_SERVER", raising=False)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert staging.main(["alert", "--sha", "abc1234", "--step", "worker"], async_client=client) == 0
    assert len(requests) == 1
    body = requests[0].content.decode()
    assert "abc1234" in body and "worker" in body and "Production was not deployed" in body


def test_alert_without_topic_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: pytest.fail("a push was sent"))
    )
    assert staging.main(["alert", "--sha", "abc1234", "--step", "probe"], async_client=client) == 2


def test_alert_push_failure_exits_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", "secret-topic")
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert staging.main(["alert", "--sha", "abc1234", "--step", "probe"], async_client=client) == 1
    assert "secret-topic" not in capsys.readouterr().err

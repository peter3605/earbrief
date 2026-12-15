"""Helpers shared by the halves of test_jobs (EAR-69b). Not a test file."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text

from earbrief import feed_tokens, jobs
from earbrief import run as run_command
from earbrief.listeners import create
from earbrief.llm import OfflineLLMClient
from earbrief.run import RESPONDERS, RunLimits
from earbrief.tts import FakeTTSClient
from earbrief.web import create_app
from earbrief.web.app import WebConfig
from earbrief.worker import PipelineConfig
from test_run import SOURCE
from test_run_concurrency import start_morning
from test_script import DAY

#: Midday of the day after the stories' date: outside the quiet window (04:45 to 08:00 ET).
NOW = dt.datetime.combine(DAY + dt.timedelta(days=1), dt.time(18), dt.UTC)
TOPIC = "secret-topic-ear59"


def at_et(hour: int, minute: int, *, day: dt.date | None = None) -> dt.datetime:
    from earbrief.local import TIMEZONE

    day = day or DAY + dt.timedelta(days=1)
    return dt.datetime.combine(day, dt.time(hour, minute), TIMEZONE).astimezone(dt.UTC)


# ── Helpers ────────────────────────────────────────────────────────────────


def start_listener(engine: Engine, name: str = "late") -> tuple[int, str]:
    """A started listener with a feed token, created after the morning run (no episode yet)."""
    with engine.begin() as conn:
        listener = create(conn, name).id
        conn.execute(
            text("UPDATE listeners SET started_at = :n WHERE id = :l"), {"n": NOW, "l": listener}
        )
        token = feed_tokens.rotate(conn, None, NOW, listener_id=listener).token
        jobs.enqueue_first_episode(conn, listener, now=NOW)
    return listener, token


def publish_row(engine: Engine, listener: int, day: dt.date) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO episodes (listener_id, episode_date, status) VALUES (:l, :d, :s)"),
            {"l": listener, "d": day, "s": "published"},
        )


def job_row(engine: Engine, listener: int) -> tuple[str, str | None, dt.date | None]:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT status, outcome, episode_date FROM jobs WHERE listener_id = :l"),
            {"l": listener},
        ).one()
    return (row[0], row[1], row[2])


def marker(engine: Engine, day: dt.date = DAY) -> tuple[object, object, object] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT started_at, stories_built_at, finished_at FROM morning_runs "
                "WHERE episode_date = :d"
            ),
            {"d": day},
        ).first()
    return None if row is None else (row[0], row[1], row[2])


def set_marker(engine: Engine, day: dt.date, *, built: bool = True, finished: bool = True) -> None:
    stamp = dt.datetime.combine(day, dt.time(9), dt.UTC)
    with engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO morning_runs
                        (episode_date, started_at, stories_built_at, finished_at)
                    VALUES (:d, :s, :b, :f)
                    ON CONFLICT (episode_date) DO UPDATE
                    SET stories_built_at = EXCLUDED.stories_built_at,
                        finished_at = EXCLUDED.finished_at"""),
            {"d": day, "s": stamp, "b": stamp if built else None, "f": stamp if finished else None},
        )


class Hosts:
    """The mocked HTTP of a job run: only ntfy is ever called."""

    def __init__(self) -> None:
        self.ntfy: list[httpx.Request] = []

    def client(self) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            self.ntfy.append(request)
            return httpx.Response(200)

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))


async def run_next(
    engine: Engine,
    config: PipelineConfig,
    *,
    now: dt.datetime = NOW,
    limits: RunLimits | None = None,
    tts: FakeTTSClient | None = None,
    hosts: Hosts | None = None,
    **kwargs: object,
) -> int:
    ready = run_command.Preflight(OfflineLLMClient(RESPONDERS), tts or FakeTTSClient(), [SOURCE])
    hosts = hosts or Hosts()
    async with hosts.client() as http:
        return await jobs.run_next(
            engine,
            now=now,
            preflight=lambda: ready,
            config=config,
            limits=limits or RunLimits(),
            http=http,
            **kwargs,  # type: ignore[arg-type]
        )


async def morning_with_stories(
    engine: Engine, config: PipelineConfig, mp: pytest.MonkeyPatch
) -> None:
    start_morning(mp, config)
    assert await run_command._main(DAY) == 0


def web(engine: Engine, tmp_path: Path) -> TestClient:
    return TestClient(
        create_app(
            WebConfig(
                feed_token="f" * 30,
                public_base_url="https://earbrief.example.test",
                audio_dir=tmp_path,
                listen_salt="s" * 30,
                admin_token="a" * 30,
            )
        )
    )


# ── Queueing ───────────────────────────────────────────────────────────────


def jobs_of(conn: Connection) -> list[tuple[int, str]]:
    return [tuple(r) for r in conn.execute(text("SELECT listener_id, status FROM jobs"))]  # type: ignore[misc]

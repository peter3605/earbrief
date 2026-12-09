"""Who gets the traffic and weather segment (EAR-68).

The primary listener always does; another listener only when they chose
``dc_traffic_weather``; ``LOCAL_SEGMENT=off`` means nobody. Checked through the morning run's
multi-listener path and through a first-episode job, by the requests made to the traffic and
weather sources and by the segments written.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import httpx
import pytest
from sqlalchemy import Connection, Engine, text

from earbrief import run as run_command
from earbrief.worker import PipelineConfig
from earbrief.worker.pipeline import gets_local_segment
from jobs_support import Hosts, morning_with_stories, run_next, start_listener
from test_run import LOCAL, LOCAL_DAY, local_sources
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import add_listeners, episode_rows, segments_by_listener, start_morning
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed

pytestmark = pytest.mark.anyio

SOURCES = set(local_sources())


@pytest.fixture(autouse=True)
def no_topic_rows_left_behind(request: pytest.FixtureRequest) -> Iterator[None]:
    """``committed`` wipes listeners, which listener_topics rows would block."""
    if "committed" not in request.fixturenames:
        yield
        return
    engine: Engine = request.getfixturevalue("engine")
    request.getfixturevalue("committed")
    yield
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM listener_topics"))
        conn.execute(text("DELETE FROM topics"))  # the catalog is empty outside a test


def choose(engine: Engine, listener: int, *keys: str) -> None:
    with engine.begin() as conn:
        for key in keys:
            conn.execute(
                text("""INSERT INTO topics (key, name, description, position)
                        VALUES (:k, :k, 'd', 900) ON CONFLICT (key) DO NOTHING"""),
                {"k": key},
            )
            conn.execute(
                text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, :k)"),
                {"l": listener, "k": key},
            )


def kinds(engine: Engine) -> dict[int, list[str]]:
    return {k: [kind for kind, _ in v] for k, v in segments_by_listener(engine).items()}


def spy_on_local(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the morning run's client with one that serves the news feed and local sources."""
    from test_run import rss

    seen: list[str] = []
    served = local_sources()

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url.copy_with(query=None))
        if url in served:
            seen.append(url)
            status, body = served[url]
            return httpx.Response(status, content=body)
        if request.url.host == "ntfy.sh":
            return httpx.Response(200)
        return httpx.Response(200, content=rss(6, LOCAL_DAY))

    monkeypatch.setattr(
        run_command, "new_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle))
    )
    return seen


# ── The decision itself ────────────────────────────────────────────────────


def test_the_primary_gets_it_without_a_database_read() -> None:
    class NoDatabase:
        def execute(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("the primary's path must not read the database")

    assert gets_local_segment(NoDatabase(), 1) is True  # type: ignore[arg-type]


def test_another_listener_needs_the_topic(conn: Connection) -> None:
    from earbrief.listeners import create

    guest = create(conn, "guest").id
    assert gets_local_segment(conn, guest) is False
    for key in ("dc_local", "world"):
        conn.execute(
            text("""INSERT INTO topics (key, name, description, position)
                    VALUES (:k, :k, 'd', 900) ON CONFLICT (key) DO NOTHING"""),
            {"k": key},
        )
        conn.execute(
            text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, :k)"),
            {"l": guest, "k": key},
        )
    assert gets_local_segment(conn, guest) is False
    conn.execute(
        text("""INSERT INTO topics (key, name, description, position)
                VALUES ('dc_traffic_weather', 'dctw', 'd', 900) ON CONFLICT (key) DO NOTHING""")
    )
    conn.execute(
        text(
            "INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, 'dc_traffic_weather')"
        ),
        {"l": guest},
    )
    assert gets_local_segment(conn, guest) is True


# ── The morning run ────────────────────────────────────────────────────────


async def test_the_primary_gets_it_with_no_topic_rows_and_an_opted_in_listener_too(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = replace(config, local=LOCAL)
    other, chose_other, chose_dc_local = add_listeners(engine, 3)
    choose(engine, other, "dc_traffic_weather", "world")
    choose(engine, chose_other, "world")
    choose(engine, chose_dc_local, "dc_local")
    start_morning(monkeypatch, config, day=LOCAL_DAY)
    seen = spy_on_local(monkeypatch)

    assert await run_command._main(LOCAL_DAY) == 0

    got = kinds(engine)
    assert "local" in got[1] and "local" in got[other]
    assert "local" not in got[chose_other] and "local" not in got[chose_dc_local]
    # Two listeners fetched the sources; the other two made no traffic or weather request.
    assert len(seen) == 2 * len(SOURCES) and set(seen) == SOURCES


async def test_the_primary_alone_gets_it_with_no_listener_topics_at_all(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = replace(config, local=LOCAL)
    (guest,) = add_listeners(engine, 1)
    start_morning(monkeypatch, config, day=LOCAL_DAY)
    seen = spy_on_local(monkeypatch)

    assert await run_command._main(LOCAL_DAY) == 0

    got = kinds(engine)
    assert "local" in got[1] and "local" not in got[guest]
    assert len(seen) == len(SOURCES)


async def test_with_the_segment_off_nobody_gets_it(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert config.local is None
    (other,) = add_listeners(engine, 1)
    choose(engine, other, "dc_traffic_weather")
    start_morning(monkeypatch, config, day=LOCAL_DAY)
    seen = spy_on_local(monkeypatch)

    assert await run_command._main(LOCAL_DAY) == 0

    assert seen == []
    assert all("local" not in k for k in kinds(engine).values())
    assert set(episode_rows(engine, LOCAL_DAY)) == {1, other}


# ── A first-episode job ────────────────────────────────────────────────────


def job_hosts(seen: list[str]) -> Hosts:
    served = local_sources()

    class Recording(Hosts):
        def client(self) -> httpx.AsyncClient:
            def handle(request: httpx.Request) -> httpx.Response:
                url = str(request.url.copy_with(query=None))
                if url in served:
                    seen.append(url)
                    status, body = served[url]
                    return httpx.Response(status, content=body)
                self.ntfy.append(request)
                return httpx.Response(200)

            return httpx.AsyncClient(transport=httpx.MockTransport(handle))

    return Recording()


async def test_a_first_episode_job_without_the_topic_has_no_segment(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = replace(config, local=LOCAL)
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)
    choose(engine, listener, "world")
    seen: list[str] = []

    await run_next(engine, config, hosts=job_hosts(seen))

    assert listener in episode_rows(engine)
    assert seen == []
    assert "local" not in kinds(engine)[listener]


async def test_a_first_episode_job_with_the_topic_fetches_the_sources(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = replace(config, local=LOCAL)
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)
    choose(engine, listener, "dc_traffic_weather")
    seen: list[str] = []

    await run_next(engine, config, hosts=job_hosts(seen))

    assert listener in episode_rows(engine)
    assert set(seen) == SOURCES


# ── run_pipeline itself (tester, EAR-68) ───────────────────────────────────


async def _guest_run(
    conn: Connection, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch, *keys: str
) -> tuple[object, list[object], list[httpx.Request]]:
    """The primary's shared run, then a guest's own run with ``keys`` chosen; what the guest's
    script was given as ``local`` and the traffic and weather requests the guest's run made."""
    from earbrief.listeners import create
    from earbrief.llm import OfflineLLMClient, TokenBudget
    from earbrief.tts import CharacterBudget, FakeTTSClient
    from earbrief.worker import pipeline, run_pipeline
    from test_run import RESPONDERS, SOURCE, Checkpoints, Feed, rss, run

    config = replace(config, local=LOCAL)
    checkpoints = Checkpoints(conn)
    await run(conn, config, checkpoints, day=LOCAL_DAY, local=local_sources())
    guest = create(conn, "gate-guest").id
    for key in keys:
        conn.execute(
            text("""INSERT INTO topics (key, name, description, position)
                    VALUES (:k, :k, 'd', 900) ON CONFLICT (key) DO NOTHING"""),
            {"k": key},
        )
        conn.execute(
            text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, :k)"),
            {"l": guest, "k": key},
        )

    given: list[object] = []
    real_script = pipeline.script

    async def spy(*args: object, **kwargs: object) -> object:
        given.append(kwargs.get("local"))
        return await real_script(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(pipeline, "script", spy)
    feed = Feed(rss(6, LOCAL_DAY), local_sources())
    async with feed.client() as http:
        result = await run_pipeline(
            conn,
            episode_date=LOCAL_DAY,
            llm=OfflineLLMClient(RESPONDERS),
            tts_client=FakeTTSClient(),
            http=http,
            sources=[SOURCE],
            config=config,
            tokens=TokenBudget(limit=10_000_000),
            characters=CharacterBudget(limit=10_000_000),
            checkpoint=checkpoints,
            listener_id=guest,
            shared=False,
        )
    return result, given, feed.local_requests


async def test_a_guest_without_the_topic_runs_exactly_as_with_the_segment_off(
    conn: Connection, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, given, requests = await _guest_run(conn, config, monkeypatch, "dc_local", "world")

    assert "local" not in result.stages_run  # type: ignore[attr-defined]
    assert result.local is None  # type: ignore[attr-defined]
    assert "script" in result.stages_run  # type: ignore[attr-defined]
    assert given == [None]
    assert requests == []


async def test_an_opted_in_guest_gets_the_stage_and_passes_it_to_the_script(
    conn: Connection, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, given, requests = await _guest_run(conn, config, monkeypatch, "dc_traffic_weather")

    assert "local" in result.stages_run  # type: ignore[attr-defined]
    assert result.local is not None  # type: ignore[attr-defined]
    assert len(given) == 1 and given[0] is not None
    assert {str(r.url.copy_with(query=None)) for r in requests} == SOURCES

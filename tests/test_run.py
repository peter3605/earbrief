"""The daily run: every stage wired, idempotent per date, resumable after a kill.

Each run here is the real pipeline end to end: ingest against an
``httpx.MockTransport`` serving a feed built for the test, normalize and script
on the offline LLM client, TTS on the fake client (real CBR MP3), publish with
real ffmpeg. Nothing is stubbed between the stages.

A kill is modelled honestly. The command checkpoints by committing; here every
checkpoint releases a SAVEPOINT and opens the next, and a kill rolls back to
the last one, so the second run sees exactly what a crashed process would have
left in the database: everything up to the last checkpoint and nothing after.

Needs a database and ffmpeg: skips locally without them, fails in CI.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

import httpx
import pytest
from sqlalchemy import Connection, text

from earbrief.guards import SpendConfig
from earbrief.llm import OfflineLLMClient, TokenBudget
from earbrief.local import LocalConfig
from earbrief.normalize import NormalizeConfig, prompt_items
from earbrief.publish import PublishConfig, chapters, load_segments
from earbrief.rank import MAX_PER_SOURCE
from earbrief.run import RESPONDERS, main, outcome
from earbrief.sources import SourceSpec
from earbrief.topics import Topic
from earbrief.tts import CharacterBudget, FakeTTSClient, Speech, SpeechRequest, TTSConfig
from earbrief.worker import PipelineConfig, PipelineError, PipelineResult, run_pipeline
from test_script import CONFIG as SCRIPT_CONFIG
from test_script import DAY, TOPICS

pytestmark = pytest.mark.anyio

FEED_URL = "https://example.invalid/run/feed.xml"
SOURCE = SourceSpec(
    name="Run Test Wire",
    kind="rss",
    source_class="wire",
    url=FEED_URL,
    trust_score=Decimal("0.95"),
    topics=("general",),
)


@pytest.fixture(autouse=True)
def ffmpeg() -> None:
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        if os.environ.get("CI"):
            pytest.fail(f"CI must test real audio; missing {missing}")
        pytest.skip(f"needs {' and '.join(missing)}. Run: brew install ffmpeg")


@pytest.fixture
def config(tmp_path: Path) -> PipelineConfig:
    return PipelineConfig(
        normalize=NormalizeConfig(model="small", embed_model="embed"),
        script=SCRIPT_CONFIG,
        tts=TTSConfig(voice="narrator", model="fake", settings={}, audio_dir=tmp_path),
        publish=PublishConfig(audio_dir=tmp_path),
    )


def rss(stories: int, day: dt.date = DAY, *, backlog: int = 0) -> bytes:
    """A feed of ``stories`` distinct items, all inside ``day``'s window.

    ``backlog`` appends that many more, published weeks before the window. They
    come after the stories in the feed, so ingest gives them the higher ids.
    """
    noon = dt.datetime.combine(day, dt.time(12), dt.UTC)
    old = noon - dt.timedelta(days=30)
    items = "".join(
        f"""
        <item>
          <title>{escape(TOPICS[n])}</title>
          <link>https://example.invalid/run/{n}</link>
          <guid>run-{n}</guid>
          <description>{escape(TOPICS[n])}. Officials confirmed it on Sunday.</description>
          <pubDate>{format_datetime(noon - dt.timedelta(minutes=n))}</pubDate>
        </item>"""
        for n in range(stories)
    ) + "".join(
        f"""
        <item>
          <title>Archive item {n}</title>
          <link>https://example.invalid/run/archive/{n}</link>
          <guid>archive-{n}</guid>
          <description>Archive item {n}, from weeks ago. Nobody needs it today.</description>
          <pubDate>{format_datetime(old - dt.timedelta(hours=n))}</pubDate>
        </item>"""
        for n in range(backlog)
    )
    return f"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>Run test</title>
<link>https://example.invalid/run</link><description>t</description>{items}
</channel></rss>""".encode()


class Feed:
    """Serves one feed and counts every request made to it.

    ``local`` serves the traffic-and-weather sources: ``(status, body)`` by URL
    without its query string. Requests to them are counted apart from the feed's.
    """

    def __init__(self, body: bytes, local: dict[str, tuple[int, bytes]] | None = None) -> None:
        self.body = body
        self.local = local or {}
        self.requests: list[httpx.Request] = []
        self.local_requests: list[httpx.Request] = []

    def client(self) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            served = self.local.get(str(request.url.copy_with(query=None)))
            if served is not None:
                self.local_requests.append(request)
                return httpx.Response(served[0], content=served[1])
            self.requests.append(request)
            return httpx.Response(200, content=self.body)

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))


class Checkpoints:
    """``checkpoint`` for a test: commit a SAVEPOINT, as the command commits."""

    def __init__(self, conn: Connection) -> None:
        self.conn = conn
        self.savepoint = conn.begin_nested()

    def __call__(self) -> None:
        self.savepoint.commit()
        self.savepoint = self.conn.begin_nested()

    def kill(self) -> None:
        """Lose everything since the last checkpoint, as a dead process would."""
        self.savepoint.rollback()
        self.savepoint = self.conn.begin_nested()


class Killed(Exception):  # noqa: N818 - it is an event, not an error
    """The process died. Nothing in the stages catches this."""


class DiesAfter(FakeTTSClient):
    """Voices ``calls`` segments, then the process dies mid-TTS."""

    def __init__(self, calls: int) -> None:
        super().__init__()
        self.calls = calls

    async def synthesize(self, request: SpeechRequest) -> Speech:
        if len(self.requests) >= self.calls:
            raise Killed
        return await super().synthesize(request)


@dataclass
class Run:
    result: PipelineResult
    llm: OfflineLLMClient
    tts: FakeTTSClient
    feed: Feed


async def run(
    conn: Connection,
    config: PipelineConfig,
    checkpoints: Checkpoints,
    *,
    stories: int = 6,
    tts_client: FakeTTSClient | None = None,
    day: dt.date = DAY,
    local: dict[str, tuple[int, bytes]] | None = None,
    backlog: int = 0,
    tokens: TokenBudget | None = None,
    topics: Sequence[Topic] | None = None,
) -> Run:
    feed = Feed(rss(stories, day, backlog=backlog), local)
    llm = OfflineLLMClient(RESPONDERS)
    tts_client = tts_client or FakeTTSClient()
    async with feed.client() as http:
        result = await run_pipeline(
            conn,
            episode_date=day,
            llm=llm,
            tts_client=tts_client,
            http=http,
            sources=[SOURCE],
            config=config,
            tokens=tokens or TokenBudget(limit=10_000_000),
            characters=CharacterBudget(limit=10_000_000),
            checkpoint=checkpoints,
            topics=topics,
        )
    return Run(result, llm, tts_client, feed)


def episodes(conn: Connection, day: dt.date = DAY) -> list[dict]:
    rows = conn.execute(
        text("SELECT id, status, audio_url FROM episodes WHERE episode_date = :d"), {"d": day}
    ).mappings()
    return [dict(r) for r in rows]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ── Idempotence ────────────────────────────────────────────────────────────


async def test_a_run_takes_the_feed_to_a_published_episode(
    conn: Connection, config: PipelineConfig
) -> None:
    first = await run(conn, config, Checkpoints(conn))

    assert first.result.started_from is None
    assert first.result.stages_run == ["ingest", "normalize", "cluster", "script", "tts", "publish"]
    assert len(first.feed.requests) == 1
    assert first.feed.requests[0].url == FEED_URL
    (episode,) = episodes(conn)
    assert episode["status"] == "published"
    assert episode["audio_url"] == f"/audio/{episode['id']}.mp3"
    assert first.result.publish is not None
    assert first.result.publish.path == config.publish.episode_path(episode["id"])
    # One feed, so the per-source cap holds its six stories to three.
    assert first.result.script is not None and first.result.script.picked == MAX_PER_SOURCE
    # Every stage the run reached is timed, in the order it ran (EAR-B6).
    assert list(first.result.stage_ms) == first.result.stages_run
    assert all(ms >= 0 for ms in first.result.stage_ms.values())


async def test_two_runs_make_one_episode_and_the_same_audio(
    conn: Connection, config: PipelineConfig
) -> None:
    checkpoints = Checkpoints(conn)
    first = await run(conn, config, checkpoints)
    assert first.result.publish is not None and first.result.publish.path is not None
    path = first.result.publish.path
    before = sha256(path)

    second = await run(conn, config, checkpoints)

    assert len(episodes(conn)) == 1
    assert sha256(path) == before
    assert second.result.already_published
    assert second.result.stages_run == []
    assert second.feed.requests == []
    assert second.llm.requests == []
    assert second.tts.requests == []


# ── Resuming ───────────────────────────────────────────────────────────────


async def test_a_run_killed_during_tts_resumes_without_re_ingesting(
    conn: Connection, config: PipelineConfig
) -> None:
    checkpoints = Checkpoints(conn)
    with pytest.raises(Killed):
        await run(conn, config, checkpoints, tts_client=DiesAfter(calls=3))
    checkpoints.kill()
    (episode,) = episodes(conn)
    assert episode["status"] == "scripted"
    raw_items = conn.execute(text("SELECT count(*) FROM raw_items")).scalar_one()

    resumed = await run(conn, config, checkpoints)

    assert resumed.result.started_from == "scripted"
    assert resumed.result.stages_run == ["tts", "publish"]
    assert resumed.feed.requests == [], "the resumed run fetched a feed"
    assert resumed.llm.requests == [], "the resumed run called the model"
    assert conn.execute(text("SELECT count(*) FROM raw_items")).scalar_one() == raw_items
    # The three segments voiced before the kill are paid for; only the rest are new.
    assert resumed.result.tts is not None
    assert resumed.result.tts.cache_hits == 3
    assert resumed.result.tts.synthesized == resumed.result.tts.segments - 3
    assert [e["status"] for e in episodes(conn)] == ["published"]


async def test_a_run_killed_during_publish_resumes_at_publish(
    conn: Connection, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkpoints = Checkpoints(conn)

    async def die(*args: object, **kwargs: object) -> None:
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr("earbrief.worker.pipeline.publish", die)
        with pytest.raises(Killed):
            await run(conn, config, checkpoints)
    checkpoints.kill()
    assert [e["status"] for e in episodes(conn)] == ["rendered"]

    resumed = await run(conn, config, checkpoints)

    assert resumed.result.stages_run == ["publish"]
    assert resumed.tts.requests == []
    assert [e["status"] for e in episodes(conn)] == ["published"]


async def test_a_run_killed_during_normalize_starts_again_at_ingest(
    conn: Connection, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkpoints = Checkpoints(conn)

    async def die(*args: object, **kwargs: object) -> None:
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr("earbrief.worker.pipeline.normalize", die)
        with pytest.raises(Killed):
            await run(conn, config, checkpoints)
    checkpoints.kill()
    # Ingest was checkpointed before normalize began, so its rows survive.
    assert conn.execute(text("SELECT count(*) FROM raw_items")).scalar_one() == 6
    assert episodes(conn) == []

    resumed = await run(conn, config, checkpoints)

    assert resumed.result.stages_run[0] == "ingest"
    assert [e["status"] for e in episodes(conn)] == ["published"]


# ── Thin days ──────────────────────────────────────────────────────────────


async def test_fewer_than_five_stories_is_a_shorter_episode(
    conn: Connection, config: PipelineConfig
) -> None:
    result = (await run(conn, config, Checkpoints(conn), stories=3)).result

    assert result.script is not None and result.script.picked == 3
    assert result.tts is not None and result.tts.segments == 3 + 2  # open and sign-off
    assert [e["status"] for e in episodes(conn)] == ["published"]


async def test_a_day_with_nothing_eligible_fails_and_keeps_the_failure(
    conn: Connection, config: PipelineConfig
) -> None:
    checkpoints = Checkpoints(conn)

    with pytest.raises(PipelineError) as raised:
        await run(conn, config, checkpoints, stories=0)
    checkpoints.kill()  # the failure was checkpointed before the error escaped

    assert raised.value.stage == "script"
    assert raised.value.result.stages_run == ["ingest", "normalize", "cluster"]
    # The failed stage is timed too: it is the one a slow morning is about.
    assert list(raised.value.result.stage_ms) == ["ingest", "normalize", "cluster", "script"]
    assert [e["status"] for e in episodes(conn)] == ["failed"]


async def test_a_backlog_cannot_starve_the_window_or_the_script(
    conn: Connection, config: PipelineConfig
) -> None:
    """EAR-B24: the box's first run normalized old backlog and had no script.

    Two hundred archive items, ingested after the day's six stories (so with
    higher ids), would cost about 34,000 tokens to normalize. The cap is 15,000.
    The day's stories go first all the same, and the script still gets its
    reserve.
    """
    config = replace(config, script_reserve_tokens=8_000)
    tokens = TokenBudget(limit=15_000)

    done = await run(conn, config, Checkpoints(conn), backlog=200, tokens=tokens)

    raw = {r.id: r.raw_title for r in conn.execute(text("SELECT id, raw_title FROM raw_items"))}
    in_window = {i for i, title in raw.items() if not title.startswith("Archive item")}
    assert len(in_window) == 6
    assert min(raw.keys() - in_window) > max(in_window), "the backlog must have the higher ids"

    sent = [
        item["raw_item_id"]
        for request in done.llm.requests
        if request.task == "normalize"
        for item in prompt_items(request)
    ]
    assert set(sent[: len(in_window)]) == in_window
    assert done.result.normalize is not None and done.result.normalize.budget_exhausted
    assert len(set(sent) - in_window) < 200, "the cap must stop normalize short of the backlog"

    assert "script" in done.result.stages_run
    assert done.result.script is not None and done.result.script.picked == MAX_PER_SOURCE
    assert [e["status"] for e in episodes(conn)] == ["published"]
    assert tokens.used <= tokens.limit


async def test_a_backlog_cannot_spend_the_day_past_the_script_and_tts(
    conn: Connection, config: PipelineConfig
) -> None:
    """The box's spend cap binds before its token cap; the same backlog must not trip it.

    Priced at 1,000 cents a million tokens, normalizing the whole backlog would
    cost about 34 cents against a 25 cent cap, and the run would stop at
    ``stage=spend_cap`` before the script. Normalize stops while the cap still
    fits the reserve instead.
    """
    config = replace(
        config,
        spend=SpendConfig(
            cap_cents=25,
            cents_per_million_tokens=1_000,
            cents_per_thousand_characters=1,
            normalize_tokens=1_000,
            script_tokens=3_000,
        ),
        script_reserve_tokens=8_000,
        tts_reserve_characters=3_000,
    )

    done = await run(conn, config, Checkpoints(conn), backlog=200)

    assert done.result.normalize is not None and done.result.normalize.budget_exhausted
    assert done.result.stages_run[-3:] == ["script", "tts", "publish"]
    assert [e["status"] for e in episodes(conn)] == ["published"]


# ── Sources ────────────────────────────────────────────────────────────────


async def test_the_allowlist_is_synced_before_ingest(
    conn: Connection, config: PipelineConfig
) -> None:
    result = (await run(conn, config, Checkpoints(conn))).result

    assert result.sync is not None and result.sync.inserted == (SOURCE.name,)
    assert conn.execute(text("SELECT name FROM sources")).scalars().all() == [SOURCE.name]


# ── Traffic and weather ────────────────────────────────────────────────────

#: The date the recorded NWS forecast in tests/fixtures/local covers.
LOCAL_DAY = dt.date(2026, 11, 14)
LOCAL_FIXTURES = Path(__file__).parent / "fixtures" / "local"
LOCAL = LocalConfig(
    forecast_url="https://forecast.invalid/gridpoints/LWX/97,71/forecast",
    closure_urls=("https://gis.invalid/closures/1/query", "https://gis.invalid/closures/0/query"),
)


def local_sources(status: int = 200) -> dict[str, tuple[int, bytes]]:
    forecast = (LOCAL_FIXTURES / "nws_lwx_forecast.json").read_bytes()
    closures = (LOCAL_FIXTURES / "ddot_road_closures.json").read_bytes()
    return {
        LOCAL.forecast_url: (status, forecast),
        **{url: (status, closures) for url in LOCAL.closure_urls},
    }


def segment_rows(conn: Connection, day: dt.date) -> list[dict]:
    rows = conn.execute(
        text("""
            SELECT s.kind, s.story_id, s.script_text FROM segments s
            JOIN episodes e ON e.id = s.episode_id
            WHERE e.episode_date = :d ORDER BY s.position
        """),
        {"d": day},
    ).mappings()
    return [dict(r) for r in rows]


async def test_a_published_episode_has_traffic_and_weather_after_the_open(
    conn: Connection, config: PipelineConfig
) -> None:
    config = replace(config, local=LOCAL)

    done = await run(conn, config, Checkpoints(conn), day=LOCAL_DAY, local=local_sources())

    assert [e["status"] for e in episodes(conn, LOCAL_DAY)] == ["published"]
    assert "local" in done.result.stages_run
    rows = segment_rows(conn, LOCAL_DAY)
    kinds = [r["kind"] for r in rows]
    assert kinds[:2] == ["open", "local"]
    assert kinds[-1] == "signoff"
    # It takes no ranked slot: every story picked still has its segment.
    assert done.result.script is not None
    assert kinds.count("story") == done.result.script.picked == MAX_PER_SOURCE
    (local,) = [r for r in rows if r["kind"] == "local"]
    assert local["story_id"] is None
    assert "high of 52 degrees" in local["script_text"]
    assert "low of 40" in local["script_text"]
    assert "precipitation is 3 percent" in local["script_text"]
    assert {str(r.url.copy_with(query=None)) for r in done.feed.local_requests} == set(
        local_sources()
    )
    assert all(r.headers.get("user-agent") for r in done.feed.local_requests)
    assert done.result.publish is not None and done.result.publish.episode_id is not None
    titles = [c.title for c in chapters(load_segments(conn, done.result.publish.episode_id))]
    assert titles[:2] == ["Open", "Traffic and weather"]


async def test_the_episode_publishes_without_the_segment_when_every_source_fails(
    conn: Connection, config: PipelineConfig, caplog: pytest.LogCaptureFixture
) -> None:
    config = replace(config, local=LOCAL)

    with caplog.at_level(logging.WARNING, logger="earbrief.local"):
        done = await run(
            conn, config, Checkpoints(conn), day=LOCAL_DAY, local=local_sources(status=503)
        )

    assert [e["status"] for e in episodes(conn, LOCAL_DAY)] == ["published"]
    assert "local" not in [r["kind"] for r in segment_rows(conn, LOCAL_DAY)]
    assert done.result.local is not None and done.result.local.omitted
    assert all(o.startswith("failed") for o in done.result.local.sources.values())
    assert "every live-data source failed" in caplog.text


# ── Command ────────────────────────────────────────────────────────────────


def test_the_command_refuses_to_guess_a_provider(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setenv("TTS_PROVIDER", "fake")

    assert main(["--date", DAY.isoformat()]) == 2
    assert "LLM_PROVIDER" in capsys.readouterr().err

    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.delenv("TTS_PROVIDER")

    assert main(["--date", DAY.isoformat()]) == 2
    assert "TTS_PROVIDER" in capsys.readouterr().err


def test_the_command_rejects_a_bad_date(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--date", "yesterday"])
    assert "invalid" in capsys.readouterr().err


def test_a_dry_run_checks_everything_and_runs_no_stage(
    conn: Connection, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("TTS_PROVIDER", "fake")
    episodes = conn.execute(text("SELECT count(*) FROM episodes")).scalar_one()

    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("a dry run must not fetch anything")

    monkeypatch.setattr("earbrief.run.new_client", no_network)

    assert main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "database reachable" in out
    assert "no stage run" in out
    assert conn.execute(text("SELECT count(*) FROM episodes")).scalar_one() == episodes


def test_a_dry_run_refuses_what_a_real_run_refuses(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setenv("TTS_PROVIDER", "fake")

    assert main(["--dry-run"]) == 2
    assert "LLM_PROVIDER" in capsys.readouterr().err


def test_a_dry_run_fails_when_the_database_is_unreachable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("TTS_PROVIDER", "fake")
    # Port 9 (discard) on loopback: refused at once, so the test does not wait.
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://earbrief:earbrief@127.0.0.1:9/earbrief"
    )

    assert main(["--dry-run"]) == 1
    assert "cannot reach" in capsys.readouterr().err


def test_a_run_ends_on_its_outcome_line() -> None:
    assert outcome(None) == "status=published"
    assert outcome("tts") == "status=failed stage=tts"


def test_a_run_that_cannot_reach_the_database_says_so_without_the_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("TTS_PROVIDER", "fake")
    monkeypatch.setenv("DATABASE_URL", "postgres://earbrief:s3cret-pw@127.0.0.1:9/earbrief")

    assert main(["--date", DAY.isoformat()]) == 1
    err = capsys.readouterr().err
    assert "cannot reach" in err
    assert "s3cret-pw" not in err
    assert err.strip().splitlines()[-1] == "status=failed stage=database"


# ── Topic catalog (EAR-51, EI-11) ──────────────────────────────────────────


async def test_a_topics_failure_does_not_stop_the_runs_source_sync(
    conn: Connection, config: PipelineConfig, caplog: pytest.LogCaptureFixture
) -> None:
    # The catalog names a source that is not in this run's allowlist, so its sync fails.
    topics = [Topic("k_0", "K 0", "d", ("Not In The Table",), beta=True)]

    with caplog.at_level(logging.WARNING, logger="earbrief.worker.pipeline"):
        done = (await run(conn, config, Checkpoints(conn), topics=topics)).result

    assert done.sync is not None and done.sync.inserted == (SOURCE.name,)
    assert done.stages_run[-1] == "publish"
    assert any("topics: sync failed" in r.getMessage() for r in caplog.records)
    assert conn.execute(text("SELECT count(*) FROM topics")).scalar_one() == 0


async def test_a_good_catalog_is_loaded_by_the_runs_sync(
    conn: Connection, config: PipelineConfig
) -> None:
    topics = [Topic("k_0", "K 0", "d", (SOURCE.name,), beta=True)]

    await run(conn, config, Checkpoints(conn), topics=topics)

    stored = conn.execute(
        text(
            "SELECT t.key, s.name FROM topics t JOIN topic_sources ts ON ts.topic_key = t.key "
            "JOIN sources s ON s.id = ts.source_id"
        )
    ).all()
    assert [tuple(r) for r in stored] == [("k_0", SOURCE.name)]

"""The daily spend cap and the 06:00 missed-publish alert (design section 11).

The cap is tested through the real pipeline, on the same fakes as test_run.py,
so "stops before the stage" means the stage really did not run. ntfy is an
``httpx.MockTransport``, so "one notification" counts real requests.

Needs a database and ffmpeg: skips locally without them, fails in CI.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from sqlalchemy import Connection, Engine, text

from earbrief import guards
from earbrief import run as run_command
from earbrief.guards import (
    SPEND_CAP_STAGE,
    AlertConfig,
    AlertError,
    SpendCapExceededError,
    SpendConfig,
    SpendGuard,
    alert_best_effort,
    check_published,
    notify,
)
from earbrief.listeners import create
from earbrief.llm import OfflineLLMClient, TokenBudget
from earbrief.normalize import NormalizeConfig
from earbrief.publish import PublishConfig
from earbrief.tts import CharacterBudget, FakeTTSClient, TTSConfig
from earbrief.worker import PipelineConfig, PipelineError, PipelineResult
from test_run import Checkpoints, DiesAfter, Killed, episodes, ffmpeg, run  # noqa: F401
from test_script import CONFIG as SCRIPT_CONFIG
from test_script import DAY

pytestmark = pytest.mark.anyio

TOPIC = "secret-topic-name"
ALERTS = AlertConfig(topic=TOPIC, server="https://ntfy.invalid")


@pytest.fixture
def config(tmp_path: Path) -> PipelineConfig:
    return PipelineConfig(
        normalize=NormalizeConfig(model="small", embed_model="embed"),
        script=SCRIPT_CONFIG,
        tts=TTSConfig(voice="narrator", model="fake", settings={}, audio_dir=tmp_path),
        publish=PublishConfig(audio_dir=tmp_path),
    )


async def halted(
    conn: Connection, config: PipelineConfig, tts_client: FakeTTSClient | None = None
) -> PipelineError:
    with pytest.raises(PipelineError) as caught:
        await run(conn, config, Checkpoints(conn), tts_client=tts_client)
    return caught.value


def spend_row(conn: Connection) -> tuple[int, int] | None:
    row = conn.execute(
        text("SELECT tokens, tts_characters FROM daily_spend WHERE episode_date = :d"), {"d": DAY}
    ).one_or_none()
    return None if row is None else (row.tokens, row.tts_characters)


# ── The cap ────────────────────────────────────────────────────────────────


async def test_the_cap_stops_a_run_before_normalize(
    conn: Connection, config: PipelineConfig
) -> None:
    error = await halted(conn, replace(config, spend=SpendConfig(cap_cents=0)))

    assert error.stage == SPEND_CAP_STAGE
    assert isinstance(error.__cause__, SpendCapExceededError)
    assert error.result.stages_run == ["ingest"]
    assert error.result.normalize is None


async def test_the_cap_stops_a_run_before_script(conn: Connection, config: PipelineConfig) -> None:
    spend = SpendConfig(cap_cents=33, normalize_tokens=0, script_tokens=10_000_000)

    error = await halted(conn, replace(config, spend=spend))

    assert error.stage == SPEND_CAP_STAGE
    assert error.result.stages_run == ["ingest", "normalize", "cluster"]
    assert error.result.script is None
    assert episodes(conn) == []


async def test_the_cap_stops_a_run_before_tts(conn: Connection, config: PipelineConfig) -> None:
    spend = SpendConfig(
        cap_cents=33, normalize_tokens=0, script_tokens=0, cents_per_thousand_characters=1_000_000
    )
    client = FakeTTSClient()

    error = await halted(conn, replace(config, spend=spend), client)

    assert error.stage == SPEND_CAP_STAGE
    assert error.result.stages_run == ["ingest", "normalize", "cluster", "script"]
    assert client.requests == [], "the halted run paid for audio"
    assert [e["status"] for e in episodes(conn)] == ["scripted"]


def test_spending_exactly_the_cap_is_allowed() -> None:
    guard = SpendGuard(
        SpendConfig(cap_cents=10, cents_per_million_tokens=1_000_000),
        DAY,
        TokenBudget(limit=100),
        CharacterBudget(limit=100),
    )

    guard.check("script", tokens=10)
    with pytest.raises(SpendCapExceededError):
        guard.check("script", tokens=11)
    # The same line, asked without raising, gates the script stage's backfill.
    assert guard.allows(tokens=10)
    assert not guard.allows(tokens=11)


async def test_an_ordinary_day_fits_the_default_cap_and_records_its_cost(
    conn: Connection, config: PipelineConfig
) -> None:
    await run(conn, config, Checkpoints(conn))

    (tokens, characters) = spend_row(conn) or (0, 0)
    assert tokens > 0
    assert characters > 0
    cost = conn.execute(
        text("SELECT cost_cents FROM episodes WHERE episode_date = :d"), {"d": DAY}
    ).scalar_one()
    assert cost == math.ceil(config.spend.cents(tokens, characters))


async def test_an_earlier_runs_spend_counts_against_the_cap(
    conn: Connection, config: PipelineConfig
) -> None:
    conn.execute(
        text("INSERT INTO daily_spend (episode_date, tokens) VALUES (:d, 1000000)"), {"d": DAY}
    )
    spend = SpendConfig(cap_cents=33, normalize_tokens=0)

    error = await halted(conn, replace(config, spend=spend))

    assert error.stage == SPEND_CAP_STAGE
    assert error.result.stages_run == ["ingest"]


async def test_another_days_spend_does_not_count(conn: Connection, config: PipelineConfig) -> None:
    conn.execute(
        text("INSERT INTO daily_spend (episode_date, tokens) VALUES (:d, 1000000)"),
        {"d": DAY - dt.timedelta(days=1)},
    )

    result = (await run(conn, config, Checkpoints(conn))).result

    assert "publish" in result.stages_run


async def test_usage_accumulates_across_runs_of_one_day(
    conn: Connection, config: PipelineConfig
) -> None:
    conn.execute(
        text("INSERT INTO daily_spend (episode_date, tokens, tts_characters) VALUES (:d, 7, 11)"),
        {"d": DAY},
    )
    await run(conn, config, Checkpoints(conn))

    (tokens, characters) = spend_row(conn) or (0, 0)
    fresh = conn.execute(text("SELECT sum(length(script_text)) FROM segments")).scalar_one()
    assert characters == 11 + fresh
    assert tokens > 7


async def test_a_failed_tts_stage_still_records_what_it_paid_for(
    conn: Connection, config: PipelineConfig
) -> None:
    calls: list[int] = []

    def refuse_the_open(_: object) -> bool:
        calls.append(1)
        return len(calls) == 1

    client = FakeTTSClient(fail=refuse_the_open)

    error = await halted(conn, config, client)

    assert error.stage == "tts"
    paid_for = sum(len(r.text) for r in client.requests[1:])
    assert paid_for > 0
    assert (spend_row(conn) or (0, 0))[1] == paid_for


async def test_cached_audio_is_not_projected_again_on_a_resume(
    conn: Connection, config: PipelineConfig
) -> None:
    free = SpendConfig(
        cap_cents=1_000_000,
        normalize_tokens=0,
        script_tokens=0,
        cents_per_million_tokens=0,
        cents_per_thousand_characters=1_000,  # one cent a character
    )
    dying = DiesAfter(calls=3)
    checkpoints = Checkpoints(conn)
    with pytest.raises(Killed):
        await run(conn, replace(config, spend=free), checkpoints, tts_client=dying)
    checkpoints.kill()
    total = conn.execute(text("SELECT sum(length(script_text)) FROM segments")).scalar_one()
    already_paid = sum(len(r.text) for r in dying.requests)
    assert already_paid > 0

    # The cap covers what is left to voice, and not the whole episode.
    tight = replace(free, cap_cents=total - already_paid)
    resumed = await run(conn, replace(config, spend=tight), checkpoints)

    assert resumed.result.stages_run == ["tts", "publish"]
    assert [e["status"] for e in episodes(conn)] == ["published"]


# ── The 06:00 check ────────────────────────────────────────────────────────


class Ntfy:
    """Records every notification, answering with ``status`` or raising."""

    def __init__(self, status: int = 200, raises: Exception | None = None) -> None:
        self.status = status
        self.raises = raises
        self.posts: list[httpx.Request] = []

    def client(self, **kwargs: object) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            self.posts.append(request)
            if self.raises is not None:
                raise self.raises
            return httpx.Response(self.status)

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def episode(conn: Connection, status: str, *, day: dt.date = DAY, listener: int = 1) -> None:
    conn.execute(
        text("INSERT INTO episodes (listener_id, episode_date, status) VALUES (:l, :d, :s)"),
        {"l": listener, "d": day, "s": status},
    )


async def check(conn: Connection, ntfy: Ntfy) -> bool:
    async with ntfy.client() as http:
        return await check_published(conn, http, episode_date=DAY, alerts=ALERTS)


async def test_a_published_episode_sends_nothing(conn: Connection) -> None:
    episode(conn, "published")
    ntfy = Ntfy()

    assert await check(conn, ntfy) is False
    assert ntfy.posts == []


@pytest.mark.parametrize("status", ["pending", "scripted", "rendered", "failed"])
async def test_any_other_status_sends_one_notification(conn: Connection, status: str) -> None:
    episode(conn, status)
    ntfy = Ntfy()

    assert await check(conn, ntfy) is True
    (post,) = ntfy.posts
    assert post.method == "POST"
    assert str(post.url) == f"https://ntfy.invalid/{TOPIC}"
    assert status in post.content.decode()
    assert str(DAY) in post.content.decode()


async def test_no_episode_at_all_sends_one_notification(conn: Connection) -> None:
    ntfy = Ntfy()

    assert await check(conn, ntfy) is True
    assert len(ntfy.posts) == 1


async def test_yesterdays_episode_does_not_count(conn: Connection) -> None:
    episode(conn, "published", day=DAY - dt.timedelta(days=1))
    ntfy = Ntfy()

    assert await check(conn, ntfy) is True


async def test_another_listeners_episode_does_not_count(conn: Connection) -> None:
    episode(conn, "published", listener=create(conn, "guest").id)
    ntfy = Ntfy()

    assert await check(conn, ntfy) is True
    assert ntfy.posts[0].content.decode() == (
        f"No episode published for {DAY} (primary: no episode)."
    )


async def test_every_listener_needs_their_episode_published(conn: Connection) -> None:
    episode(conn, "published")
    episode(conn, "failed", listener=create(conn, "guest").id)
    ntfy = Ntfy()

    assert await check(conn, ntfy) is True
    assert ntfy.posts[0].content.decode() == f"No episode published for {DAY} (guest: failed)."


@pytest.mark.parametrize(
    "ntfy", [Ntfy(status=500), Ntfy(raises=httpx.ConnectError(f"cannot reach {TOPIC}"))]
)
async def test_a_failed_alert_raises_without_leaking_the_topic(ntfy: Ntfy) -> None:
    async with ntfy.client() as http:
        with pytest.raises(AlertError) as caught:
            await notify(http, ALERTS, "hello")

    assert TOPIC not in str(caught.value)
    assert caught.value.__cause__ is None


def test_the_check_refuses_to_run_with_no_one_to_alert(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("NTFY_TOPIC", raising=False)

    assert guards.main(["check-published", "--date", "2026-11-08"]) == 2
    assert "NTFY_TOPIC" in capsys.readouterr().err


# ── Alerting from the run ──────────────────────────────────────────────────


async def test_best_effort_alert_survives_a_missing_topic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    ntfy = Ntfy()

    async with ntfy.client() as http:
        await alert_best_effort(http, "over the cap", title="t")

    assert ntfy.posts == []


async def test_best_effort_alert_survives_a_failed_post(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    ntfy = Ntfy(status=500)

    async with ntfy.client() as http:
        await alert_best_effort(http, "over the cap", title="t")

    assert len(ntfy.posts) == 1


@pytest.mark.parametrize(
    ("stage", "alerts"), [(SPEND_CAP_STAGE, 1), ("script", 1), ("tts", 0), ("publish", 0)]
)
async def test_the_command_alerts_on_the_cap_and_a_failed_script_only(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, stage: str, alerts: int
) -> None:
    ntfy = Ntfy()

    async def fails(*_: object, **__: object) -> PipelineResult:
        raise PipelineError(stage, PipelineResult(episode_date=DAY), RuntimeError("stopped"))

    ready = run_command.Preflight(OfflineLLMClient({}), FakeTTSClient(), [])
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    monkeypatch.setattr(run_command, "preflight", lambda: ready)
    monkeypatch.setattr(run_command, "new_client", ntfy.client)
    monkeypatch.setattr(run_command, "run_pipeline", fails)
    # Its own connection would wait on the test transaction's locks.
    monkeypatch.setattr(run_command, "sessionize_best_effort", lambda _engine: None)
    # Nor may its pipeline_runs row land in the dev database.
    monkeypatch.setattr(run_command, "write_run_best_effort", lambda _engine, _row: None)

    assert await run_command._main(DAY) == 1
    assert len(ntfy.posts) == alerts

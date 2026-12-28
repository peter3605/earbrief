"""Provider outage: retry with backoff, fall back to the secondary, else publish nothing.

The retry and fallback are tested on scripted providers with a recorded sleep,
so backoff is asserted without waiting for it. The stage tests run the real
script stage, and the last test runs the real command over the real pipeline
with every provider down for scripting: no episode, and one push alert.

The stage and command tests need a database (and ffmpeg, for the pipeline):
they skip locally without them and fail in CI.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx
import pytest
from sqlalchemy import Connection, Engine, text

from earbrief import run as run_command
from earbrief.cluster import cluster
from earbrief.judge import TASK as JUDGE_TASK
from earbrief.judge import JudgeConfig
from earbrief.llm import (
    Completion,
    Embeddings,
    FallbackLLMClient,
    LLMRequest,
    LLMUnavailableError,
    OfflineLLMClient,
    ProviderError,
    ProviderNotConfiguredError,
    TokenBudget,
    client_from_env,
    fake_embedding,
)
from earbrief.normalize import NormalizeConfig
from earbrief.publish import PublishConfig
from earbrief.run import RESPONDERS
from earbrief.script import TASK as SCRIPT_TASK
from earbrief.script import ScriptError, script
from earbrief.tts import FakeTTSClient, TTSConfig
from earbrief.worker import PipelineConfig
from test_run import FEED_URL, SOURCE, Checkpoints, Feed, episodes, ffmpeg, rss  # noqa: F401
from test_script import CONFIG, DAY, Items, answer, episode_status, items, segments

__all__ = ["items"]  # the fixture, re-exported for these tests

pytestmark = pytest.mark.anyio

REQUEST = LLMRequest(model="large", prompt="p", task=SCRIPT_TASK)
TOPIC = "secret-topic-name"

Outcome = str | Completion | Exception | Callable[[LLMRequest], str]


class Provider:
    """A provider that plays ``outcomes`` in order, then repeats the last one.

    An exception is raised rather than returned, so ``ProviderError("down")``
    alone is a provider that never answers.
    """

    def __init__(self, *outcomes: Outcome) -> None:
        self.outcomes = list(outcomes)
        self.requests: list[LLMRequest] = []
        self.embeds = 0

    async def complete(self, request: LLMRequest) -> Completion:
        self.requests.append(request)
        outcome = self.outcomes[min(len(self.requests), len(self.outcomes)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        if callable(outcome):
            outcome = outcome(request)
        return outcome if isinstance(outcome, Completion) else Completion(outcome)

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        self.embeds += 1
        outcome = self.outcomes[min(self.embeds, len(self.outcomes)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return Embeddings([fake_embedding(t) for t in texts])


class ByTask:
    """Routes each request to a provider by its task."""

    def __init__(self, routes: dict[str, Provider], default: object) -> None:
        self.routes = routes
        self.default = default

    async def complete(self, request: LLMRequest) -> Completion:
        target = self.routes.get(request.task, self.default)
        return await target.complete(request)  # type: ignore[attr-defined]

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        return await self.default.embed(texts, model=model)  # type: ignore[attr-defined]


class Sleeps:
    """A recorded ``sleep``, so backoff is asserted without waiting for it."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


def down() -> ProviderError:
    return ProviderError("503 Service Unavailable")


def fallback(primary: object, secondary: object | None, sleeps: Sleeps) -> FallbackLLMClient:
    return FallbackLLMClient(primary, secondary, sleep=sleeps)  # type: ignore[arg-type]


# ── Retry and fallback ─────────────────────────────────────────────────────


async def test_a_healthy_primary_answers_without_retry_or_fallback() -> None:
    primary, secondary, sleeps = Provider("ok"), Provider("unused"), Sleeps()

    reply = await fallback(primary, secondary, sleeps).complete(REQUEST)

    assert reply.text == "ok"
    assert (len(primary.requests), len(secondary.requests), sleeps.delays) == (1, 0, [])


async def test_a_brief_outage_is_retried_with_backoff_on_the_primary() -> None:
    primary, secondary, sleeps = Provider(down(), down(), "ok"), Provider("unused"), Sleeps()

    reply = await fallback(primary, secondary, sleeps).complete(REQUEST)

    assert reply.text == "ok"
    assert len(primary.requests) == 3
    assert secondary.requests == []
    assert sleeps.delays == [2.0, 4.0]


async def test_after_its_retries_the_primary_hands_over_to_the_secondary() -> None:
    primary, secondary, sleeps = Provider(down()), Provider("from the secondary"), Sleeps()

    reply = await fallback(primary, secondary, sleeps).complete(REQUEST)

    assert reply.text == "from the secondary"
    assert len(primary.requests) == 3
    assert secondary.requests == [REQUEST]
    assert sleeps.delays == [2.0, 4.0]


async def test_every_provider_down_is_one_error_naming_both() -> None:
    primary, secondary, sleeps = Provider(down()), Provider(down()), Sleeps()

    with pytest.raises(LLMUnavailableError, match=r"primary: 503.*secondary: 503"):
        await fallback(primary, secondary, sleeps).complete(REQUEST)

    assert (len(primary.requests), len(secondary.requests)) == (3, 3)
    assert sleeps.delays == [2.0, 4.0, 2.0, 4.0]


async def test_without_a_secondary_the_retries_still_end_in_unavailable() -> None:
    primary, sleeps = Provider(down()), Sleeps()

    with pytest.raises(LLMUnavailableError):
        await fallback(primary, None, sleeps).complete(REQUEST)

    assert len(primary.requests) == 3


async def test_a_bug_is_not_an_outage_and_is_neither_retried_nor_handed_over() -> None:
    primary, secondary, sleeps = Provider(KeyError("bug")), Provider("unused"), Sleeps()

    with pytest.raises(KeyError):
        await fallback(primary, secondary, sleeps).complete(REQUEST)

    assert (len(primary.requests), len(secondary.requests), sleeps.delays) == (1, 0, [])


async def test_embeddings_retry_the_primary_but_never_fall_back() -> None:
    primary, secondary, sleeps = Provider(down()), Provider("unused"), Sleeps()

    with pytest.raises(LLMUnavailableError, match="never fall back"):
        await fallback(primary, secondary, sleeps).embed(["text"], model="embed")

    assert (primary.embeds, secondary.embeds) == (3, 0)


async def test_embeddings_recover_on_a_retry() -> None:
    primary, sleeps = Provider(down(), "ok"), Sleeps()

    vectors = await fallback(primary, Provider("unused"), sleeps).embed(["text"], model="embed")

    assert vectors.vectors == [fake_embedding("text")]
    assert sleeps.delays == [2.0]


# ── Configuration ──────────────────────────────────────────────────────────


def test_the_fallback_is_wired_only_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.delenv("LLM_FALLBACK_PROVIDER", raising=False)
    assert isinstance(client_from_env({}), OfflineLLMClient)

    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "fake")
    client = client_from_env({})
    assert isinstance(client, FallbackLLMClient)
    assert isinstance(client.secondary, OfflineLLMClient)


def test_the_fake_is_never_the_fallback_for_a_live_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "fake")

    with pytest.raises(ProviderNotConfiguredError, match="fabricated episode"):
        client_from_env({})


def test_an_unknown_fallback_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "anthropic")

    with pytest.raises(ProviderNotConfiguredError, match="anthropic"):
        client_from_env({})


# ── The script stage ───────────────────────────────────────────────────────


async def write_script(
    conn: Connection, client: FallbackLLMClient, budget: TokenBudget, config: object = CONFIG
) -> None:
    cluster(conn, episode_date=DAY)
    await script(conn, client, episode_date=DAY, config=config, budget=budget)  # type: ignore[arg-type]


async def test_a_fallback_script_is_charged_to_the_same_budget(
    conn: Connection, items: Items
) -> None:
    items.many(5)
    reply = answer()
    secondary = Provider(lambda r: Completion(reply(r), input_tokens=700, output_tokens=300))
    budget = TokenBudget(limit=10_000_000)

    await write_script(conn, fallback(Provider(down()), secondary, Sleeps()), budget)

    assert episode_status(conn) == "scripted"
    assert len(secondary.requests) == 1
    assert budget.used == 1_000


async def test_a_script_with_every_provider_down_publishes_nothing(
    conn: Connection, items: Items
) -> None:
    items.many(5)
    primary, secondary = Provider(down()), Provider(down())

    with pytest.raises(ScriptError, match="no provider could complete script"):
        await write_script(conn, fallback(primary, secondary, Sleeps()), TokenBudget(limit=10**7))

    assert episode_status(conn) == "failed"
    assert segments(conn) == []
    # One outage stops the stage: no regeneration is attempted against it.
    assert (len(primary.requests), len(secondary.requests)) == (3, 3)


async def test_a_judge_outage_keeps_the_grounded_draft(conn: Connection, items: Items) -> None:
    items.many(5)
    drafts = Provider(answer())
    providers = ByTask({SCRIPT_TASK: drafts, JUDGE_TASK: Provider(down())}, Provider(down()))
    judged = dataclasses.replace(CONFIG, judge=JudgeConfig(model="small"))

    await write_script(
        conn, fallback(providers, providers, Sleeps()), TokenBudget(limit=10**7), judged
    )

    assert episode_status(conn) == "scripted"
    assert len(drafts.requests) == 1  # the judge's outage cost no rewrite
    score = conn.execute(
        text("SELECT judge_score FROM episodes WHERE episode_date = :d"), {"d": DAY}
    ).scalar()
    assert score is None


# ── The command ────────────────────────────────────────────────────────────


@pytest.fixture
def config(tmp_path: Path) -> PipelineConfig:
    return PipelineConfig(
        normalize=NormalizeConfig(model="small", embed_model="embed"),
        script=CONFIG,
        tts=TTSConfig(voice="narrator", model="fake", settings={}, audio_dir=tmp_path),
        publish=PublishConfig(audio_dir=tmp_path),
    )


async def test_every_provider_down_publishes_nothing_and_pushes_an_alert(
    conn: Connection,
    engine: Engine,
    config: PipelineConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    feed = Feed(rss(6))
    alerts: list[httpx.Request] = []

    def new_client(**_: object) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            if str(request.url) == FEED_URL:
                feed.requests.append(request)
                return httpx.Response(200, content=feed.body)
            alerts.append(request)
            return httpx.Response(200)

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))

    # Normalize runs offline; every attempt to script, on either provider, fails.
    offline = OfflineLLMClient(RESPONDERS)
    primary = ByTask({SCRIPT_TASK: Provider(down())}, offline)
    secondary = ByTask({SCRIPT_TASK: Provider(down())}, offline)
    llm = fallback(primary, secondary, Sleeps())
    tts_client = FakeTTSClient()
    real_pipeline = run_command.run_pipeline
    checkpoints = Checkpoints(conn)

    async def on_the_test_connection(_conn: Connection, **kwargs: object) -> object:
        return await real_pipeline(conn, **(kwargs | {"checkpoint": checkpoints}))  # type: ignore[arg-type]

    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    monkeypatch.setattr(
        run_command, "preflight", lambda: run_command.Preflight(llm, tts_client, [SOURCE])
    )
    monkeypatch.setattr(run_command, "new_client", new_client)
    monkeypatch.setattr(run_command, "run_pipeline", on_the_test_connection)
    # Its own connection would wait on the test transaction's locks.
    monkeypatch.setattr(run_command, "sessionize_best_effort", lambda _engine: None)
    monkeypatch.setattr(run_command.PipelineConfig, "from_env", staticmethod(lambda: config))
    # The run's row, kept here for the same reason.
    written: list[run_command.runs.RunRecord] = []
    monkeypatch.setattr(run_command, "write_run_best_effort", lambda _e, row: written.append(row))
    # And the spend read before the run (EAR-B38): the real one, on the test's connection.
    real_spend = run_command.spend_so_far
    monkeypatch.setattr(run_command, "spend_so_far", lambda _c, **kw: real_spend(conn, **kw))

    assert await run_command._main(DAY) == 1

    # The failed run still leaves its row, naming the stage and timing it.
    (row,) = written
    assert row.outcome == "script"
    assert row.episode_date == DAY
    assert "script" in row.stage_ms and "sessionize" in row.stage_ms
    assert row.grounding_checked is not None

    assert [e["status"] for e in episodes(conn)] == ["failed"]
    assert episodes(conn)[0]["audio_url"] is None
    assert tts_client.requests == []
    assert list(tmp_path.glob("*.mp3")) == []
    assert len(alerts) == 1
    assert alerts[0].headers["title"] == "earbrief: no script, nothing published"
    assert b"no provider could complete script" in alerts[0].content

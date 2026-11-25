"""Stage 2: batched extraction, validation with one retry, and the content-hash cache.

Every test binds :class:`FakeLLMClient`, which raises on a call it was not
scripted for. So "a re-run makes 0 model calls" is proved by giving the re-run
no replies at all.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief.llm import (
    EMBEDDING_DIMS,
    Completion,
    FakeLLMClient,
    LLMRequest,
    OfflineLLMClient,
    TokenBudget,
)
from earbrief.normalize import (
    BATCH_SIZE,
    RESPONDERS,
    SYSTEM_PROMPT,
    NormalizeConfig,
    main,
    normalize,
    parse_reply,
    plain_text,
    prompt_items,
    validate_entry,
)

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent / "fixtures" / "normalize"
CONFIG = NormalizeConfig(model="small", embed_model="embed")


def valid_entry(raw_item_id: int, **overrides: Any) -> dict[str, Any]:
    entry = {
        "raw_item_id": raw_item_id,
        "title": f"Headline {raw_item_id}",
        "summary": "Something happened. It was reported.",
        "topics": ["world"],
        "entities": [{"name": "Somewhere", "type": "place"}],
        "event_type": "news",
        "claim_type": "reported_fact",
        "cites_source": None,
        "importance": 3,
    }
    return entry | overrides


def answer_all(**overrides: Any) -> Callable[[LLMRequest], str]:
    """A reply that answers every item in the request validly."""

    def reply(request: LLMRequest) -> str:
        ids = [item["raw_item_id"] for item in prompt_items(request)]
        return json.dumps({"items": [valid_entry(i, **overrides) for i in ids]})

    return reply


def answer_except(bad: Callable[[int], bool]) -> Callable[[LLMRequest], str]:
    """Valid for every item except those ``bad`` picks, which get importance 9."""

    def reply(request: LLMRequest) -> str:
        ids = [item["raw_item_id"] for item in prompt_items(request)]
        return json.dumps({"items": [valid_entry(i, importance=9 if bad(i) else 3) for i in ids]})

    return reply


class RawItems:
    def __init__(self, conn: Connection, source_id: int) -> None:
        self.conn = conn
        self.source_id = source_id
        self.n = 0

    def add(
        self,
        *,
        content_hash: str | None = None,
        source_id: int | None = None,
        published_at: dt.datetime | None = None,
    ) -> int:
        self.n += 1
        return self.conn.execute(
            text("""
                INSERT INTO raw_items (source_id, external_id, url, raw_title, raw_body,
                                       content_hash, published_at)
                VALUES (:source_id, :ext, :url, :title, :body, :hash, :published_at)
                RETURNING id
            """),
            {
                "source_id": source_id or self.source_id,
                "ext": f"ext-{self.n}",
                "url": f"https://example.invalid/{self.n}",
                "title": f"<b>Raw</b> title {self.n}",
                "body": f"<p>Body {self.n} &amp; more.</p>",
                "hash": content_hash or f"hash-{self.n}",
                "published_at": published_at,
            },
        ).scalar_one()

    def many(self, count: int) -> list[int]:
        return [self.add() for _ in range(count)]


@pytest.fixture
def raw(conn: Connection, new_source: NewSource) -> RawItems:
    return RawItems(conn, new_source("Guardian", source_class="outlet", trust_score=0.8))


def budget(limit: int = 10_000_000) -> TokenBudget:
    return TokenBudget(limit=limit)


async def run(
    conn: Connection,
    client: FakeLLMClient | OfflineLLMClient,
    *,
    config: NormalizeConfig = CONFIG,
    tokens: TokenBudget | None = None,
    limit: int | None = None,
    window: tuple[dt.datetime, dt.datetime] | None = None,
    reserve: int = 0,
):
    return await normalize(
        conn,
        client,
        config=config,
        budget=tokens or budget(),
        limit=limit,
        window=window,
        reserve=reserve,
    )


def items(conn: Connection) -> dict[int, dict[str, Any]]:
    rows = conn.execute(
        text("""
            SELECT raw_item_id, title, summary, topics, entities, event_type, claim_type,
                   cites_source, importance, vector_dims(embedding) AS dims, model_version
            FROM items
        """)
    ).mappings()
    return {row["raw_item_id"]: dict(row) for row in rows}


# ── The stage ──────────────────────────────────────────────────────────────


async def test_writes_every_field_and_a_1536_dim_embedding(conn: Connection, raw: RawItems) -> None:
    ids = raw.many(3)
    client = FakeLLMClient(
        [answer_all(cites_source="The Athletic", claim_type="analysis", importance=4)]
    )

    report = await run(conn, client)

    rows = items(conn)
    assert set(rows) == set(ids)
    row = rows[ids[0]]
    assert row["title"] == f"Headline {ids[0]}"
    assert row["topics"] == ["world"]
    assert row["entities"] == [{"name": "Somewhere", "type": "place"}]
    assert (row["event_type"], row["claim_type"]) == ("news", "analysis")
    assert row["cites_source"] == "The Athletic"
    assert row["importance"] == 4
    assert row["dims"] == EMBEDDING_DIMS
    assert row["model_version"] == CONFIG.model_version
    assert (report.written, report.completions, report.embed_calls) == (3, 1, 1)


async def test_the_prompt_carries_plain_text_and_the_source(
    conn: Connection, raw: RawItems
) -> None:
    raw.many(1)
    client = FakeLLMClient([answer_all()])

    await run(conn, client)

    request = client.requests[0]
    assert request.model == "small"
    assert request.system == SYSTEM_PROMPT
    assert request.task == "normalize"
    (item,) = prompt_items(request)
    assert item["source"] == "Guardian"
    assert item["title"] == "Raw title 1"
    assert item["body"] == "Body 1 & more."


async def test_batches_ten_items_per_call(conn: Connection, raw: RawItems) -> None:
    raw.many(23)
    client = FakeLLMClient([answer_all()] * 3)

    report = await run(conn, client)

    assert [len(prompt_items(r)) for r in client.requests] == [BATCH_SIZE, BATCH_SIZE, 3]
    assert len(client.embed_requests) == 3
    assert report.written == 23


async def test_a_rerun_makes_zero_model_calls(conn: Connection, raw: RawItems) -> None:
    raw.many(12)
    await run(conn, FakeLLMClient([answer_all()] * 2))

    again = FakeLLMClient([])  # any call at all raises
    report = await run(conn, again)

    assert again.calls == 0
    assert report.considered == 0
    assert len(items(conn)) == 12


async def test_an_invalid_entry_is_retried_once_and_then_dropped(
    conn: Connection, raw: RawItems
) -> None:
    ids = raw.many(4)
    bad = ids[1]
    client = FakeLLMClient([answer_except(lambda i: i == bad)] * 2)

    report = await run(conn, client)

    assert len(client.requests) == 2
    assert [item["raw_item_id"] for item in prompt_items(client.requests[1])] == [bad]
    assert set(items(conn)) == set(ids) - {bad}
    assert (report.rejected, report.rejected_ids) == (1, [bad])

    # The verdict is cached, so the dropped entry costs nothing tomorrow either.
    again = FakeLLMClient([])
    await run(conn, again)
    assert again.calls == 0


async def test_an_entry_fixed_on_retry_is_kept(conn: Connection, raw: RawItems) -> None:
    ids = raw.many(2)
    client = FakeLLMClient([answer_except(lambda i: i == ids[0]), answer_all()])

    report = await run(conn, client)

    assert set(items(conn)) == set(ids)
    assert report.rejected == 0


async def test_an_unparseable_reply_retries_the_whole_batch_once(
    conn: Connection, raw: RawItems
) -> None:
    raw.many(3)
    client = FakeLLMClient(["Sorry, I can't help with that.", "still not json"])

    report = await run(conn, client)

    assert len(client.requests) == 2
    assert len(prompt_items(client.requests[1])) == 3
    assert client.embed_requests == []
    assert items(conn) == {}
    assert report.rejected == 3


async def test_a_recorded_messy_reply_keeps_only_the_valid_entry(
    conn: Connection, raw: RawItems
) -> None:
    """A code fence, a duplicate id, an id nobody sent, and importance 7."""
    older, newer = raw.many(2)
    # Prompts list newest first, so "#0" in the recording is the newer row.
    first, second = newer, older
    recorded = (FIXTURES / "messy_reply.txt").read_text()

    def replay(request: LLMRequest) -> str:
        ids = [item["raw_item_id"] for item in prompt_items(request)]
        return re.sub(r'"#(\d+)"', lambda m: str(ids[int(m.group(1))]), recorded)

    client = FakeLLMClient([replay, "{}"])

    report = await run(conn, client)

    rows = items(conn)
    assert set(rows) == {first}
    assert rows[first]["title"] == "EU agrees new sanctions package on Russia"
    assert rows[first]["cites_source"] == "Reuters"
    assert report.rejected_ids == [second]


async def test_a_recorded_live_reply_is_accepted_whole(conn: Connection, raw: RawItems) -> None:
    """A real gpt-4.1-mini reply (EAR-34): bare JSON, no fence, every entry valid.

    If the prompt or the validator drifts from what the live model emits, this
    fails offline instead of a night's items being rejected.
    """
    rows = raw.many(4)
    recorded = (FIXTURES / "live_reply_gpt-4.1-mini.txt").read_text()

    def replay(request: LLMRequest) -> str:
        ids = [item["raw_item_id"] for item in prompt_items(request)]
        return re.sub(r'"#(\d+)"', lambda m: str(ids[int(m.group(1))]), recorded)

    client = FakeLLMClient([replay])

    report = await run(conn, client)

    written = items(conn)
    assert set(written) == set(rows)
    assert report.rejected_ids == []
    # Prompts list newest first, so "#1" in the recording is the second-newest row.
    outage = written[rows[-2]]
    assert outage["claim_type"] == "reported_fact"
    assert outage["importance"] == 4


async def test_a_quiz_is_written_as_not_news(conn: Connection, raw: RawItems) -> None:
    """EAR-B19: the closed ``not_news`` value survives validation and the items CHECK."""
    quiz, news = raw.many(2)

    def reply(request: LLMRequest) -> str:
        return json.dumps({"items": [
            valid_entry(quiz, title="Quiz to identify Formula 1 tracks from single images",
                        event_type="quiz", claim_type="not_news", importance=1),
            valid_entry(news),
        ]})  # fmt: skip

    report = await run(conn, FakeLLMClient([reply]))

    rows = items(conn)
    assert rows[quiz]["claim_type"] == "not_news"
    assert rows[news]["claim_type"] == "reported_fact"
    assert report.rejected_ids == []


async def test_a_recorded_live_reply_marks_quizzes_not_news(
    conn: Connection, raw: RawItems
) -> None:
    """A real gpt-4.1-mini reply under prompt n2 (EAR-B19).

    The batch was Formula 1's "QUIZ: Can you identify these F1 tracks from just
    one picture?" and BBC Sport's "Who am I? Plus today's other quizzes" between
    a Starship launch and a golf result.
    """
    rows = raw.many(4)
    recorded = (FIXTURES / "live_reply_gpt-4.1-mini_quizzes.txt").read_text()

    def replay(request: LLMRequest) -> str:
        ids = [item["raw_item_id"] for item in prompt_items(request)]
        return re.sub(r'"#(\d+)"', lambda m: str(ids[int(m.group(1))]), recorded)

    report = await run(conn, FakeLLMClient([replay]))

    written = items(conn)
    assert report.rejected_ids == []
    # Newest first: "#0" is the newest row.
    newest_first = rows[::-1]
    claim_types = [written[i]["claim_type"] for i in newest_first]
    assert claim_types == ["reported_fact", "not_news", "reported_fact", "not_news"]


async def test_the_same_text_from_two_sources_costs_one_extraction(
    conn: Connection, raw: RawItems, new_source: NewSource
) -> None:
    other = new_source("BBC", source_class="outlet", trust_score=0.8)
    a = raw.add(content_hash="syndicated")
    b = raw.add(content_hash="syndicated", source_id=other)
    client = FakeLLMClient([answer_all()])

    await run(conn, client)

    assert len(prompt_items(client.requests[0])) == 1
    assert set(items(conn)) == {a, b}

    # Tomorrow the feed re-issues it under a new guid: a cache hit, no call.
    c = raw.add(content_hash="syndicated")
    again = FakeLLMClient([])
    report = await run(conn, again)
    assert again.calls == 0
    assert report.cache_hits == 1
    assert c in items(conn)


async def test_a_new_model_version_misses_the_cache_and_updates_rows(
    conn: Connection, raw: RawItems
) -> None:
    ids = raw.many(2)
    await run(conn, FakeLLMClient([answer_all()]))

    newer = NormalizeConfig(model="small-v2", embed_model="embed")
    client = FakeLLMClient([answer_all(importance=5)])
    await run(conn, client, config=newer)

    rows = items(conn)
    assert len(client.requests) == 1
    assert {rows[i]["model_version"] for i in ids} == {newer.model_version}
    assert {rows[i]["importance"] for i in ids} == {5}


async def test_newest_first_and_limit(conn: Connection, raw: RawItems) -> None:
    ids = raw.many(15)
    client = FakeLLMClient([answer_all()] * 2)

    report = await run(conn, client, limit=12)

    assert report.considered == 12
    assert set(items(conn)) == set(ids[-12:])
    assert prompt_items(client.requests[0])[0]["raw_item_id"] == ids[-1]


WINDOW = (dt.datetime(2026, 11, 21, tzinfo=dt.UTC), dt.datetime(2026, 11, 23, tzinfo=dt.UTC))


async def test_the_window_goes_first_whatever_the_ids(conn: Connection, raw: RawItems) -> None:
    start, end = WINDOW
    hour = dt.timedelta(hours=1)
    today = [raw.add(published_at=end - n * hour) for n in (5, 1, 3)]
    # Ingested later, so higher ids: a month-old backlog, an item dated after
    # the window (a wrong feed clock), and one with no date, fetched now.
    old = [raw.add(published_at=start - n * dt.timedelta(days=1)) for n in (30, 2)]
    future = raw.add(published_at=end + hour)
    undated = raw.add()
    client = FakeLLMClient([answer_all()] * 2)

    await run(conn, client, window=WINDOW)

    sent = [item["raw_item_id"] for r in client.requests for item in prompt_items(r)]
    # The window newest first, then the rest newest first: fetched_at stands in
    # for the missing date, and the test's transaction began after the window.
    assert sent == [today[1], today[2], today[0], undated, future, old[1], old[0]]


async def test_without_a_window_publication_time_orders_not_ids(
    conn: Connection, raw: RawItems
) -> None:
    start, _ = WINDOW
    newer = raw.add(published_at=start)
    older = raw.add(published_at=start - dt.timedelta(days=3))
    client = FakeLLMClient([answer_all()])

    await run(conn, client)

    assert [i["raw_item_id"] for i in prompt_items(client.requests[0])] == [newer, older]


async def test_the_reserve_is_left_unspent(conn: Connection, raw: RawItems) -> None:
    raw.many(30)

    def costly(request: LLMRequest) -> Completion:
        return Completion(answer_all()(request), input_tokens=900, output_tokens=200)

    client = FakeLLMClient([costly] * 3)
    tokens = budget(limit=5_000)

    report = await run(conn, client, tokens=tokens, reserve=3_000)

    # 1,100 a call: after two, only the reserve and less is left.
    assert len(client.requests) == 2
    assert report.budget_exhausted
    assert report.written == 2 * BATCH_SIZE
    assert tokens.limit - tokens.used >= 2_000


async def test_the_token_cap_stops_the_run_and_keeps_what_was_paid_for(
    conn: Connection, raw: RawItems
) -> None:
    raw.many(30)

    def costly(request: LLMRequest) -> Completion:
        return Completion(answer_all()(request), input_tokens=900, output_tokens=200)

    client = FakeLLMClient([costly] * 3)
    tokens = budget(limit=1_000)

    report = await run(conn, client, tokens=tokens)

    assert report.budget_exhausted
    assert len(client.requests) == 1
    assert report.written == BATCH_SIZE
    assert len(items(conn)) == BATCH_SIZE
    assert tokens.used >= tokens.limit


async def test_no_retry_once_the_cap_is_spent_and_the_entry_waits(
    conn: Connection, raw: RawItems
) -> None:
    ids = raw.many(2)

    def costly(request: LLMRequest) -> Completion:
        text_ = answer_except(lambda i: i == ids[0])(request)
        return Completion(text_, input_tokens=2_000)

    client = FakeLLMClient([costly])

    report = await run(conn, client, tokens=budget(limit=1_000))

    assert len(client.requests) == 1
    assert report.deferred == 1
    assert report.rejected == 0
    assert set(items(conn)) == {ids[1]}
    # Not cached as rejected: the next run asks again.
    retry = FakeLLMClient([answer_all()])
    await run(conn, retry)
    assert ids[0] in items(conn)


async def test_the_offline_client_runs_the_stage_end_to_end(
    conn: Connection, raw: RawItems
) -> None:
    ids = raw.many(11)

    report = await run(conn, OfflineLLMClient(RESPONDERS))

    rows = items(conn)
    assert set(rows) == set(ids)
    assert all(r["topics"] and r["claim_type"] and r["importance"] for r in rows.values())
    assert report.written == 11


# ── Validation ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "overrides",
    [
        {"claim_type": "rumour"},
        {"importance": 0},
        {"importance": 6},
        {"importance": True},
        {"importance": "3"},
        {"topics": []},
        {"topics": ["a", "b", "c", "d", "e", "f"]},
        {"topics": "world"},
        {"entities": [{"name": "X", "type": "alien"}]},
        {"entities": [{"type": "org"}]},
        {"entities": {"name": "X", "type": "org"}},
        {"title": "  "},
        {"summary": None},
        {"cites_source": 5},
    ],
)
def test_validate_entry_rejects(overrides: dict[str, Any]) -> None:
    assert validate_entry(valid_entry(1, **overrides)) is None


@pytest.mark.parametrize("claim_type", ["feature", "quiz", "not news", "listicle", None])
def test_validate_entry_rejects_a_claim_type_outside_the_closed_set(claim_type: Any) -> None:
    assert validate_entry(valid_entry(1, claim_type=claim_type)) is None


def test_the_prompt_defines_not_news_for_quizzes_puzzles_and_listicles() -> None:
    assert "speculation|not_news" in SYSTEM_PROMPT
    for kind in ("quiz", "puzzle", "listicle", '"guess the ..."'):
        assert kind in SYSTEM_PROMPT


def test_validate_entry_trims_and_normalizes_an_empty_citation() -> None:
    extraction = validate_entry(valid_entry(1, title="  Clean  ", cites_source=" "))

    assert extraction is not None
    assert extraction["title"] == "Clean"
    assert extraction["cites_source"] is None
    assert "raw_item_id" not in extraction


def test_parse_reply_ignores_unsent_ids_and_bool_ids() -> None:
    reply = json.dumps({"items": [valid_entry(1), valid_entry(2), valid_entry(True)]})

    assert set(parse_reply(reply, {1})) == {1}


def test_plain_text_strips_tags_entities_and_caps_length() -> None:
    assert plain_text("<p>A&nbsp;<b>bold</b>\n claim</p>") == "A bold claim"
    assert len(plain_text("x" * 5000)) == 1500
    assert plain_text(None) == ""


# ── Command ────────────────────────────────────────────────────────────────


def test_the_command_refuses_to_guess_a_provider(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)

    assert main(["--limit", "1"]) == 2
    assert "LLM_PROVIDER is not set" in capsys.readouterr().err


def test_the_command_refuses_an_unknown_provider(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")

    assert main([]) == 2
    assert "'anthropic' has no client" in capsys.readouterr().err


def test_limit_must_be_positive(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--limit", "0"])

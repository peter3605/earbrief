"""Stage 5: selection, the structured script, validation with one retry, and the writes.

Every test binds :class:`FakeLLMClient`, which raises on a call it was not
scripted for. Replies are callables that read the story ids out of the prompt,
because those ids are created by the stage and cannot be known in advance.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from conftest import NewSource
from earbrief.cluster import cluster
from earbrief.grounding import MIN_BUDGET_SECONDS, spoken_seconds
from earbrief.llm import Completion, FakeLLMClient, LLMRequest, OfflineLLMClient, TokenBudget
from earbrief.script import (
    MAX_SEGMENT_SECONDS,
    MAX_SEGMENTS,
    MIN_SEGMENT_SECONDS,
    MIN_SEGMENTS,
    RESPONDERS,
    EpisodeLockedError,
    NotEnoughStoriesError,
    ScriptConfig,
    ScriptError,
    ScriptReport,
    main,
    parse_reply,
    prompt_payload,
    script,
    window,
)

pytestmark = pytest.mark.anyio

DAY = dt.date(2026, 11, 8)
NOON = dt.datetime(2026, 11, 8, 12, tzinfo=dt.UTC)
VOICE = Path(__file__).resolve().parents[1] / "prompts" / "voice.md"
CONFIG = ScriptConfig(model="large", length_budget_s=420, voice_path=VOICE)

TOPICS = [
    "Senate passes transit funding bill",
    "Ravens beat Steelers in overtime",
    "Nvidia reports record quarterly revenue",
    "WHO declares measles outbreak in Europe",
    "Metro opens Silver Line extension",
    "Federal Reserve holds interest rates steady",
    "Researchers map octopus neural circuits",
    "Capitals sign veteran goaltender",
    "Earthquake strikes northern Japan",
    "Apple settles antitrust case in Brussels",
]


class Items:
    """Inserts normalized items (with their raw rows), taking the sources in turn.

    One source is the usual case. Give several where a test needs more stories
    than one source may fill (:data:`earbrief.rank.MAX_PER_SOURCE`).
    """

    def __init__(self, conn: Connection, source_id: int, *more: int) -> None:
        self.conn = conn
        self.source_ids = (source_id, *more)
        self.n = 0

    def add(
        self,
        title: str | None = None,
        *,
        importance: int = 3,
        claim_type: str = "reported_fact",
        published_at: dt.datetime | None = NOON,
        cites_source: str | None = None,
        axis: int | None = None,
    ) -> int:
        """Insert an item. Items cluster together only if given the same ``axis``."""
        self.n += 1
        raw_id = self.conn.execute(
            text("""
                INSERT INTO raw_items (source_id, external_id, url, raw_title, published_at,
                                       content_hash)
                VALUES (:source_id, :ext, :url, 'raw', :published_at, :hash)
                RETURNING id
            """),
            {
                "source_id": self.source_ids[(self.n - 1) % len(self.source_ids)],
                "ext": f"ext-{self.n}",
                "url": f"https://example.invalid/{self.n}",
                "published_at": published_at,
                "hash": f"hash-{self.n}",
            },
        ).scalar_one()
        return self.conn.execute(
            text("""
                INSERT INTO items (raw_item_id, title, summary, topics, entities, event_type,
                                   claim_type, cites_source, importance, embedding,
                                   model_version)
                VALUES (:raw_id, :title, :summary, '{general}',
                        '[{"name": "Somewhere", "type": "place"}]', 'news', :claim_type,
                        :cites_source, :importance,
                        (SELECT array_agg(CASE WHEN g = :axis THEN 1.0 ELSE 0.0 END
                                          ORDER BY g)::real[]::vector
                         FROM generate_series(1, 1536) g), 'test')
                RETURNING id
            """),
            {
                "raw_id": raw_id,
                "title": title or TOPICS[(self.n - 1) % len(TOPICS)],
                "summary": f"Summary {self.n}. It was reported.",
                "claim_type": claim_type,
                "cites_source": cites_source,
                "importance": importance,
                "axis": axis if axis is not None else self.n,
            },
        ).scalar_one()

    def many(self, count: int, **kwargs: Any) -> list[int]:
        return [self.add(**kwargs) for _ in range(count)]


@pytest.fixture
def items(conn: Connection, new_source: NewSource) -> Items:
    # Above the single-source threshold, so these tests are about the script stage,
    # and four outlets in turn, so no ten stories hit the per-source cap.
    return Items(
        conn,
        *(
            new_source(name, source_class="outlet", trust_score=0.9)
            for name in ("Guardian", "BBC", "NPR", "PBS")
        ),
    )


def story_ids(request: LLMRequest) -> list[int]:
    return [s["story_id"] for s in prompt_payload(request)["stories"]]


def segment(story_id: int, **overrides: Any) -> dict[str, Any]:
    return {"story_id": story_id, "text": f"Story {story_id} happened.", "est_seconds": 60} | (
        overrides
    )


def full_length(text: str) -> str:
    """``text`` repeated until it reads within the segment budget, which grounding requires."""
    padded = text
    while spoken_seconds(padded) < MIN_BUDGET_SECONDS:
        padded += f" {text}"
    return padded


def grounded(story: dict[str, Any]) -> dict[str, Any]:
    """A segment that passes grounding: it says only what its story says, at full length."""
    body = f"{story['title']}. {story['summary']} That is from {story['source']}."
    return segment(story["story_id"], text=full_length(body))


def answer(
    edit: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] = lambda s: s,
    **document: Any,
) -> Callable[[LLMRequest], str]:
    """A reply covering every story sent, passed through ``edit`` first."""

    def reply(request: LLMRequest) -> str:
        body = {
            "open": "Good morning. Here is the news.",
            "segments": edit([grounded(s) for s in prompt_payload(request)["stories"]]),
            "signoff": "That is all for today.",
        }
        return json.dumps(body | document)

    return reply


async def run(
    conn: Connection,
    client: FakeLLMClient | OfflineLLMClient,
    *,
    date: dt.date = DAY,
    tokens: TokenBudget | None = None,
    report: ScriptReport | None = None,
) -> ScriptReport:
    cluster(conn, episode_date=date)
    return await script(
        conn,
        client,
        episode_date=date,
        config=CONFIG,
        budget=tokens or TokenBudget(limit=10_000_000),
        report=report,
    )


def segments(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        text("""
            SELECT g.position, g.kind, g.story_id, g.script_text, g.est_seconds,
                   st.canonical_item_id AS item_id
            FROM segments g LEFT JOIN stories st ON st.id = g.story_id
            ORDER BY g.episode_id, g.position
        """)
    ).mappings()
    return [dict(r) for r in rows]


def episode_status(conn: Connection, date: dt.date = DAY) -> str | None:
    return conn.execute(
        text("SELECT status FROM episodes WHERE episode_date = :d"), {"d": date}
    ).scalar()


# ── The stage ──────────────────────────────────────────────────────────────


async def test_writes_an_open_the_story_segments_and_a_signoff(
    conn: Connection, items: Items
) -> None:
    items.many(6)

    report = await run(conn, FakeLLMClient([answer()]))

    rows = segments(conn)
    assert [r["kind"] for r in rows] == ["open"] + ["story"] * 6 + ["signoff"]
    assert [r["position"] for r in rows] == list(range(8))
    assert all(r["script_text"] for r in rows)
    assert rows[0]["story_id"] is None and rows[-1]["story_id"] is None
    assert all(
        MIN_SEGMENT_SECONDS <= r["est_seconds"] <= MAX_SEGMENT_SECONDS
        for r in rows
        if r["kind"] == "story"
    )
    assert all(r["est_seconds"] > 0 for r in rows)
    assert episode_status(conn) == "scripted"
    assert report.segments_written == 8
    assert report.completions == 1


async def test_takes_the_top_seven_by_importance(conn: Connection, items: Items) -> None:
    low = items.many(3, importance=1)
    high = items.many(7, importance=4)

    await run(conn, FakeLLMClient([answer()]))

    aired = {r["item_id"] for r in segments(conn) if r["kind"] == "story"}
    assert aired == set(high)
    assert not aired & set(low)


async def test_story_segments_record_their_predicted_score(conn: Connection, items: Items) -> None:
    items.many(5)

    await run(conn, FakeLLMClient([answer()]))

    rows = conn.execute(text("SELECT kind, predicted_score FROM segments ORDER BY position")).all()
    assert all((score is None) == (kind != "story") for kind, score in rows)
    assert any(score is not None and score > 0 for _, score in rows)


async def test_items_of_one_story_air_once_as_its_canonical_item(
    conn: Connection, new_source: NewSource, items: Items
) -> None:
    wire = Items(conn, new_source("Reuters", trust_score=0.95))
    wire.n = 100  # keeps its external ids and axes clear of ``items``
    items.add("Fed raises interest rates", axis=1000)
    canonical = wire.add("Federal Reserve raises rates", axis=1000)
    items.add("Ravens beat Steelers", axis=1001)

    await run(conn, FakeLLMClient([answer()]))

    aired = [r["item_id"] for r in segments(conn) if r["kind"] == "story"]
    assert len(aired) == 2
    assert canonical in aired


async def test_a_rerun_replaces_the_script(conn: Connection, items: Items) -> None:
    items.many(5)
    await run(conn, FakeLLMClient([answer()]))

    await run(conn, FakeLLMClient([answer(signoff="A new sign-off.")]))

    rows = segments(conn)
    assert len(rows) == 7
    assert rows[-1]["script_text"] == "A new sign-off."


async def test_the_prompt_carries_the_voice_guide_rules_and_payload(
    conn: Connection, items: Items
) -> None:
    items.add("Paper cites a study", cites_source="Nature")
    items.many(4)
    client = FakeLLMClient([answer()])

    await run(conn, client)

    request = client.requests[0]
    assert request.task == "script"
    assert request.model == "large"
    assert "Use only facts in the payload" in (request.system or "")
    assert VOICE.read_text().strip().splitlines()[0] in (request.system or "")
    payload = prompt_payload(request)
    assert payload["date"] == "2026-11-08"
    assert payload["length_budget_s"] == 420
    cited = next(s for s in payload["stories"] if s["title"] == "Paper cites a study")
    assert cited["cites_source"] == "Nature"
    assert cited["source"] == "Guardian"
    assert set(cited) == {
        "story_id", "title", "summary", "entities", "claim_type", "source", "cites_source",
        "needs_attribution",
    }  # fmt: skip


async def test_the_voice_guide_is_read_at_run_time(
    conn: Connection, items: Items, tmp_path: Path
) -> None:
    items.many(5)
    voice = tmp_path / "voice.md"
    voice.write_text("Speak like a lighthouse keeper.")
    client = FakeLLMClient([answer()])
    cluster(conn, episode_date=DAY)

    await script(
        conn,
        client,
        episode_date=DAY,
        config=ScriptConfig(model="large", length_budget_s=420, voice_path=voice),
        budget=TokenBudget(limit=10_000_000),
    )

    assert "lighthouse keeper" in (client.requests[0].system or "")


# ── Selection ──────────────────────────────────────────────────────────────


async def test_no_speculation_and_at_most_one_analysis(conn: Connection, items: Items) -> None:
    rumour = items.add("Star striker linked with move", importance=5, claim_type="speculation")
    first = items.add("Why the budget deal matters", importance=5, claim_type="analysis")
    second = items.add("What the ruling means for tech", importance=4, claim_type="analysis")
    items.many(5)

    await run(conn, FakeLLMClient([answer()]))

    aired = {r["item_id"] for r in segments(conn)}
    assert rumour not in aired
    assert first in aired
    assert second not in aired


async def test_only_the_episode_window_is_used(conn: Connection, items: Items) -> None:
    stale = items.add(importance=5, published_at=NOON - dt.timedelta(days=3))
    tomorrow = items.add(importance=5, published_at=NOON + dt.timedelta(days=1))
    # Undated items count from fetched_at. It is pinned rather than left at
    # now(), so the result does not depend on the day the suite runs.
    undated = items.add(importance=5, published_at=None)
    undated_stale = items.add(importance=5, published_at=None)
    fetched(conn, undated, NOON)
    fetched(conn, undated_stale, NOON - dt.timedelta(days=3))
    items.many(5)

    await run(conn, FakeLLMClient([answer()]))

    aired = {r["item_id"] for r in segments(conn)}
    assert stale not in aired
    assert tomorrow not in aired
    assert undated in aired
    assert undated_stale not in aired


def fetched(conn: Connection, item_id: int, at: dt.datetime) -> None:
    conn.execute(
        text("""
            UPDATE raw_items r SET fetched_at = :at
            FROM items i WHERE i.raw_item_id = r.id AND i.id = :id
        """),
        {"at": at, "id": item_id},
    )


async def test_an_item_aired_yesterday_is_not_picked_again(conn: Connection, items: Items) -> None:
    # Yesterday's episode draws on the 7th and 8th; today's on the 8th and 9th.
    shared = items.many(5, importance=5)
    fresh = items.many(5, published_at=NOON + dt.timedelta(days=1))
    await run(conn, FakeLLMClient([answer()]))

    await run(conn, FakeLLMClient([answer()]), date=DAY + dt.timedelta(days=1))

    today = conn.execute(
        text("""
            SELECT st.canonical_item_id FROM segments g
            JOIN stories st ON st.id = g.story_id
            JOIN episodes e ON e.id = g.episode_id
            WHERE e.episode_date = :d
        """),
        {"d": DAY + dt.timedelta(days=1)},
    ).scalars()
    assert set(today) == set(fresh)
    assert not set(shared) & set(fresh)


async def test_a_thin_day_makes_a_short_episode(conn: Connection, items: Items) -> None:
    items.many(MIN_SEGMENTS - 2)

    report = await run(conn, FakeLLMClient([answer()]))

    assert [r["kind"] for r in segments(conn)] == ["open", "story", "story", "story", "signoff"]
    assert report.picked == MIN_SEGMENTS - 2
    assert episode_status(conn) == "scripted"


async def test_a_short_draft_must_keep_every_story_sent(conn: Connection, items: Items) -> None:
    items.many(3)
    client = FakeLLMClient([answer(lambda segs: segs[:2]), answer(lambda segs: segs[:2])])

    with pytest.raises(ScriptError, match="two unusable drafts"):
        await run(conn, client)

    assert segments(conn) == []


async def test_no_eligible_story_makes_no_call(conn: Connection, items: Items) -> None:
    with pytest.raises(NotEnoughStoriesError):
        await run(conn, FakeLLMClient([]))

    assert segments(conn) == []
    assert episode_status(conn) == "failed"


# ── Validation and retry ───────────────────────────────────────────────────


async def test_an_out_of_range_segment_is_dropped_and_the_rest_kept(
    conn: Connection, items: Items
) -> None:
    items.many(7)

    def mangle(segs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        segs[0]["est_seconds"] = 30
        segs[1]["est_seconds"] = 120
        return segs

    report = await run(conn, FakeLLMClient([answer(mangle)]))

    assert len([r for r in segments(conn) if r["kind"] == "story"]) == 5
    assert report.dropped_segments == 2
    assert report.completions == 1


async def test_an_unusable_draft_is_retried_once(conn: Connection, items: Items) -> None:
    items.many(5)
    client = FakeLLMClient(["not json", answer()])

    report = await run(conn, client)

    assert report.completions == 2
    assert episode_status(conn) == "scripted"
    assert client.requests[0].prompt == client.requests[1].prompt


async def test_two_unusable_drafts_fail_the_episode_and_write_nothing(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    short = answer(lambda segs: segs[:4])

    with pytest.raises(ScriptError, match="two unusable drafts"):
        await run(conn, FakeLLMClient([short, short]))

    assert segments(conn) == []
    assert episode_status(conn) == "failed"


async def test_a_failed_regeneration_keeps_the_earlier_script(
    conn: Connection, items: Items
) -> None:
    items.many(5)
    await run(conn, FakeLLMClient([answer()]))

    with pytest.raises(ScriptError):
        await run(conn, FakeLLMClient(["{}", "{}"]))

    assert len(segments(conn)) == 7
    assert episode_status(conn) == "scripted"


async def test_the_token_cap_stops_before_a_call(conn: Connection, items: Items) -> None:
    items.many(5)
    spent = TokenBudget(limit=100, used=100)

    with pytest.raises(ScriptError, match="token cap"):
        await run(conn, FakeLLMClient([]), tokens=spent)

    assert episode_status(conn) == "failed"


async def test_the_cap_reached_by_the_first_call_skips_the_retry(
    conn: Connection, items: Items
) -> None:
    items.many(5)
    report = ScriptReport()

    with pytest.raises(ScriptError, match="token cap"):
        await run(
            conn,
            FakeLLMClient([Completion("x", input_tokens=5)]),
            tokens=TokenBudget(limit=1),
            report=report,
        )

    assert report.completions == 1


async def test_a_published_episode_is_not_rewritten(conn: Connection, items: Items) -> None:
    items.many(5)
    await run(conn, FakeLLMClient([answer()]))
    conn.execute(text("UPDATE episodes SET status = 'published'"))

    with pytest.raises(EpisodeLockedError):
        await run(conn, FakeLLMClient([]))

    assert episode_status(conn) == "published"


async def test_the_offline_client_runs_the_stage_end_to_end(conn: Connection, items: Items) -> None:
    items.many(9)

    report = await run(conn, OfflineLLMClient(RESPONDERS))

    rows = segments(conn)
    stories = [r for r in rows if r["kind"] == "story"]
    assert len(stories) == MAX_SEGMENTS
    assert rows[0]["kind"] == "open" and rows[-1]["kind"] == "signoff"
    assert "2026-11-08" in rows[0]["script_text"]
    assert all(MIN_SEGMENT_SECONDS <= r["est_seconds"] <= 90 for r in stories)
    assert report.segments_written == MAX_SEGMENTS + 2


# ── Schema ─────────────────────────────────────────────────────────────────


def test_only_story_segments_carry_a_story(conn: Connection) -> None:
    episode = conn.execute(
        text("INSERT INTO episodes (episode_date, status) VALUES (:d, 'pending') RETURNING id"),
        {"d": DAY},
    ).scalar_one()

    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(
            text("""
                INSERT INTO segments (episode_id, kind, position, script_text)
                VALUES (:e, 'story', 0, 'no story')
            """),
            {"e": episode},
        )
    conn.execute(
        text("""
            INSERT INTO segments (episode_id, kind, position, script_text, est_seconds)
            VALUES (:e, 'open', 0, 'Good morning.', 2)
        """),
        {"e": episode},
    )


# ── Pure parts ─────────────────────────────────────────────────────────────


def reply(segs: list[dict[str, Any]], **document: Any) -> str:
    return json.dumps({"open": "Hi.", "segments": segs, "signoff": "Bye."} | document)


SENT = [11, 12, 13, 14, 15, 16]


def test_parse_reply_restores_running_order_and_drops_bad_segments() -> None:
    segs = [segment(i) for i in reversed(SENT)]
    segs += [
        segment(11),  # a second segment for one story
        segment(99),  # never sent
        segment(True),  # bool, not an id
        segment(12, est_seconds=60.0),
        segment(12, text="  "),
    ]

    draft, dropped = parse_reply(reply(segs), SENT)

    assert draft is not None
    assert [s.story_id for s in draft.segments] == SENT
    assert dropped == 5


@pytest.mark.parametrize(
    "document",
    [
        {"open": ""},
        {"signoff": None},
        {"segments": "everything"},
        {"segments": [segment(i) for i in SENT[:4]]},
    ],
)
def test_parse_reply_rejects_an_unusable_draft(document: dict[str, Any]) -> None:
    draft, _ = parse_reply(reply([segment(i) for i in SENT], **document), SENT)

    assert draft is None


def test_parse_reply_accepts_a_fenced_reply_and_the_range_edges() -> None:
    segs = [segment(i, est_seconds=MIN_SEGMENT_SECONDS) for i in SENT[:3]]
    segs += [segment(i, est_seconds=MAX_SEGMENT_SECONDS) for i in SENT[3:]]

    draft, dropped = parse_reply(f"```json\n{reply(segs)}\n```", SENT)

    assert draft is not None and dropped == 0


def test_window_is_the_day_before_and_the_day_itself() -> None:
    start, end = window(DAY)

    assert start == dt.datetime(2026, 11, 7, tzinfo=dt.UTC)
    assert end == dt.datetime(2026, 11, 9, tzinfo=dt.UTC)


# ── Command ────────────────────────────────────────────────────────────────


def test_the_command_refuses_to_guess_a_provider(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)

    assert main(["--date", "2026-11-08"]) == 2
    assert "LLM_PROVIDER is not set" in capsys.readouterr().err


def test_the_command_rejects_a_bad_date(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--date", "yesterday"])

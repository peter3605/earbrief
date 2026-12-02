"""Stage 5: selection, the structured script, validation with one retry, and the writes.

Every test binds :class:`FakeLLMClient`, which raises on a call it was not
scripted for. Replies are callables that read the story ids out of the prompt,
because those ids are created by the stage and cannot be known in advance.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from conftest import NewSource
from earbrief import opening
from earbrief.cluster import cluster
from earbrief.grounding import MIN_BUDGET_SECONDS, spoken_seconds
from earbrief.llm import Completion, FakeLLMClient, LLMRequest, OfflineLLMClient, TokenBudget
from earbrief.script import (
    FALLBACK_OPEN,
    MAX_BACKFILL_ROUNDS,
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
#: What the default 420 s budget selects at config/ranking.yaml's 65 s a story
#: and 20 s of open and signoff. Seven ran 112% of the budget on 2026-11-15.
STORIES_AT_420 = 6
#: A budget with room for MAX_SEGMENTS stories, for tests that need all seven.
SEVEN_SLOTS = dataclasses.replace(CONFIG, length_budget_s=500)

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
        topic: str = "general",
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
                VALUES (:raw_id, :title, :summary, ARRAY[:topic],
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
                "topic": topic,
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
    if story.get("cites_source"):
        body += f" It cites {story['cites_source']}."
    return segment(story["story_id"], text=full_length(body))


def good_open(payload: dict[str, Any]) -> str:
    """An open that meets the check: the date, every section, a handoff to the first."""
    sections = payload["sections"]
    return (
        f"Good morning. Here is the news for {payload['date_spoken']}, covering "
        f"{opening.join(sections)}. We begin in {sections[0]}."
    )


#: What :func:`good_open` says for DAY's stories, whose source has no topic (section "the news").
DAY_OPEN = "Good morning. Here is the news for Sunday, November 8, covering the news. "
DAY_OPEN += "We begin in the news."
#: Every stored open starts with this (EAR-62); the model's open and the template follow it.
SPOKEN = f"{opening.AI_DISCLOSURE} "
#: The template's text for DAY's stories.
DAY_TEMPLATE = FALLBACK_OPEN.format(
    date_spoken="Sunday, November 8", sections="the news", first="the news"
)


def answer(
    edit: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] = lambda s: s,
    **document: Any,
) -> Callable[[LLMRequest], str]:
    """A reply covering every story sent, passed through ``edit`` first."""

    def reply(request: LLMRequest) -> str:
        body = {
            "open": good_open(prompt_payload(request)),
            "segments": edit([grounded(s) for s in prompt_payload(request)["stories"]]),
            "signoff": "That is all for today.",
        }
        return json.dumps(body | document)

    return reply


def reframed(request: LLMRequest) -> str:
    """A reframing reply: the written segments as given, and an open naming every story sent."""
    payload = prompt_payload(request)
    assert "written" in payload, "expected a reframing call"
    return json.dumps(
        {
            "open": "Today: "
            + "; ".join(s["title"] for s in payload["stories"])
            + f". It is {payload['date_spoken']}, covering {opening.join(payload['sections'])}. "
            + f"We start in {payload['sections'][0]}.",
            "segments": [
                segment(
                    w["story_id"],
                    text=w["text"],
                    est_seconds=min(MAX_SEGMENT_SECONDS, spoken_seconds(w["text"])),
                )
                for w in payload["written"]
            ],
            "signoff": "That is all for today.",
        }
    )


async def run(
    conn: Connection,
    client: FakeLLMClient | OfflineLLMClient,
    *,
    date: dt.date = DAY,
    tokens: TokenBudget | None = None,
    report: ScriptReport | None = None,
    config: ScriptConfig = CONFIG,
    can_spend: Callable[[int], bool] | None = None,
) -> ScriptReport:
    cluster(conn, episode_date=date)
    return await script(
        conn,
        client,
        episode_date=date,
        config=config,
        budget=tokens or TokenBudget(limit=10_000_000),
        report=report,
        can_spend=can_spend,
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


async def test_takes_the_top_six_by_importance(conn: Connection, items: Items) -> None:
    low = items.many(3, importance=1)
    high = items.many(STORIES_AT_420, importance=4)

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
        "needs_attribution", "section",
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

    report = await run(conn, FakeLLMClient([answer(mangle), reframed]), config=SEVEN_SLOTS)

    assert len([r for r in segments(conn) if r["kind"] == "story"]) == 5
    assert report.dropped_segments == 2
    # No story left to backfill with, so only the reframing call follows.
    assert report.completions == 2
    assert report.backfill_calls == 0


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
    assert len(stories) == STORIES_AT_420
    assert rows[0]["kind"] == "open" and rows[-1]["kind"] == "signoff"
    assert "November 8" in rows[0]["script_text"]
    assert all(MIN_SEGMENT_SECONDS <= r["est_seconds"] <= 90 for r in stories)
    assert report.segments_written == STORIES_AT_420 + 2


async def test_a_longer_budget_fills_all_seven_slots(conn: Connection, items: Items) -> None:
    items.many(9)

    report = await run(conn, OfflineLLMClient(RESPONDERS), config=SEVEN_SLOTS)

    assert report.picked == MAX_SEGMENTS


# ── Backfill ───────────────────────────────────────────────────────────────


def spoil(*positions: int) -> Callable[[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Add an invented number, which grounding rejects, to the segments at ``positions``."""

    def edit(segs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for position in positions:
            segs[position]["text"] += " It cost 987654 dollars."
        return segs

    return edit


def story_titles(conn: Connection) -> dict[int, str]:
    rows = conn.execute(
        text("SELECT st.id, i.title FROM stories st JOIN items i ON i.id = st.canonical_item_id")
    )
    return {story_id: title for story_id, title in rows}


def aired_ids(conn: Connection) -> list[int]:
    return [r["story_id"] for r in segments(conn) if r["kind"] == "story"]


def payloads(client: FakeLLMClient) -> list[dict[str, Any]]:
    return [prompt_payload(r) for r in client.requests]


async def test_a_dropped_story_is_backfilled_and_the_open_names_only_aired_stories(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 2)
    # The first story fails grounding in the draft and its regeneration.
    client = FakeLLMClient([answer(spoil(0)), answer(spoil(0)), answer(), reframed])

    report = await run(conn, client)

    first, _, backfill, reframe = payloads(client)
    sent = [s["story_id"] for s in first["stories"]]
    dropped, replacement = sent[0], backfill["stories"][0]["story_id"]
    assert [s["story_id"] for s in backfill["stories"]] == [replacement]
    assert replacement not in sent
    # The slot is refilled: six stories air, the replacement last.
    assert aired_ids(conn) == [*sent[1:], replacement]
    assert [s["story_id"] for s in reframe["stories"]] == aired_ids(conn)
    assert [w["story_id"] for w in reframe["written"]] == aired_ids(conn)
    titles = story_titles(conn)
    open_text = segments(conn)[0]["script_text"]
    assert all(titles[i] in open_text for i in aired_ids(conn))
    assert titles[dropped] not in open_text
    assert report.grounding_dropped == 1
    assert (report.backfill_calls, report.backfilled, report.reframed) == (1, 1, True)
    assert report.completions == 4
    assert report.segments_written == STORIES_AT_420 + 2


async def test_a_replacement_that_fails_is_replaced_in_the_next_round(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 2)
    client = FakeLLMClient(
        [answer(spoil(0)), answer(spoil(0)), answer(spoil(0)), answer(), reframed]
    )

    report = await run(conn, client)

    _, _, round1, round2, _ = payloads(client)
    assert round1["stories"] != round2["stories"]
    assert aired_ids(conn)[-1] == round2["stories"][0]["story_id"]
    assert len(aired_ids(conn)) == STORIES_AT_420
    assert (report.backfill_calls, report.backfilled, report.grounding_dropped) == (2, 1, 2)


async def test_backfill_stops_after_its_rounds_and_airs_what_is_left(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 4)
    bad = answer(spoil(0))
    client = FakeLLMClient([bad, bad, *[bad] * MAX_BACKFILL_ROUNDS, reframed])

    report = await run(conn, client)

    assert len(aired_ids(conn)) == STORIES_AT_420 - 1
    assert report.backfill_calls == MAX_BACKFILL_ROUNDS
    assert report.backfilled == 0
    assert report.reframed


async def test_no_backfill_or_reframe_past_the_spend_cap(conn: Connection, items: Items) -> None:
    items.many(STORIES_AT_420 + 2)
    asked: list[int] = []

    def can_spend(tokens: int) -> bool:
        asked.append(tokens)
        return False

    def priced(request: LLMRequest) -> Completion:
        return Completion(answer(spoil(0))(request), input_tokens=900, output_tokens=100)

    report = await run(conn, FakeLLMClient([priced, priced]), can_spend=can_spend)

    # Asked once for the backfill and once for the reframe, each at what one
    # script call has cost so far.
    assert asked == [1000, 1000]
    assert report.completions == 2
    assert len(aired_ids(conn)) == STORIES_AT_420 - 1
    # The draft's open previewed the dropped story, so a fixed one airs instead.
    assert segments(conn)[0]["script_text"] == SPOKEN + DAY_TEMPLATE


async def test_the_token_cap_ends_backfill_without_failing_the_episode(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 2)

    def costly(request: LLMRequest) -> Completion:
        return Completion(answer(spoil(0))(request), input_tokens=1)

    # Room for the draft and its regeneration, and nothing after.
    report = await run(conn, FakeLLMClient([costly, costly]), tokens=TokenBudget(limit=2))

    assert report.completions == 2
    assert report.backfill_calls == 0
    assert len(aired_ids(conn)) == STORIES_AT_420 - 1
    assert segments(conn)[0]["script_text"] == SPOKEN + DAY_TEMPLATE
    assert episode_status(conn) == "scripted"


async def test_an_unusable_reframe_airs_the_fixed_open(conn: Connection, items: Items) -> None:
    items.many(STORIES_AT_420)

    await run(conn, FakeLLMClient([answer(spoil(0)), answer(spoil(0)), "not json"]))

    rows = segments(conn)
    assert rows[0]["script_text"] == SPOKEN + DAY_TEMPLATE
    assert len(aired_ids(conn)) == STORIES_AT_420 - 1


async def test_a_reframed_segment_that_fails_grounding_keeps_the_written_one(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420)

    def spoiling_reframe(request: LLMRequest) -> str:
        body = json.loads(reframed(request))
        body["segments"][0]["text"] += " It cost 987654 dollars."
        return json.dumps(body)

    await run(conn, FakeLLMClient([answer(spoil(0)), answer(spoil(0)), spoiling_reframe]))

    assert not any("987654" in r["script_text"] for r in segments(conn))
    assert segments(conn)[0]["script_text"].startswith(SPOKEN + "Today: ")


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


# ── Sections, the open check and the lead (EAR-43) ─────────────────────────

#: The source topics the labelled tests give the fixture's four outlets.
OUTLET_TOPICS = {
    "Guardian": "world news",
    "BBC": "tennis, golf, Formula 1",
    "NPR": "AI",
    "PBS": "science and health",
}
OUTLET_SECTIONS = {
    "Guardian": "world news",
    "BBC": "sports",
    "NPR": "tech",
    "PBS": "science and health",
}


def give_topics(conn: Connection) -> None:
    for name, topic in OUTLET_TOPICS.items():
        conn.execute(
            text("UPDATE sources SET topics = ARRAY[:t] WHERE name = :n"), {"t": topic, "n": name}
        )


def section_of_story(conn: Connection) -> dict[int, str]:
    rows = conn.execute(
        text("""
            SELECT st.id, src.name
            FROM stories st
            JOIN items i ON i.id = st.canonical_item_id
            JOIN raw_items r ON r.id = i.raw_item_id
            JOIN sources src ON src.id = r.source_id
        """)
    )
    return {story_id: OUTLET_SECTIONS[name] for story_id, name in rows}


async def test_every_story_segment_starts_with_its_sections_label_and_nothing_else_does(
    conn: Connection, items: Items
) -> None:
    from earbrief.local import LocalSegment

    give_topics(conn)
    items.many(STORIES_AT_420)
    cluster(conn, episode_date=DAY)

    await script(
        conn,
        FakeLLMClient([answer()]),
        episode_date=DAY,
        config=CONFIG,
        budget=TokenBudget(limit=10_000_000),
        local=LocalSegment("Traffic is light."),
    )

    sections = section_of_story(conn)
    rows = segments(conn)
    stories = [r for r in rows if r["kind"] == "story"]
    assert len(stories) == STORIES_AT_420
    for row in stories:
        assert row["script_text"].startswith(f"In {sections[row['story_id']]}: ")
    assert {r["script_text"].split(":")[0] for r in stories} <= {
        f"In {s}" for s in OUTLET_SECTIONS.values()
    }
    others = [r for r in rows if r["kind"] != "story"]
    assert {r["kind"] for r in others} == {"open", "local", "signoff"}
    assert not any(r["script_text"].startswith("In ") for r in others)
    assert next(r for r in rows if r["kind"] == "local")["script_text"] == "Traffic is light."


async def test_a_source_without_a_topic_is_labelled_the_news(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420)

    await run(conn, FakeLLMClient([answer()]))

    stories = [r for r in segments(conn) if r["kind"] == "story"]
    assert all(r["script_text"].startswith("In the news: ") for r in stories)


async def test_grounding_never_sees_the_label(
    conn: Connection, items: Items, monkeypatch: pytest.MonkeyPatch
) -> None:
    import earbrief.script as script_module

    give_topics(conn)
    items.many(STORIES_AT_420)
    seen: list[str] = []
    real = script_module.violations

    def spy(text: str, *args: Any, **kwargs: Any) -> Any:
        seen.append(text)
        return real(text, *args, **kwargs)

    monkeypatch.setattr(script_module, "violations", spy)
    client = FakeLLMClient([answer()])

    report = await run(conn, client)

    assert seen and not any(t.startswith("In ") for t in seen)
    assert report.grounding_rejected == 0
    stored = {r["story_id"]: r["script_text"] for r in segments(conn) if r["kind"] == "story"}
    for story in prompt_payload(client.requests[0])["stories"]:
        written = grounded(story)["text"]
        assert stored[story["story_id"]] == f"In {story['section']}: {written}"


async def test_the_label_counts_toward_no_length(conn: Connection, items: Items) -> None:
    items.many(STORIES_AT_420)
    client = FakeLLMClient([answer()])

    await run(conn, client)

    written = {s["story_id"]: grounded(s) for s in prompt_payload(client.requests[0])["stories"]}
    for row in segments(conn):
        if row["kind"] == "story":
            assert row["est_seconds"] == written[row["story_id"]]["est_seconds"]


async def test_the_fallback_is_logged_with_the_date_and_reason_only(
    conn: Connection, items: Items, caplog: pytest.LogCaptureFixture
) -> None:
    items.many(STORIES_AT_420)
    bad_open = "Good morning. Here is the news. We start in the news."

    with caplog.at_level("INFO", logger="earbrief.script"):
        report = await run(conn, FakeLLMClient([answer(open=bad_open)]))

    assert segments(conn)[0]["script_text"] == SPOKEN + DAY_TEMPLATE and report.open_template
    assert "2026-11-08" in caplog.text and "(no date)" in caplog.text
    assert bad_open not in caplog.text


async def test_each_failing_open_is_replaced_by_the_template_and_never_retried(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420)
    give_topics(conn)
    cluster(conn, episode_date=DAY)

    def sections_of(request: LLMRequest) -> list[str]:
        return prompt_payload(request)["sections"]

    cases = {
        "no date": lambda p: (
            f"Good morning. {opening.join(p['sections'])}. We start in {p['sections'][0]}."
        ),
        "missing section": lambda p: (
            f"Good morning, it's {p['date_spoken']}. Today: {p['sections'][0]}. "
            f"We start in {p['sections'][0]}."
        ),
        "no handoff": lambda p: (
            f"Good morning, it's {p['date_spoken']}. {opening.join(p['sections'])}. Here we go."
        ),
    }
    for reason, make in cases.items():
        conn.execute(text("DELETE FROM episodes"))

        def reply(request: LLMRequest, make=make) -> str:  # type: ignore[no-untyped-def]
            return answer(open=make(prompt_payload(request)))(request)

        client = FakeLLMClient([reply])
        report = await run(conn, client)

        payload = prompt_payload(client.requests[0])
        expected = opening.template(DAY, payload["sections"])
        assert segments_by_kind(conn, "open") == [SPOKEN + expected], reason
        assert opening.check(expected, DAY, payload["sections"]) is None
        assert report.open_template and len(client.requests) == 1, reason
        assert sections_of(client.requests[0]) == payload["sections"]


def segments_by_kind(conn: Connection, kind: str) -> list[str]:
    return [r["script_text"] for r in segments(conn) if r["kind"] == kind]


async def test_a_compliant_open_airs_as_written_without_the_template(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420)

    report = await run(conn, FakeLLMClient([answer()]))

    assert segments(conn)[0]["script_text"] == SPOKEN + DAY_OPEN
    assert not report.open_template


async def test_a_reframed_open_is_checked_against_the_stories_that_air(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 2)

    def bad_reframe(request: LLMRequest) -> str:
        body = json.loads(reframed(request))
        body["open"] = "Good morning. Six stories follow."
        return json.dumps(body)

    client = FakeLLMClient([answer(spoil(0)), answer(spoil(0)), answer(), bad_reframe])

    report = await run(conn, client)

    assert segments(conn)[0]["script_text"] == SPOKEN + DAY_TEMPLATE
    assert report.open_template and report.reframed


async def test_a_good_reframed_open_airs(conn: Connection, items: Items) -> None:
    items.many(STORIES_AT_420 + 2)

    report = await run(
        conn, FakeLLMClient([answer(spoil(0)), answer(spoil(0)), answer(), reframed])
    )

    assert segments(conn)[0]["script_text"].startswith(SPOKEN + "Today: ")
    assert report.reframed and not report.open_template


async def test_the_template_stored_on_failure_names_the_sections_of_what_airs(
    conn: Connection, items: Items
) -> None:
    give_topics(conn)
    items.many(STORIES_AT_420)
    client = FakeLLMClient([answer(open="Hello.")])

    await run(conn, client)

    sections = prompt_payload(client.requests[0])["sections"]
    stored = segments(conn)[0]["script_text"]
    assert stored == SPOKEN + opening.template(DAY, sections)
    assert all(section in stored for section in sections)
    assert stored.endswith(f"We start in {sections[0]}.")


async def test_the_offline_provider_open_passes_the_check(conn: Connection, items: Items) -> None:
    give_topics(conn)
    items.many(STORIES_AT_420)

    report = await run(conn, OfflineLLMClient(RESPONDERS))

    sections = opening.distinct(
        r["script_text"].split(": ")[0].removeprefix("In ")
        for r in segments(conn)
        if r["kind"] == "story"
    )
    assert not report.open_template
    assert opening.check(segments(conn)[0]["script_text"], DAY, sections) is None


async def test_the_prompt_carries_the_date_the_sections_and_each_stories_section(
    conn: Connection, items: Items
) -> None:
    give_topics(conn)
    items.many(STORIES_AT_420)
    client = FakeLLMClient([answer()])

    await run(conn, client)

    payload = prompt_payload(client.requests[0])
    assert payload["date_spoken"] == "Sunday, November 8"
    stories = payload["stories"]
    assert payload["sections"] == opening.distinct(s["section"] for s in stories)
    assert set(payload["sections"]) <= set(OUTLET_SECTIONS.values())
    sections = section_of_story(conn)
    assert all(s["section"] == sections[s["story_id"]] for s in stories)


def test_the_rules_and_the_voice_guide_state_the_three_requirements() -> None:
    from earbrief.script import RULES

    rules = RULES.lower()
    voice = VOICE.read_text().lower()
    for text_ in (rules, voice):
        assert "date" in text_ and "section" in text_ and "why it matters" in text_
        assert "lead" in text_
    assert "date_spoken" in rules and "sections" in rules
    assert "label" in rules and "never" in rules
    # The guide must not tell the model to speak a label or a transition of its own.
    assert "no label of your own" in voice


async def test_the_lead_airs_first_and_the_candidate_log_matches_the_segments(
    conn: Connection, items: Items, new_source: NewSource
) -> None:
    from earbrief import candidates as candidate_log
    from earbrief.listeners import PRIMARY

    items.many(STORIES_AT_420 + 1)
    # The second outlet's story is the only corroborated one, and the most important.
    corroborated = items.add("Corroborated news", importance=5, axis=900)
    items.add("Same story elsewhere", importance=5, axis=900)
    client = FakeLLMClient([answer()])

    await run(conn, client)

    story_order = [s["story_id"] for s in prompt_payload(client.requests[0])["stories"]]
    assert aired_ids(conn) == story_order
    logged = {
        e.story_id: e.position for e in candidate_log.for_day(conn, PRIMARY, DAY) if e.position
    }
    positions = {r["story_id"]: r["position"] for r in segments(conn) if r["kind"] == "story"}
    assert logged == positions
    lead = conn.execute(
        text("SELECT id FROM stories WHERE canonical_item_id = :i"), {"i": corroborated}
    ).scalar_one()
    assert story_order[0] == lead


async def test_a_second_listeners_labels_and_lead_come_from_their_own_picks(
    conn: Connection, items: Items
) -> None:
    from earbrief import preferences
    from earbrief.listeners import PRIMARY, create
    from earbrief.preferences import Rule

    give_topics(conn)
    ids = items.many(STORIES_AT_420 + 1)
    cluster(conn, episode_date=DAY)
    guest = create(conn, "guest").id
    skipped = conn.execute(
        text("SELECT topics[1] FROM items WHERE id = :id"), {"id": ids[0]}
    ).scalar_one()
    conn.execute(text("UPDATE items SET topics = ARRAY['topic_' || id]"))
    skipped = f"topic_{ids[0]}"
    preferences.store(
        conn, "none of that", [Rule(scope=("topic", skipped), action="exclude")],
        episode_id=None, listener_id=guest,
    )  # fmt: skip
    clients = {PRIMARY: FakeLLMClient([answer()]), guest: FakeLLMClient([answer()])}

    for listener, client in clients.items():
        await script(
            conn, client, episode_date=DAY, config=CONFIG,
            budget=TokenBudget(limit=10_000_000), listener_id=listener,
        )  # fmt: skip

    def stored(listener: int) -> list[str]:
        return [
            r[0]
            for r in conn.execute(
                text("""
                    SELECT g.script_text FROM segments g JOIN episodes e ON e.id = g.episode_id
                    WHERE e.listener_id = :l AND g.kind = 'story' ORDER BY g.position
                """),
                {"l": listener},
            )
        ]

    for listener, client in clients.items():
        payload = prompt_payload(client.requests[0])
        texts = stored(listener)
        assert [t.split(": ")[0] for t in texts] == [
            f"In {s['section']}" for s in payload["stories"]
        ]
    primary_ids = [s["story_id"] for s in prompt_payload(clients[PRIMARY].requests[0])["stories"]]
    guest_ids = [s["story_id"] for s in prompt_payload(clients[guest].requests[0])["stories"]]
    skipped_story = conn.execute(
        text("SELECT id FROM stories WHERE canonical_item_id = :i"), {"i": ids[0]}
    ).scalar_one()
    assert skipped_story not in guest_ids
    assert len(guest_ids) == len(primary_ids)


async def test_rescripting_the_same_date_gives_the_same_labels_open_and_order(
    conn: Connection, items: Items
) -> None:
    give_topics(conn)
    items.many(STORIES_AT_420 + 1)

    first_report = await run(conn, FakeLLMClient([answer()]))
    first = [(r["position"], r["kind"], r["story_id"], r["script_text"]) for r in segments(conn)]
    second_report = await run(conn, FakeLLMClient([answer()]))
    second = [(r["position"], r["kind"], r["story_id"], r["script_text"]) for r in segments(conn)]

    assert second == first
    assert first_report.open_template == second_report.open_template

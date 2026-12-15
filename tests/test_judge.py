"""The automated judge, and how the script stage spends its one regeneration on it.

Like tests/test_script.py, every test binds :class:`FakeLLMClient`, which
raises on a call it was not scripted for. So a test that scripts three replies
also proves there was no fourth call: that is how "no third script call" is
checked. Replies alternate by task: script, judge, and (on a low score) script
and judge again.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import types
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from earbrief.cluster import cluster
from earbrief.judge import (
    CRITERIA,
    SYSTEM,
    JudgeConfig,
    Verdict,
    build_prompt,
    parse_verdict,
    prompt_payload,
)
from earbrief.llm import Completion, FakeLLMClient, LLMRequest, OfflineLLMClient, TokenBudget
from earbrief.opening import AI_DISCLOSURE
from earbrief.script import RESPONDERS, ScriptReport, script
from test_script import (
    CONFIG,
    DAY,
    DAY_OPEN,
    NOON,
    VOICE,
    Items,
    answer,
    episode_status,
    items,
    segments,
)

__all__ = ["items"]  # the fixture, re-exported for these tests

pytestmark = pytest.mark.anyio

# Opens that meet the open check for DAY's stories (the date, the section, a handoff).
SIX_STORIES = (
    "Good morning. It is Sunday, November 8: six stories today, all in the news. "
    "We start in the news."
)
REWRITTEN_OPEN = "A rewritten open for Sunday, November 8, all in the news. We start in the news."

JUDGED = dataclasses.replace(CONFIG, judge=JudgeConfig(model="small"))


def verdict(*scores: int, notes: str = "Fine.") -> str:
    return json.dumps(dict(zip(CRITERIA, scores, strict=True)) | {"notes": notes})


async def run(
    conn: Connection,
    client: FakeLLMClient | OfflineLLMClient,
    *,
    date: dt.date = DAY,
    tokens: TokenBudget | None = None,
    config: Any = JUDGED,
) -> ScriptReport:
    cluster(conn, episode_date=date)
    return await script(
        conn,
        client,
        episode_date=date,
        config=config,
        budget=tokens or TokenBudget(limit=10_000_000),
    )


def judged(conn: Connection, date: dt.date = DAY) -> tuple[Decimal | None, dict | None]:
    row = conn.execute(
        text("SELECT judge_score, judge_detail FROM episodes WHERE episode_date = :d"), {"d": date}
    ).one()
    return row.judge_score, row.judge_detail


def opening(conn: Connection) -> str:
    """The stored open without the AI disclosure code adds after the judge (EAR-62)."""
    stored = next(s["script_text"] for s in segments(conn) if s["kind"] == "open")
    assert stored.startswith(f"{AI_DISCLOSURE} ")
    return stored.removeprefix(f"{AI_DISCLOSURE} ")


def story_texts(conn: Connection) -> list[str]:
    """Each story segment as the model wrote it, without the label code adds."""
    return [
        s["script_text"].removeprefix("In the news: ")
        for s in segments(conn)
        if s["kind"] == "story"
    ]


def invent_a_number(segs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The first segment claims a number its story does not have."""
    return [segs[0] | {"text": segs[0]["text"] + " About 4,000 people were there."}, *segs[1:]]


# ── The score ──────────────────────────────────────────────────────────────


async def test_each_episode_stores_its_score_and_what_it_was_made_of(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    client = FakeLLMClient([answer(), verdict(4, 4, 5, 5, notes="Transitions are thin.")])

    report = await run(conn, client)

    assert judged(conn) == (
        Decimal("4.5"),
        {"voice": 4, "transitions": 4, "repetition": 5, "grounding": 5,
         "notes": "Transitions are thin."},
    )  # fmt: skip
    assert report.judge_score == 4.5
    assert report.judge_calls == 1
    assert not report.judge_regenerated
    assert episode_status(conn) == "scripted"


async def test_the_judge_is_one_small_model_call_on_the_draft_that_would_air(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    client = FakeLLMClient([answer(), verdict(5, 5, 5, 5)])

    await run(conn, client)

    _, request = client.requests
    assert request.task == "judge"
    assert request.model == "small"
    assert request.system.startswith(SYSTEM)
    assert VOICE.read_text().strip() in request.system  # voice is scored against the guide
    payload = prompt_payload(request)
    assert [s["text"] for s in payload["draft"]["segments"]] == story_texts(conn)
    assert payload["draft"]["open"] == opening(conn)
    assert [s["story_id"] for s in payload["stories"]] == [
        s["story_id"] for s in payload["draft"]["segments"]
    ]
    assert payload["yesterday"] == []


async def test_yesterdays_segments_reach_the_judge(conn: Connection, items: Items) -> None:
    items.many(5, published_at=NOON - dt.timedelta(days=1))
    await run(conn, FakeLLMClient([answer()]), date=DAY - dt.timedelta(days=1), config=CONFIG)
    # Yesterday's segments reach the judge as stored, with the label code added.
    aired = [s["script_text"] for s in segments(conn) if s["kind"] == "story"]
    items.many(5)
    client = FakeLLMClient([answer(), verdict(5, 5, 5, 5)])

    await run(conn, client)

    assert prompt_payload(client.requests[1])["yesterday"] == aired


def test_the_score_is_the_mean_of_the_four_to_one_decimal() -> None:
    assert Verdict(dict(zip(CRITERIA, (4, 3, 3, 3), strict=True)), "").score == 3.2
    assert Verdict(dict(zip(CRITERIA, (5, 4, 4, 4), strict=True)), "").score == 4.2


# ── A low score spends the regeneration ────────────────────────────────────


async def test_a_low_score_regenerates_once_and_a_better_rewrite_airs(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    client = FakeLLMClient(
        [
            answer(),
            verdict(3, 2, 4, 4, notes="It reads like a list."),
            answer(open=SIX_STORIES),
            verdict(4, 4, 4, 5),
        ]
    )

    report = await run(conn, client)

    rewrite_request = client.requests[2]
    assert rewrite_request.task == "script"
    assert prompt_payload(rewrite_request)["critique"] == "It reads like a list."
    assert "rejected" not in prompt_payload(rewrite_request)
    assert opening(conn) == SIX_STORIES
    assert judged(conn)[0] == Decimal("4.2")
    assert (report.judge_calls, report.judge_regenerated, report.judge_rewrite_kept) == (
        2,
        True,
        True,
    )


async def test_a_rewrite_that_scores_no_higher_keeps_the_first_draft_and_its_score(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    client = FakeLLMClient(
        [answer(), verdict(3, 3, 3, 3), answer(open=REWRITTEN_OPEN), verdict(3, 3, 3, 3)]
    )

    report = await run(conn, client)

    assert opening(conn) == DAY_OPEN
    assert judged(conn)[0] == Decimal("3.0")
    assert report.judge_regenerated and not report.judge_rewrite_kept


async def test_the_rewrite_goes_back_through_grounding(conn: Connection, items: Items) -> None:
    items.many(6)
    client = FakeLLMClient(
        [
            answer(),
            verdict(2, 2, 3, 4),
            answer(invent_a_number, open=REWRITTEN_OPEN),
            verdict(4, 4, 4, 4),
        ]
    )

    report = await run(conn, client)

    first_draft = [s["text"] for s in prompt_payload(client.requests[1])["draft"]["segments"]]
    # The rewritten first segment failed grounding, so the first draft's version airs.
    assert story_texts(conn) == first_draft
    assert "4,000" not in " ".join(story_texts(conn))
    assert report.grounding_rejected == 1
    assert opening(conn) == REWRITTEN_OPEN
    # And the judge scored what airs, with the grounded segment back in place.
    assert [s["text"] for s in prompt_payload(client.requests[3])["draft"]["segments"]] == (
        first_draft
    )


async def test_a_rewrite_that_is_unusable_keeps_the_first_draft(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    client = FakeLLMClient([answer(), verdict(2, 2, 2, 2), "not a script"])

    report = await run(conn, client)

    assert opening(conn) == DAY_OPEN
    assert judged(conn)[0] == Decimal("2.0")
    assert report.judge_calls == 1


# ── One regeneration per episode, shared ───────────────────────────────────


async def test_no_third_script_call_once_grounding_has_used_the_regeneration(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    # Three replies: a fourth call would make FakeLLMClient raise.
    client = FakeLLMClient([answer(invent_a_number), answer(), verdict(2, 2, 2, 2)])

    report = await run(conn, client)

    assert [r.task for r in client.requests] == ["script", "script", "judge"]
    assert judged(conn)[0] == Decimal("2.0")  # stored, though it aired anyway
    assert not report.judge_regenerated
    assert episode_status(conn) == "scripted"


async def test_no_third_script_call_after_an_unusable_first_draft(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    client = FakeLLMClient(["not a script", answer(), verdict(1, 1, 1, 1)])

    await run(conn, client)

    assert [r.task for r in client.requests] == ["script", "script", "judge"]
    assert judged(conn)[0] == Decimal("1.0")


async def test_a_score_at_the_threshold_is_not_regenerated(conn: Connection, items: Items) -> None:
    items.many(6)
    client = FakeLLMClient([answer(), verdict(4, 3, 4, 3)])  # 3.5

    report = await run(conn, client)

    assert report.judge_score == 3.5
    assert not report.judge_regenerated


# ── The judge never fails an episode ───────────────────────────────────────


@pytest.mark.parametrize(
    "reply",
    [
        "I liked it.",
        json.dumps({"voice": 4, "transitions": 4, "repetition": 4}),
        json.dumps({"voice": 6, "transitions": 4, "repetition": 4, "grounding": 4}),
        json.dumps({"voice": "4", "transitions": 4, "repetition": 4, "grounding": 4}),
        json.dumps({"voice": True, "transitions": 4, "repetition": 4, "grounding": 4}),
        json.dumps([4, 4, 4, 4]),
    ],
)
async def test_a_malformed_verdict_leaves_the_episode_scripted_and_unscored(
    conn: Connection, items: Items, reply: str
) -> None:
    items.many(6)

    report = await run(conn, FakeLLMClient([answer(), reply]))

    assert episode_status(conn) == "scripted"
    assert judged(conn) == (None, None)
    assert report.judge_score is None
    assert len(story_texts(conn)) == 6


async def test_a_spent_budget_skips_the_judge_but_not_the_episode(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    expensive = answer()

    def costly(request: LLMRequest) -> Completion:
        return Completion(expensive(request), input_tokens=5_000)

    client = FakeLLMClient([costly])  # no judge reply: a judge call would raise

    report = await run(conn, client, tokens=TokenBudget(limit=1_000))

    assert episode_status(conn) == "scripted"
    assert judged(conn) == (None, None)
    assert report.judge_calls == 1  # attempted, and refused before calling


async def test_without_a_judge_configured_no_judge_call_is_made(
    conn: Connection, items: Items
) -> None:
    items.many(6)

    report = await run(conn, FakeLLMClient([answer()]), config=CONFIG)

    assert report.judge_calls == 0
    assert judged(conn) == (None, None)


async def test_the_offline_client_scores_end_to_end(conn: Connection, items: Items) -> None:
    items.many(6)

    report = await run(conn, OfflineLLMClient(RESPONDERS))

    assert report.judge_score == 4.5
    assert judged(conn)[0] == Decimal("4.5")


# ── Parsing and the schema ─────────────────────────────────────────────────


def test_parse_verdict_accepts_a_fenced_reply_and_clips_long_notes() -> None:
    reply = "```json\n" + verdict(5, 4, 3, 2, notes="x" * 5000) + "\n```"

    parsed = parse_verdict(reply)

    assert parsed is not None
    assert parsed.scores == {"voice": 5, "transitions": 4, "repetition": 3, "grounding": 2}
    assert len(parsed.notes) == 1000


def test_parse_verdict_without_notes_still_scores() -> None:
    parsed = parse_verdict(json.dumps(dict.fromkeys(CRITERIA, 4)))

    assert parsed is not None
    assert parsed.notes == ""


@pytest.mark.parametrize(
    ("score", "detail"),
    [(5.5, {"voice": 5}), (0.5, {"voice": 1}), (4.0, None), (None, {"voice": 4})],
)
def test_the_schema_holds_the_score_to_its_range_and_its_detail(
    conn: Connection, score: float | None, detail: dict | None
) -> None:
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(
            text("""
                INSERT INTO episodes (episode_date, status, judge_score, judge_detail)
                VALUES (:d, 'scripted', :s, CAST(:j AS jsonb))
            """),
            {"d": DAY, "s": score, "j": json.dumps(detail) if detail else None},
        )


async def test_the_judge_is_sent_each_segments_spoken_section_label(
    conn: Connection, items: Items
) -> None:
    items.many(6)
    client = FakeLLMClient([answer(), verdict(5, 5, 5, 5)])

    await run(conn, client)

    assert "do not mark a draft down for missing bridges" in client.requests[1].system
    payload = prompt_payload(client.requests[1])
    stored = [s["script_text"] for s in segments(conn) if s["kind"] == "story"]
    sent = payload["draft"]["segments"]
    assert len(sent) == len(stored) > 0
    # What the judge is told is what voicing speaks: the stored text is label + text.
    for segment, spoken in zip(sent, stored, strict=True):
        assert spoken == f"{segment['section']}: {segment['text']}"
        assert segment["section"].startswith("In ")


def test_a_segment_with_no_pick_gets_the_fallback_label_the_voicing_path_uses() -> None:
    draft = types.SimpleNamespace(
        open="Hi.",
        signoff="Bye.",
        segments=[
            types.SimpleNamespace(story_id=1, text="a"),
            types.SimpleNamespace(story_id=2, text="b"),
        ],
    )
    pick = types.SimpleNamespace(
        story_id=1, title="t", summary="s", entities=[], claim_type="report",
        source="x", cites_source=None, needs_attribution=False, section="sports",
    )  # fmt: skip

    prompt = build_prompt(DAY, draft, [pick], [])  # type: ignore[arg-type]

    assert [(s["story_id"], s["section"]) for s in json.loads(prompt)["draft"]["segments"]] == [
        (1, "In sports"),
        (2, "In the news"),
    ]


def test_the_rubric_says_code_speaks_the_labels_and_they_are_the_transitions() -> None:
    assert 'code speaks each segment\'s "section" label before it' in SYSTEM
    assert "do not mark a draft down for missing bridges between stories" in SYSTEM

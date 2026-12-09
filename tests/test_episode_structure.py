"""EAR-43, from the tester: the open check on reframe and judge paths, and the lead per listener.

These add to tests/test_script.py's EAR-43 block. The compose tests need no database:
they build picks with sections and script replies by hand, so the first section can
change under a reframe, which the database tests (one section per run) cannot show.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, text

from earbrief import opening
from earbrief.cluster import cluster
from earbrief.grounding import spoken_seconds
from earbrief.judge import CRITERIA, JudgeConfig
from earbrief.llm import FakeLLMClient, LLMRequest, TokenBudget
from earbrief.script import (
    MAX_SEGMENT_SECONDS,
    Pick,
    ScriptReport,
    compose,
    prompt_payload,
    script,
)
from test_script import (
    CONFIG,
    DAY,
    OUTLET_SECTIONS,
    STORIES_AT_420,
    Items,
    answer,
    give_topics,
    grounded,
    items,
)

__all__ = ["items"]

pytestmark = pytest.mark.anyio

EPISODE = dt.date(2026, 12, 1)  # a Tuesday
SEEN = dt.datetime(2026, 12, 1, 6, tzinfo=dt.UTC)
# Running order: the business lead, then tech, sports, tech.
SECTIONS = {1: "business", 2: "tech", 3: "sports", 4: "tech"}


def pick(story_id: int, section: str) -> Pick:
    return Pick(
        story_id=story_id,
        claim_type="reported_fact",
        independent_source_count=2 if story_id == 1 else 1,
        max_trust=Decimal("0.8"),
        parent_story_id=None,
        last_seen_at=SEEN,
        last_aired_on=None,
        importance=3,
        embedding=[],
        topics=[],
        entities=[{"name": "Somewhere", "type": "place"}],
        title=f"Story {story_id} title",
        summary=f"Summary {story_id}. It was reported.",
        cites_source=None,
        source=f"Outlet {story_id}",
        section=section,
    )


PICKS = [pick(i, s) for i, s in SECTIONS.items()]


def open_for(payload: dict[str, Any], handoff: str | None = None) -> str:
    sections = payload["sections"]
    return (
        f"Good morning, it's {payload['date_spoken']}. Today: {opening.join(sections)}. "
        f"We start in {handoff or sections[0]}."
    )


def draft(spoil_first: bool = False, open_text: str | None = None) -> Any:
    def reply(request: LLMRequest) -> str:
        payload = prompt_payload(request)
        segs = [grounded(s) for s in payload["stories"]]
        if spoil_first:
            segs[0]["text"] += " It cost 987654 dollars."
        return json.dumps(
            {"open": open_text or open_for(payload), "segments": segs, "signoff": "Until tomorrow."}
        )

    return reply


def reframe_reply(handoff: str | None) -> Any:
    def reply(request: LLMRequest) -> str:
        payload = prompt_payload(request)
        assert "written" in payload, "expected a reframing call"
        return json.dumps(
            {
                "open": open_for(payload, handoff),
                "segments": [
                    {
                        "story_id": w["story_id"],
                        "text": w["text"],
                        "est_seconds": min(MAX_SEGMENT_SECONDS, spoken_seconds(w["text"])),
                    }
                    for w in payload["written"]
                ],
                "signoff": "Until tomorrow.",
            }
        )

    return reply


async def compose_with(client: FakeLLMClient, config: Any = CONFIG) -> tuple[Any, ScriptReport]:
    report = ScriptReport()
    result, _ = await compose(
        client,
        config,
        TokenBudget(limit=10_000_000),
        episode_date=EPISODE,
        picks=PICKS,
        report=report,
    )
    return result, report


async def test_a_reframe_handing_off_to_the_dropped_leads_section_gets_the_template() -> None:
    # The business lead fails grounding twice, so tech now airs first. The reframe still
    # names every airing section but hands off to business, which no longer airs first.
    client = FakeLLMClient([draft(True), draft(True), reframe_reply("business")])

    result, report = await compose_with(client)

    assert [s.story_id for s in result.segments] == [2, 3, 4]
    assert report.reframed and report.open_template
    assert result.open == opening.template(EPISODE, ["tech", "sports"])
    assert result.open.endswith("We start in tech.")
    assert "business" not in result.open


async def test_a_reframe_handing_off_to_the_new_first_section_airs() -> None:
    client = FakeLLMClient([draft(True), draft(True), reframe_reply(None)])

    result, report = await compose_with(client)

    assert report.reframed and not report.open_template
    assert result.open == open_for({"date_spoken": "Tuesday, December 1",
                                    "sections": ["tech", "sports"]})  # fmt: skip


async def test_an_open_with_every_section_but_the_wrong_handoff_gets_the_template() -> None:
    bad = "Good morning, it's Tuesday, December 1. Business, tech and sports. We start in tech."
    client = FakeLLMClient([draft(open_text=bad)])

    result, report = await compose_with(client)

    assert report.open_template and not report.reframed
    assert result.open == opening.template(EPISODE, ["business", "tech", "sports"])
    assert len(client.requests) == 1


async def test_the_judges_rewrite_with_a_failing_open_airs_with_the_template() -> None:
    judged = dataclasses.replace(CONFIG, judge=JudgeConfig(model="small"))
    low = json.dumps(dict.fromkeys(CRITERIA, 1) | {"notes": "Flat."})
    high = json.dumps(dict.fromkeys(CRITERIA, 5) | {"notes": "Good."})
    client = FakeLLMClient([draft(), low, draft(open_text="Hello again."), high])

    result, report = await compose_with(client, judged)

    assert report.judge_regenerated and report.judge_rewrite_kept
    assert report.open_template
    assert result.open == opening.template(EPISODE, ["business", "tech", "sports"])


async def test_a_rejected_rewrite_with_a_failing_open_leaves_the_first_drafts_open() -> None:
    judged = dataclasses.replace(CONFIG, judge=JudgeConfig(model="small"))
    low = json.dumps(dict.fromkeys(CRITERIA, 1) | {"notes": "Flat."})
    same = json.dumps(dict.fromkeys(CRITERIA, 1) | {"notes": "Still flat."})
    client = FakeLLMClient([draft(), low, draft(open_text="Hello again."), same])

    result, report = await compose_with(client, judged)

    assert report.judge_regenerated and not report.judge_rewrite_kept
    assert not report.open_template
    assert result.open.startswith("Good morning, it's ")
    assert "Hello again" not in result.open


async def test_a_kept_rewrite_with_a_failing_open_logs_the_date_and_reason_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Spec, "The open": the fallback is logged in one line naming the date and the reason.
    judged = dataclasses.replace(CONFIG, judge=JudgeConfig(model="small"))
    low = json.dumps(dict.fromkeys(CRITERIA, 1) | {"notes": "Flat."})
    high = json.dumps(dict.fromkeys(CRITERIA, 5) | {"notes": "Good."})
    bad = "Hello again, listeners."
    client = FakeLLMClient([draft(), low, draft(open_text=bad), high])

    with caplog.at_level("INFO", logger="earbrief.script"):
        _, report = await compose_with(client, judged)

    assert report.judge_rewrite_kept and report.open_template
    fallback = [r.getMessage() for r in caplog.records if "failed its check" in r.getMessage()]
    assert len(fallback) == 1
    assert "2026-12-01" in fallback[0] and "no date" in fallback[0]
    assert bad not in caplog.text


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        ("Good morning, it's Tuesday, December 1. Business and tech today. First, business.",
         "missing section"),
        ("Good morning, it's Tuesday, December 1. Business, tech and sports today. Let's begin.",
         "no handoff"),
    ],
)  # fmt: skip
async def test_a_kept_rewrites_fallback_line_names_the_checks_own_reason(
    caplog: pytest.LogCaptureFixture, bad: str, reason: str
) -> None:
    # The kept-path line carries the reason opening.check gives, not a fixed one.
    assert opening.check(bad, EPISODE, ["business", "tech", "sports"]) == reason
    judged = dataclasses.replace(CONFIG, judge=JudgeConfig(model="small"))
    low = json.dumps(dict.fromkeys(CRITERIA, 1) | {"notes": "Flat."})
    high = json.dumps(dict.fromkeys(CRITERIA, 5) | {"notes": "Good."})
    client = FakeLLMClient([draft(), low, draft(open_text=bad), high])

    with caplog.at_level("INFO", logger="earbrief.script"):
        result, report = await compose_with(client, judged)

    assert report.judge_rewrite_kept and report.open_template
    assert result.open == opening.template(EPISODE, ["business", "tech", "sports"])
    fallback = [r.getMessage() for r in caplog.records if "failed its check" in r.getMessage()]
    assert len(fallback) == 1
    assert "2026-12-01" in fallback[0] and f"({reason})" in fallback[0]
    assert bad not in caplog.text


async def test_a_rejected_rewrite_with_a_failing_open_logs_no_fallback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    judged = dataclasses.replace(CONFIG, judge=JudgeConfig(model="small"))
    low = json.dumps(dict.fromkeys(CRITERIA, 1) | {"notes": "Flat."})
    same = json.dumps(dict.fromkeys(CRITERIA, 1) | {"notes": "Still flat."})
    client = FakeLLMClient([draft(), low, draft(open_text="Hello again."), same])

    with caplog.at_level("INFO", logger="earbrief.script"):
        result, report = await compose_with(client, judged)

    assert not report.open_template
    assert "failed its check" not in caplog.text
    assert "template" not in caplog.text
    assert result.open == open_for({"date_spoken": "Tuesday, December 1",
                                    "sections": ["business", "tech", "sports"]})  # fmt: skip


# ── The lead per listener (EI-4) ───────────────────────────────────────────


def story_of(conn: Connection, item_id: int) -> int:
    return conn.execute(
        text("SELECT id FROM stories WHERE canonical_item_id = :i OR id IN "
             "(SELECT story_id FROM story_items WHERE item_id = :i) LIMIT 1"),
        {"i": item_id},
    ).scalar_one()  # fmt: skip


async def test_a_listener_who_excludes_the_primary_lead_gets_their_own_lead(
    conn: Connection, items: Items
) -> None:
    from earbrief import preferences
    from earbrief.listeners import PRIMARY, create
    from earbrief.preferences import Rule

    give_topics(conn)
    items.many(STORIES_AT_420, importance=2)
    # Two corroborated stories, each carried by two outlets: A is the more important.
    a = items.add("Corroborated A", importance=5, axis=900, topic="topic_a")
    items.add("Corroborated A elsewhere", importance=5, axis=900, topic="topic_a")
    b = items.add("Corroborated B", importance=4, axis=901, topic="topic_b")
    items.add("Corroborated B elsewhere", importance=4, axis=901, topic="topic_b")
    cluster(conn, episode_date=DAY)
    guest = create(conn, "guest").id
    preferences.store(
        conn, "no A", [Rule(scope=("topic", "topic_a"), action="exclude")],
        episode_id=None, listener_id=guest,
    )  # fmt: skip
    clients = {PRIMARY: FakeLLMClient([answer()]), guest: FakeLLMClient([answer()])}
    for listener, client in clients.items():
        await script(
            conn, client, episode_date=DAY, config=CONFIG,
            budget=TokenBudget(limit=10_000_000), listener_id=listener,
        )  # fmt: skip

    def stored(listener: int) -> list[tuple[int, str]]:
        return [
            (r[0], r[1])
            for r in conn.execute(
                text("""
                    SELECT g.story_id, g.script_text FROM segments g
                    JOIN episodes e ON e.id = g.episode_id
                    WHERE e.listener_id = :l AND g.kind = 'story' ORDER BY g.position
                """),
                {"l": listener},
            )
        ]

    story_a, story_b = story_of(conn, a), story_of(conn, b)
    primary, guest_rows = stored(PRIMARY), stored(guest)
    assert primary[0][0] == story_a
    assert guest_rows[0][0] == story_b
    assert story_a not in [s for s, _ in guest_rows]
    assert not any("Corroborated A" in t for _, t in guest_rows)
    guest_open = conn.execute(
        text("""
            SELECT g.script_text FROM segments g JOIN episodes e ON e.id = g.episode_id
            WHERE e.listener_id = :l AND g.kind = 'open'
        """),
        {"l": guest},
    ).scalar_one()
    guest_sections = prompt_payload(clients[guest].requests[0])["sections"]
    assert opening.check(guest_open, DAY, guest_sections) is None
    assert guest_rows[0][1].startswith(f"In {guest_sections[0]}: ")
    assert set(guest_sections) <= set(OUTLET_SECTIONS.values())

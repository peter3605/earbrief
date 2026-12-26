"""Tester's probes for EAR-B42 (``docs/specs/story-sections.md``).

- An item heard that this listener may not see gives no section, and does not fall back to the
  story's canonical item (EI-4).
- The list keeps each episode's stories apart, in order, and equal to the detail when a segment in
  the middle has no timing or the last chapter is a story.
- The two pages that show the player pass their own listener, and still render when the sections
  file is broken (EI-11).
- Counting listens pays one more query for sections, no more.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, event, text

from conftest import NewSource
from earbrief import episodes, listeners, sections
from earbrief.web import app as web_app
from test_account_pages import Env
from test_account_pages_probes import env as env  # the fixture
from test_account_pages_probes import rated_episode
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_api_listener import World
from test_api_listener import world as world  # the fixture
from test_player import client as client  # the fixture
from test_player import config as config  # the fixture
from test_player import episode as episode  # the fixture
from test_story_sections import BUSINESS, SPORTS, tags, timed_row, topic, two_topics
from test_web import TOKEN
from test_why import Builder
from test_why import build as build  # the fixture


def test_a_heard_item_the_listener_may_not_see_does_not_fall_back_to_the_canonical_one(
    build: Builder,
) -> None:
    story_id, items = two_topics(build)
    build.conn.execute(
        text("""
            UPDATE raw_items SET listener_id = :l
            WHERE id = (SELECT raw_item_id FROM items WHERE id = :i)
        """),
        {"l": build.other, "i": items[1]},
    )
    mine, _ = build.episode(build.owner, [(story_id, items[1], False, None)])
    theirs, (t_seg,) = build.episode(build.other, [(story_id, items[1], False, None)])

    assert tags(build, build.owner, mine) == {}
    assert tags(build, build.other, theirs) == {t_seg: SPORTS}


def test_the_list_keeps_episodes_apart_and_matches_each_detail(
    world: World, new_source: NewSource
) -> None:
    b = Builder(world.conn, new_source)
    story_id, items = two_topics(b)
    unmapped, _ = b.story([{"source": "Weaving", "url": "https://w.example/a"}])
    topic(b.conn, "Weaving", "underwater basket weaving")
    # Three stories; the middle one is not timed, so the first runs up to the third.
    gap, (g1, _, g3) = b.episode(
        world.ada,
        [
            (story_id, items[1], False, None),
            (story_id, None, False, None),
            (unmapped, None, False, None),
        ],
    )
    timed_row(b.conn, g1, 100, 2_000)
    timed_row(b.conn, g3, 5_433, 9_010)
    one, (o1,) = b.episode(world.ada, [(story_id, None, False, None)])
    timed_row(b.conn, o1, 0, 1_234)
    untimed, _ = b.episode(world.ada, [(story_id, None, False, None)])
    b.conn.execute(
        text("UPDATE episodes SET audio_url = 'x', duration_ms = 9010 WHERE id = ANY(:ids)"),
        {"ids": [gap, one, untimed]},
    )

    listed = {e["id"]: e["stories"] for e in world.get("/episodes").json()["episodes"]}

    sports, business = ({"key": t.key, "label": t.label} for t in (SPORTS, BUSINESS))
    assert listed[untimed] is None
    assert [s["section"] for s in listed[gap]] == [sports, None]
    assert [s["duration_s"] for s in listed[gap]] == pytest.approx([5.333, 3.577])
    assert [s["section"] for s in listed[one]] == [business]
    for eid in (gap, one):
        detail = world.get(f"/episodes/{eid}").json()["segments"]
        assert listed[eid] == [
            {"section": s["section"], "duration_s": s["end_s"] - s["start_s"]} for s in detail
        ]


@pytest.fixture
def chapters_shown(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, list[Any]]]:
    """The listener and the sections each rendered page's player was given."""
    seen: list[tuple[int, list[Any]]] = []
    real = web_app.player_context

    def spy(conn: Any, episode: Any, token: Any, config: Any, listener_id: int, **kw: Any) -> dict:
        context = real(conn, episode, token, config, listener_id, **kw)
        seen.append((listener_id, [c["section"] for c in context["chapters"]]))
        return context

    monkeypatch.setattr(web_app, "player_context", spy)
    return seen


@pytest.fixture
def broken_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text("sections: [")
    real = sections.load
    monkeypatch.setattr(sections, "load", lambda: real(path))


def all_soccer(conn: Connection) -> None:
    conn.execute(text("UPDATE sources SET topics = ARRAY['soccer']"))


@pytest.mark.anyio
async def test_the_owners_page_gets_the_owners_sections(
    conn: Connection, client: Any, episode: int, chapters_shown: list
) -> None:
    all_soccer(conn)

    assert client.get(f"/listen/{episode}", params={"t": TOKEN}).status_code == 200
    assert chapters_shown == [(listeners.PRIMARY, [None, SPORTS, SPORTS, None])]


@pytest.mark.anyio
async def test_the_owners_page_renders_with_a_broken_sections_file(
    client: Any, episode: int, chapters_shown: list, broken_file: None
) -> None:
    page = client.get(f"/listen/{episode}", params={"t": TOKEN})

    assert page.status_code == 200
    assert page.text.count('<summary class="queue__row">') == 2
    assert chapters_shown == [(listeners.PRIMARY, [None] * 4)]


@pytest.mark.anyio
async def test_the_account_page_gets_its_own_listeners_sections_even_with_a_broken_file(
    env: Env,
    conn: Connection,
    new_source: NewSource,
    chapters_shown: list,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    await rated_episode(env, conn, new_source, env.me)
    all_soccer(conn)

    assert env.client.get("/account").status_code == 200
    real = sections.load
    monkeypatch.setattr(sections, "load", lambda: real(tmp_path / "missing.yaml"))
    assert env.client.get("/account").status_code == 200

    assert chapters_shown == [
        (env.me, [None, SPORTS, SPORTS, None]),
        (env.me, [None] * 4),
    ]


def test_counting_listens_reads_sections_in_one_query(build: Builder) -> None:
    story_id, _ = two_topics(build)
    eid, segments = build.episode(build.owner, [(story_id, None, False, None)] * 3)
    for n, segment in enumerate(segments):
        timed_row(build.conn, segment, n * 1_000, n * 1_000 + 900)
    build.conn.execute(text("UPDATE episodes SET audio_url = 'x' WHERE id = :e"), {"e": eid})
    seen: list[str] = []

    def count(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        seen.append(statement)

    event.listen(build.conn, "before_cursor_execute", count)
    try:
        views = episodes.episode_segments(build.conn, eid, build.owner)
    finally:
        event.remove(build.conn, "before_cursor_execute", count)

    assert [v.section for v in views] == [BUSINESS] * 3
    assert sum("s.topics[1]" in s for s in seen) == 1
    assert len(seen) == 5  # episode, segments, ratings, sources, and now sections

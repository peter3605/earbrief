"""Each story's section, for pages and the app (EAR-B42, ``docs/specs/story-sections.md``).

- **Config**: every section in the shipped file has a display entry with its own key; ``tag`` gives
  none for no topic or an unmapped one; a file without ``display`` parses, a malformed one does not.
- **Service** (:func:`earbrief.episodes.story_sections`, database): the section of the item heard,
  not the story's canonical item; nothing for another listener's episode, private newsletter or
  ``primary_only`` fallback (EI-4).
- **API and player**: ``section`` in the detail and the player's chapters, null on the open, close
  and local segments; ``stories`` in the list, equal to the detail's, null without timed stories, in
  a fixed number of queries.
- **A broken sections file**: replies still come, with null sections and one line in the log
  without content (EI-8, EI-11).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, event, text

from conftest import NewSource
from earbrief import episodes, listeners, sections
from earbrief.sections import SectionTag
from earbrief.web import api
from earbrief.web.app import player_context
from test_api_listener import World, episode_for, story_episode
from test_api_listener import world as world  # the fixture
from test_why import DAY, Builder
from test_why import build as build  # the fixture

SPORTS = SectionTag("sports", "Sports")
TECH = SectionTag("tech", "Tech")
BUSINESS = SectionTag("business", "Business")


# ── Config ─────────────────────────────────────────────────────────────────


def test_the_shipped_file_shows_each_section_with_its_own_key_and_label() -> None:
    shipped = sections.load()

    assert set(shipped.by_topic.values()) == set(shipped.display)
    keys = [tag.key for tag in shipped.display.values()]
    assert len(keys) == len(set(keys))
    assert {name: (t.key, t.label) for name, t in shipped.display.items()} == {
        "world news": ("world", "World"),
        "politics": ("politics", "Politics"),
        "local news": ("local", "Local"),
        "science and health": ("science", "Science"),
        "sports": ("sports", "Sports"),
        "tech": ("tech", "Tech"),
        "business": ("business", "Business"),
    }


def test_an_unmapped_topic_no_topic_or_no_entry_has_no_tag() -> None:
    shipped = sections.load()
    bare = sections.parse("sections:\n  chess: games\ndefault: other\n")

    assert shipped.tag("soccer") == SPORTS
    for topic in (None, "", "underwater basket weaving"):
        assert shipped.tag(topic) is None
    assert bare.display == {} and bare.tag("chess") is None


@pytest.mark.parametrize(
    "display",
    [
        "- a list",
        "  games: Games",
        "  games: {key: games}",
        "  games: {label: Games}",
        "  games: {key: Games, label: Games}",
        "  games: {key: two-words, label: Games}",
        "  games: {key: games, label: ''}",
    ],
)
def test_a_malformed_display_mapping_is_refused(display: str) -> None:
    document = f"sections:\n  chess: games\ndefault: other\ndisplay:\n{display}\n"

    with pytest.raises(ValueError, match="sections file"):
        sections.parse(document)


# ── Service ────────────────────────────────────────────────────────────────


def topic(conn: Connection, source: str, value: str) -> None:
    conn.execute(
        text("UPDATE sources SET topics = ARRAY[:t, 'AI'] WHERE name = :n"),
        {"t": value, "n": source},
    )


def timed_row(conn: Connection, segment_id: int, start: int, end: int) -> None:
    conn.execute(
        text("UPDATE segments SET start_ms = :a, end_ms = :b WHERE id = :id"),
        {"a": start, "b": end, "id": segment_id},
    )


def two_topics(build: Builder, **canonical: Any) -> tuple[int, list[int]]:
    """A story whose canonical item is business and whose other member is sports."""
    story_id, items = build.story(
        [
            {"source": "Markets", "url": "https://markets.example/a", **canonical},
            {"source": "Scores", "url": "https://scores.example/a"},
        ],
    )
    topic(build.conn, "Markets", "stock market, earnings and macroeconomics")
    topic(build.conn, "Scores", "soccer")
    return story_id, items


def tags(build: Builder, listener: int, *episode_ids: int) -> dict[int, SectionTag]:
    return episodes.story_sections(build.conn, listener_id=listener, episode_ids=episode_ids)


def test_the_section_is_the_item_heard_not_the_canonical_item(build: Builder) -> None:
    story_id, items = two_topics(build)
    heard, (h_seg,) = build.episode(build.owner, [(story_id, items[1], False, None)])
    old, (o_seg,) = build.episode(build.owner, [(story_id, None, False, None)])

    assert tags(build, build.owner, heard, old) == {h_seg: SPORTS, o_seg: BUSINESS}


def test_the_sources_first_topic_decides_and_an_unmapped_one_has_no_section(
    build: Builder,
) -> None:
    story_id, _ = build.story([{"source": "Weaving", "url": "https://w.example/a"}])
    topic(build.conn, "Weaving", "underwater basket weaving")  # its second topic is AI
    eid, _ = build.episode(build.owner, [(story_id, None, False, None)])

    assert tags(build, build.owner, eid) == {}


def test_another_listeners_episode_ids_give_nothing(build: Builder) -> None:
    story_id, _ = two_topics(build)
    mine, (m_seg,) = build.episode(build.owner, [(story_id, None, False, None)])
    theirs, _ = build.episode(build.other, [(story_id, None, False, None)])

    assert tags(build, build.owner, mine, theirs) == {m_seg: BUSINESS}
    assert tags(build, build.other, mine) == {}


def test_a_fallback_item_that_is_another_listeners_newsletter_says_nothing(
    build: Builder,
) -> None:
    story_id, _ = two_topics(build, private_to=build.other)
    mine, _ = build.episode(build.owner, [(story_id, None, False, None)])
    theirs, (t_seg,) = build.episode(build.other, [(story_id, None, False, None)])

    assert tags(build, build.owner, mine) == {}
    assert tags(build, build.other, theirs) == {t_seg: BUSINESS}


def test_a_primary_only_source_has_no_section_for_anyone_else(build: Builder) -> None:
    story_id, _ = two_topics(build)
    build.conn.execute(text("UPDATE sources SET primary_only = true WHERE name = 'Markets'"))
    mine, _ = build.episode(build.owner, [(story_id, None, False, None)])
    primary, (p_seg,) = build.episode(listeners.PRIMARY, [(story_id, None, False, None)])

    assert tags(build, build.owner, mine) == {}
    assert tags(build, listeners.PRIMARY, primary) == {p_seg: BUSINESS}


def test_the_players_chapters_carry_the_section_for_the_listener_given(build: Builder) -> None:
    story_id, items = two_topics(build)
    eid, (segment,) = build.episode(build.owner, [(story_id, items[1], False, None)])
    timed_row(build.conn, segment, 0, 5_000)
    episode = {"id": eid, "episode_date": DAY, "duration_ms": 5_000, "audio_url": "/a.mp3"}

    mine = player_context(build.conn, episode, None, None, build.owner)
    theirs = player_context(build.conn, episode, None, None, build.other)

    assert [c["section"] for c in mine["chapters"]] == [SPORTS]
    assert [c["section"] for c in theirs["chapters"]] == [None]


def test_the_list_runs_the_same_queries_for_one_episode_as_for_fifty(build: Builder) -> None:
    story_id, _ = two_topics(build)

    def add() -> None:
        eid, (segment,) = build.episode(build.owner, [(story_id, None, False, None)])
        timed_row(build.conn, segment, 1_000, 3_500)
        build.conn.execute(text("UPDATE episodes SET audio_url = 'x' WHERE id = :e"), {"e": eid})

    def listed() -> tuple[int, list[episodes.EpisodeSummary]]:
        seen: list[str] = []

        def count(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
            seen.append(statement)

        event.listen(build.conn, "before_cursor_execute", count)
        try:
            found = episodes.list_episodes(build.conn, build.owner)
        finally:
            event.remove(build.conn, "before_cursor_execute", count)
        return len(seen), found

    add()
    queries_for_one, _ = listed()
    for _ in range(49):
        add()
    queries_for_fifty, found = listed()

    assert queries_for_fifty == queries_for_one == 3
    assert len(found) == 50
    assert all(e.stories == [episodes.StoryLength(BUSINESS, 2.5)] for e in found)


# ── API ────────────────────────────────────────────────────────────────────


def set_topics(conn: Connection) -> None:
    for n, value in enumerate(("soccer", "AI", "AI")):
        topic(conn, f"Wire {n}", value)


@pytest.mark.anyio
async def test_the_list_and_the_detail_agree_on_each_storys_section_and_length(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    set_topics(world.conn)
    # The sign-off becomes the local segment's neighbour: a local segment has no section.
    world.conn.execute(
        text("""
            INSERT INTO segments (episode_id, position, kind, script_text, start_ms, end_ms)
            VALUES (:e, 4, 'local', 'x', 64700, 70000)
        """),
        {"e": eid},
    )

    detail = world.get(f"/episodes/{eid}").json()
    (listed,) = world.get("/episodes").json()["episodes"]

    opening, first, second, signoff, local = detail["segments"]
    assert [s["section"] for s in (opening, signoff, local)] == [None, None, None]
    shown = [first["section"], second["section"]]
    assert sorted(s["key"] for s in shown) == ["sports", "tech"]
    assert listed["stories"] == [
        {"section": s["section"], "duration_s": s["end_s"] - s["start_s"]} for s in (first, second)
    ]
    assert "stories" not in detail


def test_an_episode_without_timed_stories_lists_null(world: World) -> None:
    episode_for(world, world.ada)

    (listed,) = world.get("/episodes").json()["episodes"]

    assert listed["stories"] is None


@pytest.mark.anyio
async def test_another_listeners_list_has_none_of_it(world: World, new_source: NewSource) -> None:
    eid = await story_episode(world, new_source)
    set_topics(world.conn)

    assert world.get("/episodes", "bea").json() == {"episodes": [], "missed": None}
    assert world.get(f"/episodes/{eid}", "bea").status_code == 404
    assert episodes.story_sections(world.conn, listener_id=world.bea, episode_ids=[eid]) == {}


@pytest.mark.anyio
@pytest.mark.parametrize("document", [None, "sections: [", "display: nonsense-secret"])
async def test_a_broken_sections_file_leaves_sections_null_and_still_replies(
    world: World,
    new_source: NewSource,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    document: str | None,
) -> None:
    eid = await story_episode(world, new_source)
    set_topics(world.conn)
    path = tmp_path / "broken.yaml"
    if document is not None:
        path.write_text(document)
    real = sections.load
    monkeypatch.setattr(sections, "load", lambda: real(path))

    with caplog.at_level(logging.WARNING, logger="earbrief"):
        listed = world.get("/episodes")
        detail = world.get(f"/episodes/{eid}")

    assert listed.status_code == detail.status_code == 200
    assert [s["section"] for s in listed.json()["episodes"][0]["stories"]] == [None, None]
    assert {s["section"] for s in detail.json()["segments"]} == {None}
    lines = [r for r in caplog.records if r.name == "earbrief.episodes"]
    assert [(r.getMessage(), r.exc_info) for r in lines] == [
        ("sections: file unreadable, replying without sections", None)
    ] * 2  # one for each reply


def test_the_new_fields_are_optional_in_the_schema() -> None:
    schema = json.loads(api.schema_text())["components"]["schemas"]

    assert set(schema["SectionOut"]["required"]) == {"key", "label"}
    assert "section" not in schema["SegmentOut"]["required"]
    assert "stories" not in schema["EpisodeListItemOut"].get("required", [])
    assert "stories" not in schema["EpisodeDetailOut"]["properties"]

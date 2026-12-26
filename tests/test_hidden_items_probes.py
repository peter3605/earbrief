"""Probes around the hidden-item rule (EAR-B54), beyond ``test_hidden_items.py``.

- Two hidden stories, the first of the episode and one after a ``local`` segment: chapters, the
  API, show notes and feedback give each the same number, and nothing private is shown.
- A segment that names a hidden item by ``item_id`` is hidden too, whichever way it was found.
- The ID3 chapter document that publish writes carries no private headline.
- Two listeners' episodes loaded in one query are each checked against their own listener.
- A guest's own newsletter is shown to that guest.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief.publish import chapter_metadata, load_segments, load_segments_many
from test_api import API
from test_hidden_items import EXPECTED, SECRET_SOURCE, SECRET_TITLE, TITLES, URLS, Scene


def private_item(scene: Scene, segment: int) -> int:
    """The canonical item of ``segment``'s story."""
    return scene.conn.execute(
        text("""
            SELECT st.canonical_item_id FROM segments g JOIN stories st ON st.id = g.story_id
            WHERE g.id = :g
        """),
        {"g": segment},
    ).scalar_one()


def test_two_hidden_stories_around_a_local_segment_keep_one_number_everywhere(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    scene = Scene(conn, new_source, tmp_path, "newsletter", "guest")
    # Order becomes open, local, story 1 (hidden), story 2 (hidden), story 3, sign-off.
    conn.execute(
        text(
            "UPDATE segments SET position = position + 100 WHERE episode_id = :e AND position > 0"
        ),
        {"e": scene.episode},
    )
    conn.execute(
        text("UPDATE segments SET position = position - 99 WHERE episode_id = :e AND position > 0"),
        {"e": scene.episode},
    )
    conn.execute(
        text("""
            INSERT INTO segments (episode_id, position, kind, script_text, start_ms, end_ms)
            VALUES (:e, 1, 'local', 'x', 4100, 4500)
        """),
        {"e": scene.episode},
    )
    conn.execute(
        text("""
            UPDATE raw_items SET listener_id = (SELECT id FROM listeners WHERE name = 'other')
            WHERE id = (SELECT raw_item_id FROM items WHERE id = :i)
        """),
        {"i": private_item(scene, scene.segments[0])},
    )

    pages = scene.pages()

    for name, body in pages.items():
        for secret in (TITLES[0], URLS[0], SECRET_TITLE, "secret.example", SECRET_SOURCE):
            assert secret not in body, (name, secret)
    expected = ["Open", "Traffic and weather", "Story 1", "Story 2", TITLES[2], "Sign-off"]
    api = scene.site.client.get(f"{API}/episodes/{scene.episode}", headers=scene.bearer).json()
    assert [s["title"] for s in api["segments"]] == expected
    assert re.findall(r'"title": ?"([^"]+)"', pages["chapters"])[-6:] == expected
    assert "1. Story 1&lt;br/&gt;\n2. Story 2&lt;br/&gt;\n3. " + TITLES[2] in pages["feed"]
    assert re.findall(r"Story \d", pages["feedback"]) == ["Story 1", "Story 2"]


@pytest.mark.parametrize("why_hidden", ["newsletter", "primary_only"])
def test_an_item_named_by_the_segment_is_hidden_by_the_same_rule(
    conn: Connection, new_source: NewSource, tmp_path: Path, why_hidden: str
) -> None:
    scene = Scene(conn, new_source, tmp_path, why_hidden, "guest")
    conn.execute(
        text("UPDATE segments SET item_id = :i WHERE id = :g"),
        {"i": private_item(scene, scene.segments[1]), "g": scene.segments[1]},
    )

    for name, body in scene.pages().items():
        for secret in (SECRET_TITLE, "secret.example", SECRET_SOURCE):
            assert secret not in body, (name, secret)
    api = scene.site.client.get(f"{API}/episodes/{scene.episode}", headers=scene.bearer).json()
    assert [s["title"] for s in api["segments"]] == EXPECTED


def test_the_id3_chapters_publish_writes_carry_no_private_headline(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    scene = Scene(conn, new_source, tmp_path, "primary_only", "guest")

    document = chapter_metadata(load_segments(conn, scene.episode), title="Friday")

    assert SECRET_TITLE not in document
    assert re.findall(r"^title=(.*)$", document, re.M) == ["Friday", *EXPECTED]


def test_two_listeners_episodes_in_one_query_are_each_checked_against_their_own(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    scene = Scene(conn, new_source, tmp_path, "newsletter", "guest")
    story = conn.execute(
        text("SELECT story_id FROM segments WHERE id = :g"), {"g": scene.segments[1]}
    ).scalar_one()
    owner = conn.execute(text("SELECT id FROM listeners WHERE name = 'other'")).scalar_one()
    theirs = conn.execute(
        text("""
            INSERT INTO episodes (listener_id, episode_date, status)
            VALUES (:l, '2031-01-01', 'published') RETURNING id
        """),
        {"l": owner},
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO segments (episode_id, story_id, position, kind, script_text)
            VALUES (:e, :s, 0, 'story', 'x')
        """),
        {"e": theirs, "s": story},
    )

    loaded = load_segments_many(conn, [scene.episode, theirs])

    assert [s.title for s in loaded[theirs]] == [SECRET_TITLE]
    assert [s.title for s in loaded[scene.episode]] == [None, TITLES[0], None, TITLES[2], None]


def test_a_guests_own_newsletter_is_shown_to_them(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    scene = Scene(conn, new_source, tmp_path, "own-newsletter", "guest")

    pages = scene.pages()

    for name in ("chapters", "listen", "account", "feedback", "feed", "api"):
        assert SECRET_TITLE in pages[name], name
        assert "Story 2" not in pages[name], name

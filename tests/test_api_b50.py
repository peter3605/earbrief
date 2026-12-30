"""EAR-B50: ``missed`` on the episode list and ``section`` on the onboarding topics."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from earbrief import delivery, onboarding, sections
from earbrief.web import api
from test_api_listener import World, build
from test_multi_listener import owned_by
from test_web import published

#: A Monday. 09:00 in New York, so past the 05:00 run.
DAY = dt.date(2026, 12, 7)
MORNING = dt.datetime(2026, 12, 7, 14, 0, tzinfo=dt.UTC)
RUN = dt.datetime(2026, 12, 7, 10, 0, tzinfo=dt.UTC)  # 05:00 in New York
BEFORE = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.UTC)


def set_up(world: World, *, started: dt.datetime | None = BEFORE, zone: str | None = None) -> None:
    for listener in (world.ada, world.bea):
        world.conn.execute(
            text("UPDATE listeners SET started_at = :s WHERE id = :l"),
            {"s": BEFORE, "l": listener},
        )
    world.conn.execute(
        text("UPDATE listeners SET started_at = :s WHERE id = :l"),
        {"s": started, "l": world.ada},
    )
    if zone is not None:
        world.conn.execute(
            text("UPDATE listeners SET time_zone = :z WHERE id = :l"),
            {"z": zone, "l": world.ada},
        )


def run_row(conn: Connection, *, finished: bool = True, day: dt.date = DAY) -> None:
    conn.execute(
        text("""
            INSERT INTO morning_runs (episode_date, started_at, finished_at)
            VALUES (:d, :s, :f)
        """),
        {"d": day, "s": RUN, "f": RUN + dt.timedelta(minutes=20) if finished else None},
    )


def reply(world: World, now: dt.datetime = MORNING, who: str = "ada") -> dict[str, object]:
    world.site.clock.now = now
    r = world.get("/episodes", who)
    assert r.status_code == 200, r.text
    body: dict[str, object] = r.json()
    return body


def publish_for(world: World, listener: int, day: dt.date = DAY) -> int:
    return owned_by(world.conn, published(world.conn, world.site.config, day), listener)


def test_a_finished_run_with_no_episode_is_missed(world_off: World) -> None:
    set_up(world_off)
    run_row(world_off.conn)
    assert reply(world_off) == {"episodes": [], "missed": "2026-12-07"}


@pytest.mark.parametrize("state", ["running", "never started"])
def test_a_run_that_has_not_finished_is_not_a_miss(world_off: World, state: str) -> None:
    set_up(world_off)
    if state == "running":
        run_row(world_off.conn, finished=False)
    assert reply(world_off)["missed"] is None


@pytest.mark.parametrize("started", [RUN + dt.timedelta(minutes=1), RUN, None])
def test_a_listener_who_started_too_late_for_the_run_missed_nothing(
    world_off: World, started: dt.datetime | None
) -> None:
    set_up(world_off, started=started)
    run_row(world_off.conn)
    assert reply(world_off)["missed"] is None


def test_a_published_episode_is_not_a_miss(world_off: World) -> None:
    set_up(world_off)
    run_row(world_off.conn)
    publish_for(world_off, world_off.ada)
    assert reply(world_off)["missed"] is None


@pytest.mark.parametrize(
    ("status", "missed"),
    [("queued", None), ("running", None), ("failed", "2026-12-07")],
)
def test_a_first_episode_being_made_is_not_a_miss(
    world_off: World, status: str, missed: str | None
) -> None:
    set_up(world_off)
    run_row(world_off.conn)
    world_off.conn.execute(
        text("""
            INSERT INTO jobs (listener_id, kind, status, created_at)
            VALUES (:l, 'first_episode', :s, :now)
        """),
        {"l": world_off.ada, "s": status, "now": RUN},
    )
    assert reply(world_off)["missed"] == missed


def test_a_listener_whose_date_is_not_new_yorks_waits_for_the_one_run(world_off: World) -> None:
    set_up(world_off, zone="Asia/Tokyo")
    run_row(world_off.conn)
    run_row(world_off.conn, day=DAY + dt.timedelta(days=1))
    # 16:00 UTC on the 7th is the 8th in Tokyo and the 7th in New York.
    assert reply(world_off, MORNING + dt.timedelta(hours=2))["missed"] is None
    # 11:00 UTC on the 7th is the 7th in both.
    assert reply(world_off, RUN + dt.timedelta(hours=1))["missed"] == "2026-12-07"


@pytest.mark.parametrize(
    ("now", "started", "missed"),
    [
        (dt.datetime(2026, 12, 7, 11, 59, tzinfo=dt.UTC), BEFORE, None),  # 06:59
        (dt.datetime(2026, 12, 7, 12, 0, tzinfo=dt.UTC), BEFORE, "2026-12-07"),  # 07:00
        (MORNING, RUN - dt.timedelta(minutes=1), "2026-12-07"),  # started 04:59
        (MORNING, RUN, None),  # started 05:00
        (MORNING, RUN + dt.timedelta(hours=1), None),
        (MORNING, None, None),
    ],
)
def test_by_time_zone_an_episode_is_missed_from_seven_local(
    world_on: World, now: dt.datetime, started: dt.datetime | None, missed: str | None
) -> None:
    set_up(world_on, started=started)
    assert reply(world_on, now)["missed"] == missed


def test_by_time_zone_the_date_is_the_listeners(world_on: World) -> None:
    set_up(world_on, zone="Asia/Tokyo")
    # 23:00 UTC on the 7th is 08:00 on the 8th in Tokyo.
    assert reply(world_on, dt.datetime(2026, 12, 7, 23, 0, tzinfo=dt.UTC))["missed"] == "2026-12-08"


def test_another_listeners_episode_or_miss_never_shows(world_off: World) -> None:
    set_up(world_off, started=None)
    run_row(world_off.conn)
    # ada has not started, bea has: the miss is bea's alone.
    assert reply(world_off, who="bea")["missed"] == "2026-12-07"
    assert reply(world_off)["missed"] is None
    set_up(world_off)
    publish_for(world_off, world_off.bea)
    assert reply(world_off) == {"episodes": [], "missed": "2026-12-07"}
    assert reply(world_off, who="bea")["missed"] is None


def test_a_failing_query_gives_null_and_the_list_still_loads(
    world_off: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    set_up(world_off)
    run_row(world_off.conn)
    publish_for(world_off, world_off.ada, DAY - dt.timedelta(days=1))

    def broken(conn: Connection, *args: object, **kwargs: object) -> None:
        conn.execute(text("SELECT secret_column FROM no_such_table"))

    monkeypatch.setattr(delivery, "_missed_date", broken)
    body = reply(world_off)
    assert body["missed"] is None
    assert len(body["episodes"]) == 1  # type: ignore[arg-type]
    assert "missed: not known" in caplog.text and "no_such_table" not in caplog.text


def test_a_topic_carries_its_section_or_null(
    world_off: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def topics() -> dict[str, object]:
        return {t["key"]: t["section"] for t in world_off.get("/topics").json()["topics"]}

    by_key = topics()
    assert by_key["world"] == {"key": "world", "label": "World"}
    assert by_key["ai"] == {"key": "tech", "label": "Tech"}
    cards = onboarding.topic_cards() | {"world": onboarding.TopicCard(None, None)}
    monkeypatch.setattr(onboarding, "topic_cards", lambda: cards)
    assert topics()["world"] is None and topics()["ai"] == {"key": "tech", "label": "Tech"}


def test_an_unreadable_sections_file_leaves_the_topics(
    world_off: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def unreadable() -> sections.Sections:
        raise ValueError("bad file")

    monkeypatch.setattr(sections, "load", unreadable)
    r = world_off.get("/topics")
    assert r.status_code == 200
    topics = r.json()["topics"]
    assert topics and all(t["section"] is None for t in topics)
    assert "sections: file unreadable" in caplog.text


def test_every_catalog_topic_carries_its_own_section(world_off: World) -> None:
    tags = {tag.key: tag.label for tag in sections.load().display.values()}
    cards = onboarding.topic_cards()
    shown = api._topic_sections()
    assert len(cards) > 0
    assert {key: (tag.key, tag.label) for key, tag in shown.items()} == {
        key: (card.section, tags[card.section]) for key, card in cards.items() if card.section
    }
    # The test database offers only some of the catalog; each one offered says the same.
    topics = world_off.get("/topics").json()["topics"]
    assert any(topic["section"] for topic in topics)
    for topic in topics:
        card = cards.get(topic["key"])
        key = card.section if card else None
        expected = {"key": key, "label": tags[key]} if key else None
        assert topic["section"] == expected, topic["key"]


@pytest.mark.parametrize(
    ("zone", "now", "missed"),
    [
        # 23:00 on the 7th in Los Angeles is the 8th in New York.
        ("America/Los_Angeles", dt.datetime(2026, 12, 8, 7, 0, tzinfo=dt.UTC), None),
        # 02:30 on the 7th in Los Angeles, just after the run finished.
        ("America/Los_Angeles", dt.datetime(2026, 12, 7, 10, 30, tzinfo=dt.UTC), "2026-12-07"),
        # Kolkata turns to the 8th at 18:30 UTC.
        ("Asia/Kolkata", dt.datetime(2026, 12, 7, 18, 29, tzinfo=dt.UTC), "2026-12-07"),
        ("Asia/Kolkata", dt.datetime(2026, 12, 7, 18, 30, tzinfo=dt.UTC), None),
        # Kiritimati is 14 hours ahead: already the 8th when the run starts.
        ("Pacific/Kiritimati", dt.datetime(2026, 12, 7, 10, 30, tzinfo=dt.UTC), None),
    ],
)
def test_with_one_run_a_miss_needs_the_same_date_in_both_places(
    world_off: World, zone: str, now: dt.datetime, missed: str | None
) -> None:
    set_up(world_off, zone=zone)
    run_row(world_off.conn)
    assert reply(world_off, now)["missed"] == missed


@pytest.mark.parametrize(
    ("zone", "seven"),
    [
        ("America/Los_Angeles", dt.datetime(2026, 12, 7, 15, 0, tzinfo=dt.UTC)),
        ("Asia/Kolkata", dt.datetime(2026, 12, 7, 1, 30, tzinfo=dt.UTC)),
        ("Pacific/Kiritimati", dt.datetime(2026, 12, 6, 17, 0, tzinfo=dt.UTC)),
    ],
)
def test_by_time_zone_seven_is_the_listeners_own(
    world_on: World, zone: str, seven: dt.datetime
) -> None:
    set_up(world_on, zone=zone)
    assert reply(world_on, seven - dt.timedelta(minutes=1))["missed"] is None
    assert reply(world_on, seven)["missed"] == "2026-12-07"
    publish_for(world_on, world_on.ada)
    assert reply(world_on, seven)["missed"] is None


@pytest.mark.parametrize("status", ["queued", "running"])
def test_by_time_zone_a_first_episode_being_made_is_not_a_miss(
    world_on: World, status: str
) -> None:
    set_up(world_on)
    assert reply(world_on)["missed"] == "2026-12-07"
    world_on.conn.execute(
        text("""
            INSERT INTO jobs (listener_id, kind, status, created_at)
            VALUES (:l, 'first_episode', :s, :now)
        """),
        {"l": world_on.ada, "s": status, "now": RUN},
    )
    assert reply(world_on)["missed"] is None
    assert reply(world_on, who="bea")["missed"] == "2026-12-07", "ada's job is hers alone"


@pytest.fixture
def world_off(conn: Connection, tmp_path: Path) -> World:
    return build(conn, tmp_path, delivery_by_time_zone=False)


@pytest.fixture
def world_on(conn: Connection, tmp_path: Path) -> World:
    return build(conn, tmp_path, delivery_by_time_zone=True)

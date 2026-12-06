"""The follow-up bonus's input: which candidates follow a story the listener thumbed up.

Covers decision 0002 (EAR-42) against the real candidate query: the parent must have aired in
this listener's own episode before the date being built, and their latest-updated rating on it
must be a thumbs-up. Another listener's thumbs never count (EI-4), and the same ratings give the
same scores (EI-6).
"""

from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief.cluster import cluster
from earbrief.listeners import PRIMARY, create
from earbrief.rank import load_config, score
from earbrief.script import Pick, load_candidates, load_stories
from test_script import DAY, Items

YESTERDAY = DAY - dt.timedelta(days=1)
T0 = dt.datetime(2026, 11, 1, 9, tzinfo=dt.UTC)


def two_stories(conn: Connection, new_source: NewSource) -> tuple[int, int]:
    """A parent story and a child story (``parent_story_id`` set), returned as ids."""
    items = Items(conn, new_source("Guardian", source_class="outlet", trust_score=0.9))
    items.add("Parent", axis=1)
    items.add("Child", axis=2)
    cluster(conn, episode_date=DAY)
    titles = dict(
        conn.execute(
            text(
                "SELECT i.title, st.id FROM stories st JOIN items i ON i.id = st.canonical_item_id"
            )
        ).all()
    )
    parent, child = titles["Parent"], titles["Child"]
    conn.execute(
        text("UPDATE stories SET parent_story_id = :p WHERE id = :c"), {"p": parent, "c": child}
    )
    return parent, child


def air(conn: Connection, story: int, on: dt.date, listener: int = PRIMARY) -> int:
    """The segment id of ``story`` airing in ``listener``'s episode on ``on``."""
    episode = conn.execute(
        text("""
            INSERT INTO episodes (listener_id, episode_date, status)
            VALUES (:l, :d, 'published')
            ON CONFLICT (listener_id, episode_date) DO UPDATE SET status = episodes.status
            RETURNING id
        """),
        {"l": listener, "d": on},
    ).scalar_one()
    return conn.execute(
        text("""
            INSERT INTO segments (episode_id, story_id, kind, position, script_text)
            VALUES (:e, :s, 'story', 1, 'heard') RETURNING id
        """),
        {"e": episode, "s": story},
    ).scalar_one()


def rate(conn: Connection, segment: int, rating: int, minutes: int = 0) -> None:
    conn.execute(
        text("""
            INSERT INTO segment_ratings (segment_id, rating, updated_at)
            VALUES (:s, :r, :t)
        """),
        {"s": segment, "r": rating, "t": T0 + dt.timedelta(minutes=minutes)},
    )


def flag(conn: Connection, story: int, listener: int = PRIMARY, date: dt.date = DAY) -> bool:
    by_id = {p.story_id: p for p in load_candidates(conn, date, listener_id=listener)}
    return by_id[story].follow_up


def test_a_story_whose_parent_was_thumbed_up_is_a_follow_up(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, YESTERDAY), 1)

    assert flag(conn, child) is True
    assert flag(conn, parent) is False


def test_a_parent_that_aired_unrated_gives_no_bonus(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    air(conn, parent, YESTERDAY)

    assert flag(conn, child) is False


def test_a_parent_thumbed_down_gives_no_bonus(conn: Connection, new_source: NewSource) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, YESTERDAY), -1)

    assert flag(conn, child) is False


def test_a_later_thumbs_down_cancels_an_earlier_thumbs_up(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, DAY - dt.timedelta(days=3)), 1, minutes=0)
    rate(conn, air(conn, parent, YESTERDAY), -1, minutes=10)

    assert flag(conn, child) is False


def test_a_later_thumbs_up_wins_over_an_earlier_thumbs_down(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, DAY - dt.timedelta(days=3)), -1, minutes=0)
    rate(conn, air(conn, parent, YESTERDAY), 1, minutes=10)

    assert flag(conn, child) is True


def test_a_story_without_a_parent_is_never_a_follow_up(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, YESTERDAY), 1)
    conn.execute(text("UPDATE stories SET parent_story_id = NULL WHERE id = :c"), {"c": child})

    assert flag(conn, child) is False


def test_the_other_listeners_thumbs_up_gives_no_bonus_either_way(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    guest = create(conn, "guest").id
    rate(conn, air(conn, parent, YESTERDAY), 1)

    assert flag(conn, child) is True
    assert flag(conn, child, listener=guest) is False

    rate(conn, air(conn, parent, YESTERDAY, listener=guest), -1)
    other = create(conn, "other").id
    rate(conn, air(conn, parent, YESTERDAY, listener=other), 1)

    assert flag(conn, child, listener=guest) is False
    assert flag(conn, child, listener=other) is True
    assert flag(conn, child) is True


def test_a_parent_aired_on_the_episode_date_or_later_does_not_count(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, DAY), 1)
    rate(conn, air(conn, parent, DAY + dt.timedelta(days=1)), 1, minutes=1)

    assert flag(conn, child) is False
    # Once the parent's thumbed-up airing is before the date, it counts (the window no longer
    # holds these stories on that date, so load them by id).
    (later,) = load_stories(conn, {child}, DAY + dt.timedelta(days=2))
    assert later.follow_up is True


def test_load_stories_carries_the_flag_for_replay(conn: Connection, new_source: NewSource) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, YESTERDAY), 1)

    (loaded,) = load_stories(conn, {child}, DAY)

    assert loaded.follow_up is True


def test_a_thumbs_up_after_the_cutoff_does_not_count_for_replay(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, YESTERDAY), 1, minutes=10)
    cutoff = T0 + dt.timedelta(minutes=5)

    (before,) = [p for p in load_candidates(conn, DAY, rated_before=cutoff) if p.story_id == child]
    (after,) = [p for p in load_candidates(conn, DAY) if p.story_id == child]
    (by_id,) = load_stories(conn, {child}, DAY, rated_before=cutoff)
    (by_id_now,) = load_stories(conn, {child}, DAY)

    assert (before.follow_up, after.follow_up) == (False, True)
    assert (by_id.follow_up, by_id_now.follow_up) == (False, True)


def test_the_same_date_with_the_same_ratings_scores_the_same(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, YESTERDAY), 1)
    config = load_config()

    def scores() -> dict[int, float]:
        pool: list[Pick] = load_candidates(conn, DAY)
        newest = max(p.last_seen_at for p in pool)
        return {p.story_id: score(p, config, newest=newest) for p in pool}

    first = scores()

    assert scores() == first
    assert first.keys() == {parent, child}
    assert flag(conn, child) is True


# Added by the tester (EAR-42 verification).


def test_the_second_listeners_thumbs_up_gives_the_primary_no_bonus(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    guest = create(conn, "guest").id
    air(conn, parent, YESTERDAY)  # the primary heard it and did not rate it
    rate(conn, air(conn, parent, YESTERDAY, listener=guest), 1, minutes=5)

    assert flag(conn, child, listener=guest) is True
    assert flag(conn, child) is False


def test_the_second_listeners_thumbs_up_counts_even_if_the_primary_never_heard_the_parent(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    guest = create(conn, "guest").id
    rate(conn, air(conn, parent, YESTERDAY, listener=guest), 1)

    assert flag(conn, child) is False
    assert flag(conn, child, listener=guest) is True


def test_another_listeners_later_thumbs_down_does_not_cancel_this_listeners_up(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    guest = create(conn, "guest").id
    rate(conn, air(conn, parent, YESTERDAY), 1, minutes=0)
    rate(conn, air(conn, parent, YESTERDAY, listener=guest), -1, minutes=60)

    assert flag(conn, child) is True
    assert flag(conn, child, listener=guest) is False


def test_a_thumbed_up_grandparent_does_not_count(conn: Connection, new_source: NewSource) -> None:
    items = Items(conn, new_source("Guardian", source_class="outlet", trust_score=0.9))
    items.add("Grandparent", axis=1)
    items.add("Parent", axis=2)
    items.add("Child", axis=3)
    cluster(conn, episode_date=DAY)
    ids = dict(
        conn.execute(
            text(
                "SELECT i.title, st.id FROM stories st JOIN items i ON i.id = st.canonical_item_id"
            )
        ).all()
    )
    grand, parent, child = ids["Grandparent"], ids["Parent"], ids["Child"]
    for p, c in ((grand, parent), (parent, child)):
        conn.execute(
            text("UPDATE stories SET parent_story_id = :p WHERE id = :c"), {"p": p, "c": c}
        )
    rate(conn, air(conn, grand, DAY - dt.timedelta(days=3)), 1)
    air(conn, parent, YESTERDAY)

    assert flag(conn, parent) is True
    assert flag(conn, child) is False


def test_the_bonus_reaches_the_score_of_a_loaded_candidate(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    air(conn, parent, DAY - dt.timedelta(days=3))
    config = load_config()

    def child_score() -> float:
        pool = {p.story_id: p for p in load_candidates(conn, DAY)}
        newest = max(p.last_seen_at for p in pool.values())
        return score(pool[child], config, newest=newest)

    before = child_score()
    rate(conn, air(conn, parent, YESTERDAY), 1)
    after = child_score()

    # No profile, so the 0.10 weight is scaled by 1 / 0.70 like the other terms.
    assert after - before == pytest.approx(0.10 / 0.70)


# Added by the tester (EAR-42 fix round 1 verification).


def rate_at(conn: Connection, segment: int, rating: int, at: dt.datetime) -> None:
    conn.execute(
        text("INSERT INTO segment_ratings (segment_id, rating, updated_at) VALUES (:s, :r, :t)"),
        {"s": segment, "r": rating, "t": at},
    )


def replayed_flag(conn: Connection, story: int) -> bool:
    import eval.replay as replay_mod

    (day,) = replay_mod.load_days(conn, DAY, DAY)
    (loaded,) = [c for c in day.candidates if c.story_id == story]
    return loaded.follow_up


def test_replay_ignores_a_thumbs_up_on_the_parent_given_after_that_days_run(
    conn: Connection, new_source: NewSource
) -> None:
    from eval.replay import run_started

    parent, child = two_stories(conn, new_source)
    air(conn, child, DAY)  # DAY's episode aired, so replay rebuilds it
    rate_at(conn, air(conn, parent, YESTERDAY), 1, run_started(DAY) + dt.timedelta(hours=1))

    assert replayed_flag(conn, child) is False
    assert flag(conn, child) is True  # the morning run counts every rating so far


def test_replay_counts_a_thumbs_up_on_the_parent_given_before_that_days_run(
    conn: Connection, new_source: NewSource
) -> None:
    from eval.replay import run_started

    parent, child = two_stories(conn, new_source)
    air(conn, child, DAY)
    rate_at(conn, air(conn, parent, YESTERDAY), 1, run_started(DAY) - dt.timedelta(hours=1))

    assert replayed_flag(conn, child) is True


def test_a_rating_stamped_exactly_at_the_cutoff_does_not_count(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    cutoff = T0 + dt.timedelta(minutes=5)
    rate_at(conn, air(conn, parent, YESTERDAY), 1, cutoff)

    (loaded,) = [p for p in load_candidates(conn, DAY, rated_before=cutoff) if p.story_id == child]

    assert loaded.follow_up is False


def test_with_a_cutoff_a_later_thumbs_down_after_it_does_not_cancel_an_earlier_up(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    cutoff = T0 + dt.timedelta(minutes=30)
    rate(conn, air(conn, parent, DAY - dt.timedelta(days=3)), 1, minutes=0)
    rate(conn, air(conn, parent, YESTERDAY), -1, minutes=60)

    (as_of,) = [p for p in load_candidates(conn, DAY, rated_before=cutoff) if p.story_id == child]

    assert as_of.follow_up is True
    assert flag(conn, child) is False


# EAR-B29: the app's complete and skip events are signals too (decision 0019).


def listen(
    conn: Connection,
    segment: int,
    kind: str,
    *,
    listener: int = PRIMARY,
    at: dt.datetime = T0,
    received: dt.datetime | None = None,
) -> None:
    episode = conn.execute(
        text("SELECT episode_id FROM segments WHERE id = :s"), {"s": segment}
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO app_listen_events (listener_id, episode_id, chapter_index, segment_id, kind,
                                           position_ms, client_event_id, occurred_at, received_at)
            VALUES (:l, :e, 1, :s, :k, 0, gen_random_uuid(), :at, :rec)
        """),
        {"l": listener, "e": episode, "s": segment, "k": kind, "at": at, "rec": received or at},
    )


def test_a_completed_parent_with_no_thumb_earns_the_bonus(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    listen(conn, air(conn, parent, YESTERDAY), "complete")

    assert flag(conn, child) is True


def test_a_thumbed_down_parent_that_was_completed_earns_nothing(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    segment = air(conn, parent, YESTERDAY)
    rate(conn, segment, -1)
    listen(conn, segment, "complete", at=T0 + dt.timedelta(minutes=30))

    assert flag(conn, child) is False


def test_a_skipped_parent_earns_nothing(conn: Connection, new_source: NewSource) -> None:
    parent, child = two_stories(conn, new_source)
    segment = air(conn, parent, YESTERDAY)
    listen(conn, segment, "complete", at=T0)
    listen(conn, segment, "skip", at=T0 + dt.timedelta(minutes=5))

    assert flag(conn, child) is False


def test_a_replay_cutoff_before_received_at_ignores_the_event(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    # It happened early and reached the server late: a replay then could not have known.
    listen(
        conn,
        air(conn, parent, YESTERDAY),
        "complete",
        at=T0,
        received=T0 + dt.timedelta(minutes=30),
    )
    cutoff = T0 + dt.timedelta(minutes=10)

    (before,) = [p for p in load_candidates(conn, DAY, rated_before=cutoff) if p.story_id == child]
    (after,) = [p for p in load_candidates(conn, DAY) if p.story_id == child]
    (by_id,) = load_stories(conn, {child}, DAY, rated_before=cutoff)

    assert (before.follow_up, after.follow_up, by_id.follow_up) == (False, True, False)


def test_another_listeners_completion_does_not_count(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    guest = create(conn, "guest").id
    air(conn, parent, YESTERDAY)  # the primary heard it and did nothing
    listen(conn, air(conn, parent, YESTERDAY, listener=guest), "complete", listener=guest)

    assert flag(conn, child, listener=guest) is True
    assert flag(conn, child) is False


# Tester (EAR-B29): EI-4 on the primary's own segment, start-only, and several airings.


def test_a_guests_completion_on_the_primarys_segment_does_not_count(
    conn: Connection, new_source: NewSource
) -> None:
    parent, child = two_stories(conn, new_source)
    guest = create(conn, "guest").id
    listen(conn, air(conn, parent, YESTERDAY), "complete", listener=guest)

    assert flag(conn, child) is False
    assert flag(conn, child, listener=guest) is False


def test_a_started_only_parent_earns_nothing(conn: Connection, new_source: NewSource) -> None:
    parent, child = two_stories(conn, new_source)
    segment = air(conn, parent, YESTERDAY)
    listen(conn, segment, "start")
    listen(conn, segment, "stop", at=T0 + dt.timedelta(minutes=3))

    assert flag(conn, child) is False


@pytest.mark.parametrize(
    ("thumb_minutes", "kind", "expected"),
    [
        (0, "skip", False),  # a thumbs-up, then a later skip on a later airing
        (60, "skip", True),  # a later thumbs-up beats an earlier skip
        (0, "complete", True),
    ],
)
def test_across_airings_the_latest_signal_by_time_decides(
    conn: Connection, new_source: NewSource, thumb_minutes: int, kind: str, expected: bool
) -> None:
    parent, child = two_stories(conn, new_source)
    rate(conn, air(conn, parent, YESTERDAY - dt.timedelta(days=1)), 1, minutes=thumb_minutes)
    listen(conn, air(conn, parent, YESTERDAY), kind, at=T0 + dt.timedelta(minutes=30))

    assert flag(conn, child) is expected

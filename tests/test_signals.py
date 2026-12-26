"""Learning signals from thumbs and the app's listening events (EAR-B29, decision 0019).

- **Signals** — one per (listener, story segment): a thumb wins, else the latest complete (+1) or
  skip (-1); start and stop give nothing; non-story chapters and other listeners are ignored;
  a cutoff filters events by ``received_at``.
- **The profile update** — a completed segment acts as a thumbs-up and a skipped one as a
  thumbs-down, thumbs and events mix, ``from_app`` is counted and the seed fades by signals.
- **The bandit** — an exploration segment's signal is its reward; a thumb beats an event.
- **EI-11 / EI-4** — with no events, or with events of another listener only, outputs are the
  thumbs-only ones.
"""

from __future__ import annotations

import datetime as dt
import logging

import pytest
from sqlalchemy import Connection, text

from earbrief import profile as profiles
from earbrief.listeners import create
from earbrief.profile import PRIORS
from earbrief.signals import SIGNALS_CTE
from test_profile import AI, NOW, SEED, SPORT, Segments, close, days_ago, profile_row, seed
from test_profile import segments as segments

T = dt.datetime(2026, 11, 28, 12, 0, tzinfo=dt.UTC)


def minutes(n: int, base: dt.datetime = T) -> dt.datetime:
    return base + dt.timedelta(minutes=n)


def event(
    conn: Connection,
    segment: int | None,
    kind: str,
    *,
    at: dt.datetime = T,
    received: dt.datetime | None = None,
    listener: int = 1,
    episode: int | None = None,
) -> None:
    if episode is None:
        episode = conn.execute(
            text("SELECT episode_id FROM segments WHERE id = :s"), {"s": segment}
        ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO app_listen_events (listener_id, episode_id, chapter_index, segment_id, kind,
                                           position_ms, client_event_id, occurred_at, received_at)
            VALUES (:l, :e, 0, :s, :k, 0, gen_random_uuid(), :at, :rec)
        """),
        {"l": listener, "e": episode, "s": segment, "k": kind, "at": at, "rec": received or at},
    )


def signals(
    conn: Connection, listener: int = 1, before: dt.datetime | None = None
) -> dict[int, tuple[int, str]]:
    rows = conn.execute(
        text(SIGNALS_CTE + "SELECT segment_id, value, source FROM signals"),
        {"listener": listener, "rated_before": before},
    )
    return {r.segment_id: (r.value, r.source) for r in rows}


# ── Signals ────────────────────────────────────────────────────────────────


def test_a_thumb_beats_a_complete_and_a_skip_on_the_same_segment(
    conn: Connection, segments: Segments
) -> None:
    down, up = segments.add(AI, "ai"), segments.add(SPORT, "sport")
    segments.rate(down, -1)
    segments.rate(up, 1)
    event(conn, down, "complete", at=minutes(5))
    event(conn, up, "skip", at=minutes(5))

    assert signals(conn) == {down: (-1, "thumb"), up: (1, "thumb")}


def test_the_latest_complete_or_skip_wins(conn: Connection, segments: Segments) -> None:
    a, b = segments.add(AI, "ai"), segments.add(SPORT, "sport")
    event(conn, a, "skip", at=minutes(1))
    event(conn, a, "complete", at=minutes(2))
    event(conn, b, "complete", at=minutes(1))
    event(conn, b, "skip", at=minutes(2))

    assert signals(conn) == {a: (1, "app"), b: (-1, "app")}


def test_start_and_stop_alone_give_nothing(conn: Connection, segments: Segments) -> None:
    a = segments.add(AI, "ai")
    event(conn, a, "start")
    event(conn, a, "stop", at=minutes(1))

    assert signals(conn) == {}


def test_non_story_chapters_and_segmentless_events_are_ignored(
    conn: Connection, segments: Segments
) -> None:
    opening = conn.execute(
        text("""
            INSERT INTO segments (episode_id, position, script_text, kind)
            VALUES (:e, 0, 'open', 'open') RETURNING id
        """),
        {"e": segments.episode},
    ).scalar_one()
    event(conn, opening, "complete", episode=segments.episode)
    event(conn, None, "complete", episode=segments.episode)

    assert signals(conn) == {}


def test_another_listeners_events_and_thumbs_are_never_used(
    conn: Connection, segments: Segments
) -> None:
    guest = create(conn, "guest").id
    a, b = segments.add(AI, "ai"), segments.add(SPORT, "sport")
    event(conn, a, "complete", listener=guest)
    segments.rate(b, 1)

    assert signals(conn) == {b: (1, "thumb")}
    assert signals(conn, listener=guest) == {}  # the episodes are the primary's


def test_the_cutoff_filters_events_by_received_at_and_thumbs_by_updated_at(
    conn: Connection, segments: Segments
) -> None:
    a, b = segments.add(AI, "ai"), segments.add(SPORT, "sport")
    # Happened before the cutoff, reached the server after it.
    event(conn, a, "complete", at=minutes(1), received=minutes(30))
    segments.rate(b, 1, at=minutes(30))
    cutoff = minutes(10)

    assert signals(conn, before=cutoff) == {}
    assert signals(conn, before=minutes(40)) == {a: (1, "app"), b: (1, "thumb")}
    assert signals(conn) == {a: (1, "app"), b: (1, "thumb")}


def test_a_thumb_after_the_cutoff_does_not_hide_an_earlier_event(
    conn: Connection, segments: Segments
) -> None:
    a = segments.add(AI, "ai")
    event(conn, a, "complete", at=minutes(1))
    segments.rate(a, -1, at=minutes(30))

    assert signals(conn, before=minutes(10)) == {a: (1, "app")}
    assert signals(conn) == {a: (-1, "thumb")}


# ── The profile update ─────────────────────────────────────────────────────


@pytest.mark.parametrize(("kind", "value"), [("complete", 1), ("skip", -1)])
def test_a_completed_or_skipped_segment_acts_as_a_thumb(
    conn: Connection, segments: Segments, kind: str, value: int
) -> None:
    seed(conn)
    ai = segments.add(AI, "ai")
    segments.rate(ai, value)
    profiles.update(conn, NOW)
    expected = profile_row(conn)

    conn.execute(text("DELETE FROM segment_ratings"))
    event(conn, ai, kind, at=NOW)
    result = profiles.update(conn, NOW)
    got = profile_row(conn)

    assert got.learned_embedding is not None and expected.learned_embedding is not None
    assert close(got.learned_embedding, expected.learned_embedding)
    assert close(got.embedding or [], expected.embedding or [])
    assert got.topic_weights == expected.topic_weights == {"ai": 0.67 if value > 0 else 0.33}
    assert (result.rated, result.from_app) == (1, 1)


def test_thumbs_and_events_mix_in_one_update(conn: Connection, segments: Segments) -> None:
    seed(conn)
    segments.rate(segments.add(AI, "ai"), 1)
    event(conn, segments.add(SPORT, "sport"), "skip", at=NOW)
    event(conn, segments.add(AI, "ai"), "complete", at=NOW)

    result = profiles.update(conn, NOW)

    assert (result.rated, result.from_app) == (3, 2)
    # ai: two ups of two (1+2)/(2+2); sport: one down (1+0)/(2+1)
    assert profile_row(conn).topic_weights == {"ai": 0.75, "sport": 0.33}


def test_the_update_log_line_counts_app_signals_and_no_event_contents(
    conn: Connection, segments: Segments, caplog: pytest.LogCaptureFixture
) -> None:
    event(conn, segments.add(AI, "ai"), "complete", at=NOW)
    with caplog.at_level(logging.INFO, logger="earbrief.profile"):
        profiles.update(conn, NOW)

    (line,) = [r.getMessage() for r in caplog.records if "profile update" in r.getMessage()]
    assert "1 rated (1 from app)" in line
    assert "complete" not in line and "client_event" not in line


def test_the_seed_fade_counts_app_signals(conn: Connection, segments: Segments) -> None:
    seed(conn)
    for _ in range(15):
        event(conn, segments.add(AI, "ai"), "complete", at=NOW)

    profiles.update(conn, NOW)

    assert profiles.rated_segments(conn) == 15
    expected = profiles.normalize([0.75 * s + 0.25 * a for s, a in zip(SEED, AI, strict=True)])
    assert close(profile_row(conn).embedding or [], expected)


def test_an_old_event_is_out_of_the_window_but_still_fades_the_seed(
    conn: Connection, segments: Segments
) -> None:
    seed(conn)
    event(conn, segments.add(AI, "ai"), "complete", at=days_ago(61))

    profiles.update(conn, NOW)

    assert profile_row(conn).learned_embedding is None
    assert profiles.rated_segments(conn) == 1


# ── The bandit ─────────────────────────────────────────────────────────────


def arms(conn: Connection) -> dict[str, tuple[int, int, int]]:
    return {a["topic"]: (a["alpha"], a["beta"], a["trials"]) for a in profiles.arms(conn)}


def test_exploration_rewards_come_from_completes_and_skips(
    conn: Connection, segments: Segments
) -> None:
    profiles.save_priors(conn, {"ai": PRIORS["stated"], "sport": PRIORS["other"]})
    event(conn, segments.add(AI, "ai", exploration=True), "complete", at=NOW)
    event(conn, segments.add(SPORT, "sport", exploration=True), "skip", at=NOW)
    event(conn, segments.add(SPORT, "sport", exploration=True), "start", at=NOW)  # no trial

    profiles.update(conn, NOW)

    assert arms(conn) == {"ai": (4, 1, 1), "sport": (1, 4, 1)}


def test_a_thumbs_down_beats_a_completion_in_the_arm(conn: Connection, segments: Segments) -> None:
    profiles.save_priors(conn, {"ai": PRIORS["stated"]})
    a = segments.add(AI, "ai", exploration=True)
    segments.rate(a, -1)
    event(conn, a, "complete", at=NOW)

    profiles.update(conn, NOW)

    assert arms(conn) == {"ai": (3, 2, 1)}


def test_a_normal_slot_segment_changes_no_arm(conn: Connection, segments: Segments) -> None:
    profiles.save_priors(conn, {"ai": PRIORS["stated"]})
    event(conn, segments.add(AI, "ai"), "complete", at=NOW)

    profiles.update(conn, NOW)

    assert arms(conn) == {"ai": (3, 1, 0)}


# ── EI-11 and EI-4 ─────────────────────────────────────────────────────────


def test_another_listeners_events_change_nothing_for_the_first(
    conn: Connection, segments: Segments
) -> None:
    profiles.save_priors(conn, {"ai": PRIORS["stated"], "sport": PRIORS["other"]})
    seed(conn)
    segments.rate(segments.add(AI, "ai", exploration=True), 1)
    skipped = segments.add(SPORT, "sport", exploration=True)

    def run() -> tuple:
        result = profiles.update(conn, NOW)
        p = profile_row(conn)
        return (result, p.embedding, p.learned_embedding, p.topic_weights, arms(conn))

    run()  # settle: the first update writes the arms
    before = run()
    guest = create(conn, "guest").id
    event(conn, skipped, "complete", at=NOW, listener=guest)
    event(conn, skipped, "skip", at=NOW, listener=guest)

    after = run()

    assert after[0] == before[0] and after[0].from_app == 0
    assert after[1:] == before[1:]


# ── Tester (EAR-B29): one shared definition, no copies ─────────────────────


def test_every_reader_uses_the_one_signals_definition() -> None:
    """Profile ratings, the seed fade and follow_up all start from ``SIGNALS_CTE`` verbatim."""
    import inspect
    import pathlib

    from earbrief import script

    assert profiles._ratings_query().text.startswith(SIGNALS_CTE)
    assert script._CANDIDATE_COLUMNS.startswith(SIGNALS_CTE)
    assert "SIGNALS_CTE" in inspect.getsource(profiles.rated_segments)
    # Past the shared fragment, neither reader goes to the raw tables for a signal.
    for rest in (
        profiles._ratings_query().text[len(SIGNALS_CTE) :],
        script._CANDIDATE_COLUMNS[len(SIGNALS_CTE) :],
    ):
        assert "segment_ratings" not in rest
        assert "app_listen_events" not in rest
    src = pathlib.Path(profiles.__file__).parent
    for name in ("profile.py", "script.py", "bandit.py", "rank.py"):
        body = (src / name).read_text()
        assert "app_listen_events" not in body.replace("``app_listen_events``", ""), name


def test_guest_events_on_the_primarys_segment_never_reach_either_listener(
    conn: Connection, segments: Segments
) -> None:
    guest = create(conn, "guest").id
    a = segments.add(AI, "ai")
    event(conn, a, "complete", listener=guest)

    assert signals(conn) == {}
    assert signals(conn, listener=guest) == {}
    assert profiles.rated_segments(conn) == 0


def test_a_cutoff_equal_to_received_at_excludes_the_event(
    conn: Connection, segments: Segments
) -> None:
    a = segments.add(AI, "ai")
    event(conn, a, "complete", at=minutes(1), received=minutes(10))

    assert signals(conn, before=minutes(10)) == {}
    assert signals(conn, before=minutes(11)) == {a: (1, "app")}


def test_the_latest_verdict_is_by_occurred_at_not_received_at(
    conn: Connection, segments: Segments
) -> None:
    a = segments.add(AI, "ai")
    # The skip happened later but was uploaded first.
    event(conn, a, "skip", at=minutes(5), received=minutes(6))
    event(conn, a, "complete", at=minutes(1), received=minutes(20))

    assert signals(conn) == {a: (-1, "app")}
    # A replay at minute 10 has only the skip; at 30 both, and the skip still wins.
    assert signals(conn, before=minutes(10)) == {a: (-1, "app")}
    assert signals(conn, before=minutes(30)) == {a: (-1, "app")}

"""The nightly profile update: learning from segment thumbs (design section 9, EAR-31).

- **The math** — the decay, the learned vector and the topic weights, no database.
- **The update** — ``profile.update`` against the rolled-back connection: a
  thumbs-up pulls the profile toward its segment's story, a thumbs-down pushes it
  away, an unrated segment changes nothing, and the seed vector, the typed rules
  and anything outside the window are left alone.
- **The run** — the daily run does the update first and survives its failure.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from collections.abc import Sequence
from typing import Any

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import profile as profiles
from earbrief.listeners import Listener
from earbrief.llm import EMBEDDING_DIMS
from earbrief.profile import (
    PRIORS,
    Rating,
    decay,
    learned_topic_weights,
    learned_vector,
    rated_segments,
)
from earbrief.rank import cosine

NOW = dt.datetime(2026, 11, 29, 10, 0, tzinfo=dt.UTC)


def unit(axis: int, dims: int = EMBEDDING_DIMS) -> list[float]:
    return [1.0 if i == axis else 0.0 for i in range(dims)]


def mix(*parts: tuple[float, int]) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMS
    for weight, axis in parts:
        vector[axis] += weight
    return profiles.normalize(vector)


def close(a: Sequence[float], b: Sequence[float], tol: float = 1e-5) -> bool:
    return len(a) == len(b) and all(
        math.isclose(x, y, abs_tol=tol) for x, y in zip(a, b, strict=True)
    )


def days_ago(days: float) -> dt.datetime:
    return NOW - dt.timedelta(days=days)


# ── The math ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("age", "weight"), [(0, 1.0), (21, 0.5), (42, 0.25), (-1, 1.0)])
def test_a_rating_counts_half_as_much_every_21_days(age: float, weight: float) -> None:
    assert decay(days_ago(age), NOW) == pytest.approx(weight)


def test_nothing_rated_is_nothing_learned() -> None:
    assert learned_vector([], NOW) is None
    assert learned_topic_weights([], NOW) == {}


def test_the_learned_vector_is_up_minus_half_of_down() -> None:
    ratings = [
        Rating(1, NOW, unit(0, 3), "a"),
        Rating(-1, NOW, unit(1, 3), "b"),
    ]
    assert close(learned_vector(ratings, NOW) or [], profiles.normalize([1, -0.5, 0]))


def test_only_thumbs_down_is_a_vector_pointing_away() -> None:
    assert close(learned_vector([Rating(-1, NOW, unit(2, 3), "a")], NOW) or [], [0, 0, -1])


def test_a_recent_rating_outweighs_an_old_one() -> None:
    ratings = [Rating(1, days_ago(0), unit(0, 2), "a"), Rating(1, days_ago(42), unit(1, 2), "b")]
    learned = learned_vector(ratings, NOW)
    assert learned is not None and learned[0] == pytest.approx(4 * learned[1])


def test_a_rating_older_than_60_days_is_out_of_the_window() -> None:
    old = [Rating(1, days_ago(61), unit(0, 2), "a")]
    assert learned_vector(old, NOW) is None
    assert learned_topic_weights(old, NOW) == {}


def test_topic_weights_are_a_smoothed_thumbs_up_rate() -> None:
    ratings = [
        Rating(1, NOW, unit(0, 2), "ai"),
        Rating(1, NOW, unit(0, 2), "ai"),
        Rating(1, NOW, unit(0, 2), "ai"),
        Rating(-1, NOW, unit(1, 2), "transfer_rumors"),
        Rating(-1, NOW, unit(1, 2), "transfer_rumors"),
        Rating(1, NOW, unit(1, 2), None),
    ]
    # (1 + up) / (2 + n): 4/5 and 1/4.
    assert learned_topic_weights(ratings, NOW) == {"ai": 0.8, "transfer_rumors": 0.25}


# ── The update ─────────────────────────────────────────────────────────────


class Segments:
    """Story segments of one published episode, each with a chosen vector and topic."""

    def __init__(self, conn: Connection, new_source: NewSource) -> None:
        self.conn = conn
        self.source = new_source()
        self.episode = conn.execute(
            text(
                "INSERT INTO episodes (episode_date, status) VALUES ('2026-11-28', 'published') "
                "RETURNING id"
            )
        ).scalar_one()
        self.count = 0

    def add(self, vector: Sequence[float], topic: str, *, exploration: bool = False) -> int:
        self.count += 1
        n = self.count
        vec = "[" + ",".join(repr(float(x)) for x in vector) + "]"
        raw = self.conn.execute(
            text("""
                INSERT INTO raw_items (source_id, external_id, url, raw_title, content_hash)
                VALUES (:source, :ext, :url, :title, :hash) RETURNING id
            """),
            {
                "source": self.source,
                "ext": f"x{n}",
                "url": f"https://example.invalid/{n}",
                "title": f"Story {n}",
                "hash": f"h{n}",
            },
        ).scalar_one()
        item = self.conn.execute(
            text("""
                INSERT INTO items (raw_item_id, title, summary, topics, entities, event_type,
                                   claim_type, importance, embedding, model_version)
                VALUES (:raw, :title, 's', :topics, '{}', 'other', 'reported_fact', 3,
                        CAST(:vec AS vector), 'test') RETURNING id
            """),
            {"raw": raw, "title": f"Story {n}", "topics": [topic], "vec": vec},
        ).scalar_one()
        story = self.conn.execute(
            text("""
                INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at, max_trust,
                                     embedding)
                VALUES (:item, now(), now(), 0.95, CAST(:vec AS vector)) RETURNING id
            """),
            {"item": item, "vec": vec},
        ).scalar_one()
        return self.conn.execute(
            text("""
                INSERT INTO segments (episode_id, story_id, position, script_text, kind,
                                      was_exploration)
                VALUES (:episode, :story, :position, 'text', 'story', :exploration)
                RETURNING id
            """),
            {"episode": self.episode, "story": story, "position": n, "exploration": exploration},
        ).scalar_one()

    def rate(self, segment_id: int, rating: int, at: dt.datetime = NOW) -> None:
        self.conn.execute(
            text("""
                INSERT INTO segment_ratings (segment_id, rating, updated_at)
                VALUES (:id, :rating, :at)
                ON CONFLICT (segment_id) DO UPDATE
                  SET rating = EXCLUDED.rating, updated_at = EXCLUDED.updated_at
            """),
            {"id": segment_id, "rating": rating, "at": at},
        )


@pytest.fixture
def segments(conn: Connection, new_source: NewSource) -> Segments:
    return Segments(conn, new_source)


#: The seed points between the two topics' axes, so either thumb visibly moves it.
SEED = mix((1, 0), (1, 1))
AI, SPORT = unit(0), unit(1)


def seed(conn: Connection, vector: Sequence[float] = SEED) -> None:
    profiles.save_seed(conn, profiles.Seed(["AI and sport"], list(vector), {}))


def profile_row(conn: Connection) -> profiles.Profile:
    loaded = profiles.load(conn)
    assert loaded is not None
    return loaded


def add_rule(conn: Connection) -> list[dict[str, Any]]:
    rules = [
        {
            "scope": {"topic": "transfer_rumors"},
            "action": "multiply_score",
            "factor": 0.3,
            "active": True,
        }
    ]
    conn.execute(
        text("INSERT INTO preferences (text_raw, parsed_rules) VALUES ('less rumors', :r)"),
        {"r": json.dumps(rules)},
    )
    return rules


def test_a_thumbs_up_pulls_the_profile_toward_its_segments_topic(
    conn: Connection, segments: Segments
) -> None:
    seed(conn)
    ai = segments.add(AI, "ai")
    before = cosine(profile_row(conn).embedding or [], AI)

    segments.rate(ai, 1)
    profiles.update(conn, NOW)

    after = profile_row(conn)
    assert after.learned_embedding is not None and close(after.learned_embedding, AI)
    assert cosine(after.embedding or [], AI) > before
    assert after.topic_weights == {"ai": 0.67}


def test_a_thumbs_down_pushes_the_profile_away(conn: Connection, segments: Segments) -> None:
    seed(conn)
    sport = segments.add(SPORT, "sport")
    before = cosine(profile_row(conn).embedding or [], SPORT)

    segments.rate(sport, -1)
    profiles.update(conn, NOW)

    after = profile_row(conn)
    assert cosine(after.embedding or [], SPORT) < before
    assert after.topic_weights == {"sport": 0.33}


def test_an_unrated_segment_changes_nothing(conn: Connection, segments: Segments) -> None:
    seed(conn)
    ai = segments.add(AI, "ai")
    segments.rate(ai, 1)
    profiles.update(conn, NOW)
    rated_only = profile_row(conn)

    segments.add(SPORT, "sport")  # aired, never thumbed
    profiles.update(conn, NOW)

    after = profile_row(conn)
    assert close(after.embedding or [], rated_only.embedding or [])
    assert close(after.learned_embedding or [], rated_only.learned_embedding or [])
    assert after.topic_weights == rated_only.topic_weights
    assert rated_segments(conn) == 1


def test_the_seed_and_the_typed_rules_are_untouched(conn: Connection, segments: Segments) -> None:
    seed(conn)
    rules = add_rule(conn)
    segments.rate(segments.add(AI, "ai"), 1)
    segments.rate(segments.add(SPORT, "sport"), -1)

    profiles.update(conn, NOW)

    after = profile_row(conn)
    assert after.seed_embedding is not None and close(after.seed_embedding, SEED)
    assert after.interests == ["AI and sport"]
    stored = conn.execute(text("SELECT text_raw, parsed_rules FROM preferences")).all()
    assert stored == [("less rumors", rules)]


def test_the_profile_is_the_blend_weighted_by_rated_segments(
    conn: Connection, segments: Segments
) -> None:
    seed(conn)
    for _ in range(15):
        segments.rate(segments.add(AI, "ai"), 1)

    profiles.update(conn, NOW)

    after = profile_row(conn)
    # 15 of 60 rated: three quarters seed, a quarter learned.
    expected = profiles.normalize([0.75 * s + 0.25 * a for s, a in zip(SEED, AI, strict=True)])
    assert close(after.embedding or [], expected)


def test_without_setup_the_profile_is_what_was_learned(
    conn: Connection, segments: Segments
) -> None:
    segments.rate(segments.add(AI, "ai"), 1)

    profiles.update(conn, NOW)

    after = profile_row(conn)
    assert after.seed_embedding is None
    assert close(after.embedding or [], AI)


def test_with_nothing_rated_and_no_profile_nothing_is_written(conn: Connection) -> None:
    profiles.update(conn, NOW)
    assert profiles.load(conn) is None


def test_ratings_that_age_out_leave_the_seed(conn: Connection, segments: Segments) -> None:
    seed(conn)
    segments.rate(segments.add(AI, "ai"), 1, at=days_ago(61))

    profiles.update(conn, NOW)

    after = profile_row(conn)
    assert after.learned_embedding is None
    # The seed still fades by the rating: every rating ever counts toward that.
    assert close(after.embedding or [], SEED)
    assert after.topic_weights == {}


def test_a_hand_set_topic_weight_outside_the_ratings_survives(
    conn: Connection, segments: Segments
) -> None:
    seed(conn)
    conn.execute(
        text('UPDATE profile SET topic_weights = \'{"tactical_analysis": 0.9, "ai": 0.1}\'')
    )
    segments.rate(segments.add(AI, "ai"), 1)

    profiles.update(conn, NOW)

    assert profile_row(conn).topic_weights == {"ai": 0.67, "tactical_analysis": 0.9}


def test_arms_are_their_prior_plus_the_thumbs_and_a_rerun_counts_nothing_twice(
    conn: Connection, segments: Segments
) -> None:
    profiles.save_priors(
        conn, {"ai": PRIORS["stated"], "sport": PRIORS["other"], "art": PRIORS["adjacent"]}
    )
    segments.rate(segments.add(AI, "ai", exploration=True), 1)
    segments.rate(segments.add(AI, "ai", exploration=True), 1)
    segments.rate(segments.add(SPORT, "sport", exploration=True), -1)
    segments.rate(segments.add(AI, "crypto", exploration=True), 1)  # no arm: none is made

    first = profiles.update(conn, NOW)
    second = profiles.update(conn, NOW)

    arms = {a["topic"]: (a["alpha"], a["beta"], a["trials"]) for a in profiles.arms(conn)}
    assert arms == {"ai": (5, 1, 2), "sport": (1, 4, 1), "art": (1, 1, 0)}
    assert first.arms_updated == 2 and second.arms_updated == 0


def test_rerunning_the_update_writes_the_same_profile(conn: Connection, segments: Segments) -> None:
    seed(conn)
    segments.rate(segments.add(AI, "ai"), 1)
    segments.rate(segments.add(SPORT, "sport"), -1, at=days_ago(10))

    profiles.update(conn, NOW)
    once = profile_row(conn)
    profiles.update(conn, NOW)
    twice = profile_row(conn)

    assert close(once.embedding or [], twice.embedding or [])
    assert once.topic_weights == twice.topic_weights


def test_the_command_line_updates_the_configured_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[Any] = []

    class Engine:
        def begin(self) -> Any:
            class Tx:
                def __enter__(self) -> str:
                    return "conn"

                def __exit__(self, *exc: object) -> None:
                    return None

            return Tx()

        def dispose(self) -> None:
            calls.append("disposed")

    def fake_update(conn: Any, *, listener_id: int) -> profiles.UpdateResult:
        calls.append((conn, listener_id))
        return profiles.UpdateResult(rated=3, in_window=2, learned=True, topics=2, arms_updated=1)

    listeners = [Listener(1, "primary"), Listener(2, "guest")]
    monkeypatch.setattr("sqlalchemy.create_engine", lambda *a, **k: Engine())
    monkeypatch.setattr("earbrief.listeners.all_listeners", lambda conn: listeners)
    monkeypatch.setattr(profiles, "update", fake_update)

    assert profiles.main(["update"]) == 0
    # Every listener's profile, in the one transaction.
    assert calls == [("conn", 1), ("conn", 2), "disposed"]
    out = capsys.readouterr().out
    assert "profile update (primary): 3 rated segments" in out
    assert "profile update (guest): 3 rated segments" in out


# ── The run ────────────────────────────────────────────────────────────────


def test_the_daily_run_survives_a_profile_update_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from sqlalchemy.exc import OperationalError

    from earbrief import run

    class Unreachable:
        def begin(self) -> None:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    run.profile_update_best_effort(Unreachable())  # type: ignore[arg-type]

    assert "profile update skipped" in caplog.text


def test_the_daily_run_updates_the_profile_before_the_pipeline(
    conn: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    import contextlib

    import anyio

    from earbrief import run

    order: list[str] = []

    class Engine:
        def connect(self) -> Any:
            methods = {"commit": lambda self: None, "rollback": lambda self: None}
            return contextlib.nullcontext(type("Conn", (), methods)())

        def dispose(self) -> None:
            pass

    async def stop(*args: Any, **kwargs: Any) -> Any:
        order.append("pipeline")
        raise run.PipelineError(
            "ingest", run.PipelineResult(episode_date=NOW.date()), RuntimeError("stop")
        )

    monkeypatch.setattr(run, "preflight", lambda: run.Preflight(None, None, []))  # type: ignore[arg-type]
    monkeypatch.setattr(run, "create_engine", lambda *a, **k: Engine())
    monkeypatch.setattr(run, "sessionize_best_effort", lambda engine: order.append("sessionize"))
    monkeypatch.setattr(run, "profile_update_best_effort", lambda engine: order.append("profile"))
    monkeypatch.setattr(run, "run_pipeline", stop)
    # The spend read before the run (EAR-B38): the real one; the fake connection cannot run SQL.
    real_spend = run.spend_so_far
    monkeypatch.setattr(run, "spend_so_far", lambda _c, **kw: real_spend(conn, **kw))
    monkeypatch.setattr(run, "all_listeners", lambda conn: [Listener(1, "primary")])
    monkeypatch.setattr(run, "write_run_best_effort", lambda engine, row: order.append("row"))

    assert anyio.run(run._main, NOW.date()) == 1
    assert order == ["sessionize", "profile", "pipeline", "row"]

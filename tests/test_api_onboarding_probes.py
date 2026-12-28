"""EAR-B26c tester probes: what ``test_api_onboarding.py`` leaves to simulation or to a fake row.

Covers: two real ``submit_about`` transactions racing on two connections, serialized by the
listener's row lock (one setup row, one job, both get a token, the second really waits); strict
ratings against a real segment (``true``, ``1.0``, ``"1"``, ``0`` ... all 422, nothing stored); a
run of bad zones uses no tries; the typed text and OPML are not logged on a working parse either
(EI-8).
"""

from __future__ import annotations

import datetime as dt
import logging
import threading
from pathlib import Path

import pytest
from sqlalchemy import Connection, Engine, text

from conftest import NewSource
from earbrief import listeners, onboarding
from earbrief.web import media
from test_api_listener import World, rate, segment_ids, story_episode
from test_api_onboarding import OPML, OPML_MARK, TYPED, ZONE, fresh, submit

NOW = dt.datetime(2026, 11, 6, 12, tzinfo=dt.UTC)
TOPIC = "b26c_race_probe"


@pytest.fixture
def world(conn: Connection, tmp_path: Path) -> World:
    return fresh(conn, tmp_path)


# ── Two real transactions racing ─────────────────────────────────────────────


def _about(conn: Connection, listener: int) -> str:
    return onboarding.submit_about(
        conn,
        listener,
        want="football",
        dont_want="",
        opml_data=None,
        time_zone=ZONE,
        llm=None,
        parse_model="small",
        embed_model="embed",
        first_episode_jobs=True,
        now=NOW,
    )


def test_two_real_concurrent_submits_are_serialized_and_write_one_setup_and_one_job(
    engine: Engine,
) -> None:
    with engine.begin() as setup:
        listener = listeners.create(setup, "b26c-race-probe").id
        setup.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": listener})
        setup.execute(
            text("""
                INSERT INTO topics (key, name, description, region, beta, local, position, enabled)
                VALUES (:k, 'Race probe', 'About the race probe', NULL, false, false, 9999, true)
            """),
            {"k": TOPIC},
        )
        setup.execute(
            text(
                "INSERT INTO listener_topics (listener_id, topic_key, chosen_at)"
                " VALUES (:l, :k, :n)"
            ),
            {"l": listener, "k": TOPIC, "n": NOW},
        )
    tokens: list[str] = []
    errors: list[BaseException] = []
    try:
        first = engine.connect()
        tx = first.begin()
        tokens.append(_about(first, listener))

        def second() -> None:
            try:
                with engine.begin() as other:
                    tokens.append(_about(other, listener))
            except BaseException as exc:  # reported below, not swallowed
                errors.append(exc)

        thread = threading.Thread(target=second)
        thread.start()
        thread.join(timeout=1.5)
        # The second submit must be waiting on the first's lock, not running alongside it.
        blocked = thread.is_alive()
        tx.commit()
        first.close()
        thread.join(timeout=15)
        assert not thread.is_alive() and not errors, errors
        assert blocked, "the second submit did not wait for the first to commit"
        assert len(tokens) == 2 and all(tokens) and tokens[0] != tokens[1]
        with engine.connect() as check:
            setups = check.execute(
                text("SELECT count(*) FROM preferences WHERE listener_id = :l AND kind = 'setup'"),
                {"l": listener},
            ).scalar_one()
            job_count = check.execute(
                text("SELECT count(*) FROM jobs WHERE listener_id = :l"), {"l": listener}
            ).scalar_one()
            assert (setups, job_count) == (1, 1)
            assert onboarding.is_started(check, listener)
    finally:
        with engine.begin() as clean:
            for sql in (
                "DELETE FROM jobs WHERE listener_id = :l",
                "DELETE FROM feed_tokens WHERE listener_id = :l",
                "DELETE FROM preferences WHERE listener_id = :l",
                "DELETE FROM listener_topics WHERE listener_id = :l",
                "DELETE FROM bandit_arms WHERE listener_id = :l",
                "DELETE FROM profile WHERE listener_id = :l",
                "DELETE FROM listeners WHERE id = :l",
            ):
                clean.execute(text(sql), {"l": listener})
            clean.execute(text("DELETE FROM topics WHERE key = :k"), {"k": TOPIC})


def test_a_second_submit_waits_at_the_lock_and_then_sees_the_listener_started(
    engine: Engine,
) -> None:
    """The lock itself (``FOR NO KEY UPDATE``, EAR-B55) makes the loser wait, so it learns that the
    listener started and neither parses nor seeds again."""
    with engine.begin() as setup:
        listener = listeners.create(setup, "b55-lock-probe").id
        setup.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": listener})
    seen: list[bool] = []
    try:
        with engine.connect() as first:
            first.begin()
            assert onboarding.lock_listener(first, listener) is False

            def second() -> None:
                with engine.begin() as other:
                    seen.append(onboarding.lock_listener(other, listener))

            thread = threading.Thread(target=second)
            thread.start()
            thread.join(timeout=0.5)
            blocked = thread.is_alive()
            onboarding.finish(first, listener, now=NOW)
            first.commit()
            thread.join(timeout=10)
            assert not thread.is_alive()
        assert blocked
        assert seen == [True]
    finally:
        with engine.begin() as clean:
            clean.execute(text("DELETE FROM feed_tokens WHERE listener_id = :l"), {"l": listener})
            clean.execute(text("DELETE FROM listeners WHERE id = :l"), {"l": listener})


# ── Strict ratings against a real segment ────────────────────────────────────


@pytest.mark.anyio
async def test_non_int_ratings_on_a_real_segment_are_422_and_store_nothing(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    first, _ = segment_ids(world.conn, eid)
    for bad in (True, False, 1.0, -1.0, "1", "-1", 0, [1], {"v": 1}):
        r = rate(world, eid, first, bad)
        assert r.status_code == 422, bad
    assert world.conn.execute(text("SELECT count(*) FROM segment_ratings")).scalar_one() == 0
    assert rate(world, eid, first, 1).status_code == 200  # a real int still counts


# ── Bad zones use no tries ───────────────────────────────────────────────────


def test_ten_bad_zones_then_five_tries_are_still_available(world: World) -> None:
    for _ in range(10):
        assert submit(world, time_zone="Mars/Base").status_code == 422
    for _ in range(4):
        assert submit(world, opml="nope").status_code == 422  # four tries used
    assert world.llm.calls == 0
    r = submit(world, time_zone=ZONE)
    assert r.status_code == 201, r.json()


# ── EI-8 on a working parse ──────────────────────────────────────────────────


def test_a_working_parse_logs_no_typed_text_opml_or_token(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    media.install_log_redaction()
    marker_opml = OPML.decode().replace("Tactics Weekly", OPML_MARK)
    with caplog.at_level(logging.DEBUG):
        r = submit(world, want=TYPED, dont_want=TYPED, opml=marker_opml, time_zone=ZONE)
    assert r.status_code == 201
    assert world.llm.calls  # the model really ran
    token = r.json()["feed_url"].split("t=")[1]
    logged = "\n".join(rec.getMessage() for rec in caplog.records)
    for secret in (TYPED, OPML_MARK, token, world.ada_token):
        assert secret not in logged

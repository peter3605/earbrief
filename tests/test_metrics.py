"""The metrics dashboard (EAR-B6): the numbers, their geometry, and the page.

The numbers are computed against a small history seeded into the rolled-back
database, chosen so every metric has a case that must be included, one that
must be left out, and one with nothing to divide by.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import uuid
from collections.abc import Sequence
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from conftest import NewSource
from earbrief import metrics, runs
from earbrief.guards import SpendConfig
from earbrief.listeners import create
from earbrief.llm import EMBEDDING_DIMS
from earbrief.metrics import Thumbs
from earbrief.run import write_run_best_effort
from earbrief.script import ScriptReport
from earbrief.web import create_app
from earbrief.worker.pipeline import PipelineResult
from test_admin_auth import ADMIN, UNREACHABLE, client_for, make_config

#: Standard time in New York (UTC-5), so 06:00 there is 11:00 UTC.
TODAY = dt.date(2026, 11, 20)
UTC = dt.UTC


def at(day: dt.date, hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(hour, minute), tzinfo=UTC)


def ago(days: int) -> dt.date:
    return TODAY - dt.timedelta(days=days)


class History:
    """Episodes, segments, thumbs, fetches and runs in the rolled-back database."""

    def __init__(self, conn: Connection, new_source: NewSource) -> None:
        self.conn = conn
        self.source = new_source()
        self.n = 0

    def _story(self) -> int:
        self.n += 1
        vec = "[" + ",".join("1" if i == self.n else "0" for i in range(EMBEDDING_DIMS)) + "]"
        raw = self.conn.execute(
            text("""
                INSERT INTO raw_items (source_id, external_id, url, raw_title, content_hash)
                VALUES (:source, :ext, 'https://example.invalid/', 't', :ext) RETURNING id
            """),
            {"source": self.source, "ext": f"m{self.n}"},
        ).scalar_one()
        item = self.conn.execute(
            text("""
                INSERT INTO items (raw_item_id, title, summary, topics, entities, event_type,
                                   claim_type, importance, embedding, model_version)
                VALUES (:raw, 't', 's', ARRAY['general'], '[]', 'other', 'reported_fact', 3,
                        CAST(:vec AS vector), 'test') RETURNING id
            """),
            {"raw": raw, "vec": vec},
        ).scalar_one()
        return self.conn.execute(
            text("""
                INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at,
                                     independent_source_count, max_trust, embedding)
                VALUES (:item, now(), now(), 1, 0.90, CAST(:vec AS vector)) RETURNING id
            """),
            {"item": item, "vec": vec},
        ).scalar_one()

    def episode(
        self,
        day: dt.date,
        stories: Sequence[tuple[int | None, bool]] = (),
        *,
        status: str = "published",
        published_at: dt.datetime | None = None,
        cost_cents: int | None = None,
        rated_at: dt.datetime | None = None,
    ) -> int:
        """An episode with an open at position 0, then one story per (thumb, exploration)."""
        episode = self.conn.execute(
            text("""
                INSERT INTO episodes (episode_date, status, published_at, cost_cents)
                VALUES (:d, :s, :p, :c) RETURNING id
            """),
            {"d": day, "s": status, "p": published_at, "c": cost_cents},
        ).scalar_one()
        self.conn.execute(
            text("""
                INSERT INTO segments (episode_id, position, script_text, kind)
                VALUES (:e, 0, 'open', 'open')
            """),
            {"e": episode},
        )
        for position, (thumb, exploration) in enumerate(stories, start=1):
            segment = self.conn.execute(
                text("""
                    INSERT INTO segments (episode_id, story_id, position, script_text, kind,
                                          was_exploration)
                    VALUES (:e, :s, :p, 'text', 'story', :x) RETURNING id
                """),
                {"e": episode, "s": self._story(), "p": position, "x": exploration},
            ).scalar_one()
            if thumb is not None:
                self.conn.execute(
                    text("""
                        INSERT INTO segment_ratings (segment_id, rating, updated_at)
                        VALUES (:id, :r, :at)
                    """),
                    {"id": segment, "r": thumb, "at": rated_at or at(day, 20)},
                )
        return episode

    def fetch(self, episode: int, device: str, when: dt.datetime) -> None:
        self.conn.execute(
            text("""
                INSERT INTO listen_events (request_id, episode_id, event, ua_hash, ip_hash,
                                           created_at)
                VALUES (:r, :e, 'fetch', :ua, 'home', :at)
            """),
            {"r": uuid.uuid4(), "e": episode, "ua": device, "at": when},
        )

    def run(
        self,
        day: dt.date,
        started: dt.datetime,
        *,
        outcome: str = "published",
        cost: float = 0.0,
        grounding: tuple[int, int] | None = None,
        started_from: str | None = None,
    ) -> int:
        return runs.write(
            self.conn,
            runs.RunRecord(
                episode_date=day,
                started_at=started,
                finished_at=started + dt.timedelta(minutes=4),
                started_from=started_from,
                outcome=outcome,
                stage_ms={"ingest": 1200, "script": 30_000},
                tokens=1000,
                tts_characters=500,
                cost_cents=cost,
                grounding_checked=grounding[0] if grounding else None,
                grounding_rejected=grounding[1] if grounding else None,
            ),
        )


@pytest.fixture
def history(conn: Connection, new_source: NewSource) -> History:
    h = History(conn, new_source)

    # Outside the window: its thumb counts toward the seed's fade, nothing else.
    old = h.episode(ago(40), [(1, False)], published_at=at(ago(40), 10))
    h.fetch(old, "phone", at(ago(40), 12))

    # Two days ago: on time (05:30 in New York), three stories behind an open.
    # The third is exploration and was thumbed down; the second is unrated.
    on_time = h.episode(
        ago(2),
        [(1, False), (None, False), (-1, True)],
        published_at=at(ago(2), 10, 30),
        cost_cents=27,
    )
    h.fetch(on_time, "phone", at(ago(2), 12))
    h.fetch(on_time, "phone", at(ago(2), 18))  # the same device again
    h.fetch(on_time, "speaker", at(ago(2), 13))
    h.run(ago(2), at(ago(2), 10), outcome="script", cost=3.2, grounding=(10, 10))
    h.run(ago(2), at(ago(2), 10, 20), cost=20.0, grounding=(8, 1))

    # Yesterday: late (06:30 in New York), two stories, fetched by nobody.
    h.episode(ago(1), [(1, False), (None, False)], published_at=at(ago(1), 11, 30), cost_cents=25)
    h.run(ago(1), at(ago(1), 10), cost=24.0, started_from="scripted")  # resumed at TTS

    # Three days ago: failed at script, so no episode cost; the run still spent.
    h.episode(ago(3), [], status="failed")
    h.run(ago(3), at(ago(3), 10), outcome="script", cost=5.4, grounding=(4, 4))
    return h


# ── The numbers ────────────────────────────────────────────────────────────


def day(m: metrics.Metrics, date: dt.date) -> metrics.Day:
    (found,) = (d for d in m.days if d.day == date)
    return found


def test_the_window_is_thirty_days_ending_today() -> None:
    days = metrics.window(TODAY)
    assert len(days) == 30
    assert days[0] == ago(29)
    assert days[-1] == TODAY


def test_episodes_fetched_counts_devices_not_requests(conn: Connection, history: History) -> None:
    m = metrics.collect(conn, TODAY)

    assert (day(m, ago(2)).devices, day(m, ago(2)).fetches) == (2, 3)
    assert (day(m, ago(1)).devices, day(m, ago(1)).fetches) == (0, 0)
    # Not published: no episode to fetch, which is not the same as zero devices.
    assert day(m, ago(3)).devices is None
    assert [d.day for d in m.published] == [ago(2), ago(1)]


def test_rating_rate_is_rated_story_segments_over_story_segments(
    conn: Connection, history: History
) -> None:
    m = metrics.collect(conn, TODAY)

    assert day(m, ago(2)).rating_rate == pytest.approx(2 / 3)
    assert day(m, ago(1)).rating_rate == pytest.approx(1 / 2)
    assert day(m, ago(3)).rating_rate is None  # no story segments, not 0%
    # The open is not a story segment, and the old episode is outside the window.
    assert m.rating_rate == pytest.approx(3 / 5)


def test_thumbs_by_position_number_the_stories_not_the_segments(
    conn: Connection, history: History
) -> None:
    m = metrics.collect(conn, TODAY)

    assert m.by_position == {
        1: Thumbs(segments=2, up=2, down=0),
        2: Thumbs(segments=2, up=0, down=0),
        3: Thumbs(segments=1, up=0, down=1),
    }
    assert m.by_position[1].up_share == 1.0
    assert m.by_position[2].up_share is None


def test_exploration_is_compared_with_every_other_story_segment(
    conn: Connection, history: History
) -> None:
    m = metrics.collect(conn, TODAY)

    assert m.exploration == Thumbs(segments=1, up=0, down=1)
    assert m.baseline == Thumbs(segments=4, up=2, down=0)
    assert m.exploration.up_share == 0.0
    assert m.baseline.up_share == 1.0


def test_grounding_comes_from_the_last_run_that_scripted(
    conn: Connection, history: History
) -> None:
    m = metrics.collect(conn, TODAY)

    # The later run's 7 of 8, not the earlier run's 0 of 10.
    assert day(m, ago(2)).grounding_pass_rate == pytest.approx(7 / 8)
    # A run that resumed at TTS checked nothing: no data, not a perfect day.
    assert day(m, ago(1)).grounding_pass_rate is None
    assert day(m, ago(3)).grounding_pass_rate == 0.0
    assert m.grounding_pass_rate == pytest.approx(7 / 12)


def test_cost_is_the_episode_cost_or_else_what_the_runs_spent(
    conn: Connection, history: History
) -> None:
    m = metrics.collect(conn, TODAY)

    assert day(m, ago(2)).cost_cents == 27  # the episode's, not the runs' 23.2
    assert day(m, ago(1)).cost_cents == 25
    assert day(m, ago(3)).cost_cents == 6  # no episode cost: the run's 5.4, rounded up
    assert day(m, ago(4)).cost_cents is None
    assert m.cost_cents == 58


def test_on_time_means_by_six_in_new_york(conn: Connection, history: History) -> None:
    m = metrics.collect(conn, TODAY)

    assert day(m, ago(2)).publishing == "on time"
    assert day(m, ago(1)).publishing == "late"
    assert day(m, ago(3)).publishing == "missed"
    assert day(m, TODAY).publishing == "not yet"  # today is not a miss yet
    assert (m.on_time, m.due) == (1, 29)


def test_the_seed_fades_with_every_story_thumb_given_by_each_day(
    conn: Connection, history: History
) -> None:
    m = metrics.collect(conn, TODAY)

    # One thumb from before the window, two two days ago, one yesterday.
    assert day(m, ago(29)).rated_to_date == 1
    assert day(m, ago(2)).rated_to_date == 3
    assert day(m, TODAY).rated_to_date == 4
    assert day(m, TODAY).seed_weight == pytest.approx(1 - 4 / 60)
    assert m.crossover is None


def test_app_completes_and_skips_move_the_seed_on_their_day_and_a_thumb_counts_once(
    conn: Connection, history: History
) -> None:
    episode = history.episode(ago(5), [(None, False), (None, False), (None, False), (1, False)])
    a, b, c, d = story_segment_ids(conn, episode)
    when = at(ago(5), 12)
    app_event(conn, a, "complete", when)
    app_event(conn, b, "skip", when)
    app_event(conn, c, "start", when)
    app_event(conn, c, "stop", when)
    app_event(conn, d, "complete", when)  # thumbed too: one signal

    m = metrics.collect(conn, TODAY)

    # Before: 1 old + 0 = 1 by ago(6); the day adds a, b and the thumb on d.
    assert day(m, ago(6)).rated_to_date == 1
    assert day(m, ago(5)).rated_to_date == 4
    assert day(m, TODAY).rated_to_date == 7
    assert day(m, TODAY).seed_weight == pytest.approx(1 - 7 / 60)


def test_a_guests_thumbs_and_events_do_not_move_the_primary_seed(
    conn: Connection, history: History
) -> None:
    guest = create(conn, "guest").id
    episode = conn.execute(
        text(
            "INSERT INTO episodes (episode_date, status, listener_id) "
            "VALUES (:d, 'published', :l) RETURNING id"
        ),
        {"d": ago(4), "l": guest},
    ).scalar_one()
    seg = conn.execute(
        text(
            "INSERT INTO segments (episode_id, story_id, position, script_text, kind) "
            "VALUES (:e, :s, 1, 't', 'story') RETURNING id"
        ),
        {"e": episode, "s": history._story()},
    ).scalar_one()
    conn.execute(
        text("INSERT INTO segment_ratings (segment_id, rating, updated_at) VALUES (:s, 1, :at)"),
        {"s": seg, "at": at(ago(4), 9)},
    )
    seg2 = history.episode(ago(4), [(None, False)])
    app_event(conn, story_segment_ids(conn, seg2)[0], "complete", at(ago(4), 9), listener=guest)

    m = metrics.collect(conn, TODAY)

    assert day(m, TODAY).rated_to_date == 4


def test_the_crossover_is_the_first_day_the_learned_share_leads(
    conn: Connection, new_source: NewSource
) -> None:
    h = History(conn, new_source)
    h.episode(ago(10), [(1, False)] * 20, published_at=at(ago(10), 10))
    h.episode(ago(5), [(1, False)] * 11, published_at=at(ago(5), 10))

    m = metrics.collect(conn, TODAY)

    # 20 thumbs leave two thirds of the seed; 31 leave less than half.
    assert day(m, ago(10)).seed_weight == pytest.approx(2 / 3)
    assert m.crossover == ago(5)


def test_an_empty_database_has_no_rates_only_counts(conn: Connection) -> None:
    m = metrics.collect(conn, TODAY)

    assert len(m.days) == 30
    assert m.rating_rate is None
    assert m.grounding_pass_rate is None
    assert m.by_position == {}
    assert m.exploration == Thumbs() and m.exploration.up_share is None
    assert (m.on_time, m.due) == (0, 29)
    assert m.cost_cents == 0
    assert m.runs == [] and m.arms == []


def test_recent_runs_are_newest_first(conn: Connection, history: History) -> None:
    m = metrics.collect(conn, TODAY)

    assert [(r["episode_date"], r["outcome"]) for r in m.runs] == [
        (ago(1), "published"),
        (ago(2), "published"),
        (ago(2), "script"),
        (ago(3), "script"),
    ]
    assert m.runs[0]["stage_ms"] == {"ingest": 1200, "script": 30_000}


# ── Geometry ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("value", "top"), [(0, 1), (0.3, 0.5), (1, 1), (3, 5), (33, 50), (51, 100), (240, 500)]
)
def test_an_axis_tops_out_at_a_round_number(value: float, top: float) -> None:
    assert metrics.nice_max(value) == pytest.approx(top)


def test_bars_scale_to_the_top_and_a_missing_value_draws_nothing() -> None:
    drawn = metrics.bars([1.0, 0.5, None, 0.0], top=1.0, titles=["a", "b", "c", "d"])

    assert [b.title for b in drawn] == ["a", "b", "c", "d"]
    assert drawn[2].path == "" and drawn[3].path == ""
    full, half = drawn[0].path, drawn[1].path
    assert full.startswith(f"M{drawn[0].x:.1f},{metrics.CHART_HEIGHT}V")
    assert f"{metrics.CHART_HEIGHT / 2:.1f}" in half
    # Bars sit side by side with a surface gap and never overlap.
    assert drawn[1].x - (drawn[0].x + drawn[0].width) == pytest.approx(metrics.BAR_GAP)


def test_a_value_over_the_top_is_clipped_to_the_plot() -> None:
    (bar,) = metrics.bars([5.0], top=1.0, titles=["x"])
    (same,) = metrics.bars([1.0], top=1.0, titles=["x"])
    assert bar.path == same.path


# ── Recording a run ────────────────────────────────────────────────────────


def test_a_run_record_carries_its_timings_usage_and_grounding() -> None:
    result = PipelineResult(episode_date=TODAY, started_from="failed")
    result.stage_ms = {"ingest": 10, "script": 20}
    result.script = ScriptReport(grounding_checked=6, grounding_rejected=2)
    spend = SpendConfig(cents_per_million_tokens=100, cents_per_thousand_characters=1.5)

    record = runs.record(
        result,
        failed_stage=None,
        started_at=at(TODAY, 10),
        finished_at=at(TODAY, 10, 5),
        tokens=40_000,
        characters=6_000,
        spend=spend,
        before_ms={"sessionize": 3, "profile": 4},
    )

    assert record.outcome == "published"
    assert record.started_from == "failed"
    assert list(record.stage_ms) == ["sessionize", "profile", "ingest", "script"]
    assert record.cost_cents == pytest.approx(4 + 9)
    assert (record.grounding_checked, record.grounding_rejected) == (6, 2)


def test_a_failed_run_without_a_script_records_its_stage_and_no_grounding() -> None:
    result = PipelineResult(episode_date=TODAY)
    record = runs.record(
        result,
        failed_stage="spend_cap",
        started_at=at(TODAY, 10),
        finished_at=at(TODAY, 10),
        tokens=0,
        characters=0,
        spend=SpendConfig(),
    )
    assert record.outcome == "spend_cap"
    assert record.grounding_checked is None and record.grounding_rejected is None


def test_a_run_row_that_cannot_be_written_is_logged_not_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    record = runs.record(
        PipelineResult(episode_date=TODAY),
        failed_stage=None,
        started_at=at(TODAY, 10),
        finished_at=at(TODAY, 10),
        tokens=0,
        characters=0,
        spend=SpendConfig(),
    )
    with caplog.at_level(logging.WARNING):
        write_run_best_effort(UNREACHABLE, record)
    assert "pipeline_runs row not written" in caplog.text


def test_a_written_run_reads_back(conn: Connection, new_source: NewSource) -> None:
    run_id = History(conn, new_source).run(TODAY, at(TODAY, 10), cost=1.23456, grounding=(3, 1))

    row = (
        conn.execute(text("SELECT * FROM pipeline_runs WHERE id = :id"), {"id": run_id})
        .mappings()
        .one()
    )
    assert row["episode_date"] == TODAY
    assert row["stage_ms"] == {"ingest": 1200, "script": 30_000}
    assert float(row["cost_cents"]) == pytest.approx(1.2346)
    assert (row["grounding_checked"], row["grounding_rejected"]) == (3, 1)


@pytest.mark.parametrize(
    "column, value",
    [
        ("grounding_rejected", 9),  # more rejected than checked
        ("finished_at", at(TODAY, 9)),  # finished before it started
        ("stage_ms", json.dumps([1, 2])),  # timings are a map
        ("tokens", -1),
    ],
)
def test_the_table_refuses_an_impossible_run(conn: Connection, column: str, value: object) -> None:
    row = {
        "episode_date": TODAY,
        "started_at": at(TODAY, 10),
        "finished_at": at(TODAY, 10, 5),
        "outcome": "published",
        "stage_ms": "{}",
        "tokens": 0,
        "grounding_checked": 3,
        "grounding_rejected": 1,
    } | {column: value}
    with pytest.raises(IntegrityError):
        conn.execute(
            text("""
                INSERT INTO pipeline_runs (episode_date, started_at, finished_at, outcome,
                    stage_ms, tokens, grounding_checked, grounding_rejected)
                VALUES (:episode_date, :started_at, :finished_at, :outcome,
                    CAST(:stage_ms AS jsonb), :tokens, :grounding_checked, :grounding_rejected)
            """),
            row,
        )


# ── The page ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "params", [{}, {"t": ""}, {"t": "wrong"}], ids=["missing", "empty", "wrong"]
)
def test_metrics_without_the_admin_token_is_404_before_any_query(
    tmp_path: Path, params: dict[str, str]
) -> None:
    app = create_app(make_config(tmp_path), engine=UNREACHABLE)
    with TestClient(app) as client:
        response = client.get("/admin/metrics", params=params)
    assert response.status_code == 404
    assert response.json() == client.get("/no-such-page").json()


def test_metrics_renders_every_chart_with_the_token(
    conn: Connection, history: History, tmp_path: Path
) -> None:
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        response = client.get("/admin/metrics", params={"t": ADMIN})

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    page = response.text
    assert "<title>earbrief metrics</title>" in page
    for section in (
        "fetched",
        "rating",
        "position",
        "exploration",
        "grounding",
        "cost",
        "publishing",
        "crossover",
        "arms",
        "runs",
        "daily",
    ):
        assert f'id="{section}"' in page
    assert "60%" in page  # the window's rating rate, 3 of 5
    assert "1 of 29" in page  # on time
    assert "$0.58" in page
    assert f"{ago(2):%b %-d}: 2 devices, 3 fetches" in page
    assert f"{ago(2):%b %-d}: 7 of 8 segments passed" in page
    assert ADMIN not in page


def test_metrics_renders_an_empty_history(conn: Connection, tmp_path: Path) -> None:
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        response = client.get("/admin/metrics", params={"t": ADMIN})

    assert response.status_code == 200
    assert "No runs recorded yet." in response.text
    assert "No published story segments in the window." in response.text
    assert "has not overtaken the seed yet" in response.text
    assert "by the signals so far (story thumbs, and the app" in response.text
    assert "s completes and skips). It fades out over" in response.text
    assert "It fades out over" in response.text and " signals." in response.text
    assert "is learned, by signals" in response.text


# ── App listening (EAR-B29) ────────────────────────────────────────────────


def app_event(
    conn: Connection, segment: int, kind: str, when: dt.datetime, listener: int = 1
) -> None:
    episode = conn.execute(
        text("SELECT episode_id FROM segments WHERE id = :s"), {"s": segment}
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO app_listen_events (listener_id, episode_id, chapter_index, segment_id, kind,
                                           position_ms, client_event_id, occurred_at, received_at)
            VALUES (:l, :e, 1, :s, :k, 0, gen_random_uuid(), :at, :at)
        """),
        {"l": listener, "e": episode, "s": segment, "k": kind, "at": when},
    )


def story_segment_ids(conn: Connection, episode: int) -> list[int]:
    return list(
        conn.execute(
            text(
                "SELECT id FROM segments WHERE episode_id = :e AND kind = 'story' ORDER BY position"
            ),
            {"e": episode},
        ).scalars()
    )


@pytest.fixture
def app_history(conn: Connection, history: History) -> History:
    guest = create(conn, "guest").id
    episode = history.episode(ago(5), [(None, False), (1, False), (None, False)])
    one, two, three = story_segment_ids(conn, episode)
    when = at(ago(5), 12)
    # Position 1: ada completes; guest skips then completes (the latest wins: complete).
    app_event(conn, one, "start", when)
    app_event(conn, one, "complete", when + dt.timedelta(minutes=1))
    app_event(conn, one, "start", when, listener=guest)
    app_event(conn, one, "skip", when + dt.timedelta(minutes=1), listener=guest)
    app_event(conn, one, "complete", when + dt.timedelta(minutes=2), listener=guest)
    # Position 2: ada skips (and thumbed up: thumbs play no part here); guest only starts.
    app_event(conn, two, "start", when)
    app_event(conn, two, "skip", when + dt.timedelta(minutes=1))
    app_event(conn, two, "start", when, listener=guest)
    # Position 3: ada completes without a start: not counted. Guest's start is out of the window.
    app_event(conn, three, "complete", when)
    app_event(conn, three, "start", at(ago(45), 12), listener=guest)
    return history


def test_app_listening_rates_by_position_across_listeners_with_the_latest_event_winning(
    conn: Connection, app_history: History
) -> None:
    m = metrics.collect(conn, TODAY)

    assert m.app_listening == {
        1: metrics.AppListening(started=2, completed=2, skipped=0),
        2: metrics.AppListening(started=2, completed=0, skipped=1),
    }
    assert m.app_listening[2].skip_rate == 0.5  # the start-only pair counts in started
    assert m.app_total == metrics.AppListening(started=4, completed=2, skipped=1)
    assert m.app_total.completion_rate == 0.5


def test_the_app_listening_section_renders_behind_the_admin_token(
    conn: Connection, app_history: History, tmp_path: Path
) -> None:
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        response = client.get("/admin/metrics", params={"t": ADMIN})

    assert response.status_code == 200
    page = response.text
    assert 'id="app-listening"' in page
    assert "App listening (last 30 days)" in page
    assert "<caption>Completion and skip rate by story position</caption>" in page
    assert "All positions" in page
    assert "No app listening has been reported yet." not in page
    assert ADMIN not in page


def test_app_listening_is_404_without_the_token(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path), engine=UNREACHABLE)
    with TestClient(app) as client:
        assert client.get("/admin/metrics").status_code == 404


def test_the_app_listening_empty_state_is_one_sentence(
    conn: Connection, history: History, tmp_path: Path
) -> None:
    assert metrics.collect(conn, TODAY).app_listening == {}
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        page = client.get("/admin/metrics", params={"t": ADMIN}).text

    assert "No app listening has been reported yet." in page
    assert "All positions" not in page


# ── Tester (EAR-B29): rendered numbers, non-story chapters ─────────────────


def test_the_app_listening_rows_render_their_counts_and_rates(
    conn: Connection, app_history: History, tmp_path: Path
) -> None:
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        page = client.get("/admin/metrics", params={"t": ADMIN}).text

    section = page.split('id="app-listening"', 1)[1].split("</section>", 1)[0]

    def cells(label: str) -> str:
        return section.split(f'<th scope="row">{label}</th>', 1)[1].split("</tr>")[0]

    assert cells("1").count('<td class="num">') == 5
    assert '<td class="num">2</td><td class="num">2</td><td class="num">0</td>' in cells("1")
    assert "100%" in cells("1") and "0%" in cells("1")
    assert '<td class="num">2</td><td class="num">0</td><td class="num">1</td>' in cells("2")
    assert "50%" in cells("2")
    total = cells("All positions")
    assert '<td class="num">4</td><td class="num">2</td><td class="num">1</td>' in total
    assert '<td class="num">50%</td><td class="num">25%</td>' in total


def test_app_listening_ignores_non_story_chapters(conn: Connection, history: History) -> None:
    episode = history.episode(ago(7), [(None, False)])
    opening = conn.execute(
        text("SELECT id FROM segments WHERE episode_id = :e AND kind = 'open'"), {"e": episode}
    ).scalar_one()
    when = at(ago(7), 12)
    app_event(conn, opening, "start", when)
    app_event(conn, opening, "complete", when + dt.timedelta(minutes=1))

    assert metrics.collect(conn, TODAY).app_listening == {}


# ── Seed versus learned counts signals (EAR-B29b, tester) ──────────────────


def test_a_thumbed_segment_counts_once_on_its_thumbs_day_not_its_events(
    conn: Connection, history: History
) -> None:
    episode = history.episode(ago(8), [(1, False)], rated_at=at(ago(5), 20))
    (seg,) = story_segment_ids(conn, episode)
    app_event(conn, seg, "skip", at(ago(8), 12))

    m = metrics.collect(conn, TODAY)

    assert day(m, ago(8)).rated_to_date == 1  # the event is not a signal: the thumb wins
    assert day(m, ago(6)).rated_to_date == 1
    assert day(m, ago(5)).rated_to_date == 2
    assert day(m, TODAY).rated_to_date == 5


def test_many_app_events_on_one_segment_are_one_signal_on_the_latest_events_day(
    conn: Connection, history: History
) -> None:
    episode = history.episode(ago(8), [(None, False)])
    (seg,) = story_segment_ids(conn, episode)
    app_event(conn, seg, "complete", at(ago(6), 12))
    app_event(conn, seg, "skip", at(ago(6), 13))
    app_event(conn, seg, "complete", at(ago(4), 9))

    m = metrics.collect(conn, TODAY)

    assert day(m, ago(5)).rated_to_date == 1
    assert day(m, ago(4)).rated_to_date == 2
    assert day(m, TODAY).rated_to_date == 5
    assert day(m, TODAY).seed_weight == pytest.approx(1 - 5 / 60)


def test_an_event_counts_on_the_utc_date_of_its_occurred_at(
    conn: Connection, history: History
) -> None:
    episode = history.episode(ago(8), [(None, False)])
    (seg,) = story_segment_ids(conn, episode)
    new_york_evening = dt.datetime.combine(
        ago(5), dt.time(23, 30), tzinfo=dt.timezone(dt.timedelta(hours=-5))
    )
    app_event(conn, seg, "complete", new_york_evening)  # 04:30 UTC the next day

    m = metrics.collect(conn, TODAY)

    assert day(m, ago(5)).rated_to_date == 1
    assert day(m, ago(4)).rated_to_date == 2


def test_app_events_on_open_and_other_non_story_segments_count_nothing(
    conn: Connection, history: History
) -> None:
    episode = history.episode(ago(8), [(None, False)])
    opening = conn.execute(
        text("SELECT id FROM segments WHERE episode_id = :e AND kind = 'open'"), {"e": episode}
    ).scalar_one()
    app_event(conn, opening, "complete", at(ago(8), 12))
    app_event(conn, opening, "skip", at(ago(7), 12))

    assert day(metrics.collect(conn, TODAY), TODAY).rated_to_date == 4


def test_a_guests_events_on_their_own_episode_do_not_move_the_primary_seed(
    conn: Connection, history: History
) -> None:
    guest = create(conn, "guest2").id
    episode = conn.execute(
        text(
            "INSERT INTO episodes (episode_date, status, listener_id) "
            "VALUES (:d, 'published', :l) RETURNING id"
        ),
        {"d": ago(4), "l": guest},
    ).scalar_one()
    segs = [
        conn.execute(
            text(
                "INSERT INTO segments (episode_id, story_id, position, script_text, kind) "
                "VALUES (:e, :s, :p, 't', 'story') RETURNING id"
            ),
            {"e": episode, "s": history._story(), "p": p},
        ).scalar_one()
        for p in (1, 2)
    ]
    app_event(conn, segs[0], "complete", at(ago(4), 9), listener=guest)
    app_event(conn, segs[1], "skip", at(ago(4), 9), listener=guest)

    m = metrics.collect(conn, TODAY)

    assert day(m, ago(4)).rated_to_date == 1
    assert day(m, TODAY).rated_to_date == 4
    assert day(m, TODAY).seed_weight == pytest.approx(1 - 4 / 60)


def test_the_seed_chart_caption_and_label_name_signals_and_the_fade(
    conn: Connection, tmp_path: Path
) -> None:
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        page = client.get("/admin/metrics", params={"t": ADMIN}).text

    section = page.split('id="crossover"', 1)[1].split("</section>", 1)[0]
    assert "by the signals so far (story thumbs, and the app" in section
    assert "completes and skips). It fades out over 60 signals." in section
    assert "thumbs given" not in section and "over 60 thumbs" not in section
    assert (
        'aria-label="Line chart of how much of the profile is the setup seed and how much'
        ' is learned, by signals"'
    ) in section

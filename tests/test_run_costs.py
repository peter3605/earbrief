"""The run-cost aggregation (EAR-47): hand-built rows, no database, never the snapshot."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

import eval.run_costs as rc

D1, D2 = dt.date(2026, 12, 1), dt.date(2026, 12, 2)


def row(
    listener: int = 1,
    day: dt.date = D1,
    stages: dict[str, int] | None = None,
    cost: float = 10.0,
    total: int | None = 1000,
    outcome: str = "published",
) -> rc.RunRow:
    return rc.RunRow(
        listener_id=listener,
        episode_date=day,
        outcome=outcome,
        total_ms=total,
        stage_ms=stages if stages is not None else {"ingest": 100, "script": 50},
        tokens=1000,
        tts_characters=500,
        cost_cents=cost,
    )


def test_median_p90_and_max() -> None:
    s = rc.spread([10, 20, 30, 40, 100])
    assert s is not None
    assert (s.n, s.median, s.max) == (5, 30, 100)
    assert s.p90 == pytest.approx(76.0)  # 40 + (100 - 40) * 0.6
    assert rc.spread([]) is None


def test_shared_and_per_listener_stages_are_separated() -> None:
    agg = rc.aggregate(
        [
            row(stages={"ingest": 100, "normalize": 400, "cluster": 10, "script": 30, "tts": 20}),
            row(listener=2, stages={"script": 50, "tts": 40, "publish": 10}),
        ]
    )
    assert agg.shared_ms is not None and agg.listener_ms is not None
    assert (agg.shared_ms.n, agg.shared_ms.max) == (1, 510)  # only the run that built them
    assert agg.listener_ms.max == 100 and agg.listener_ms.n == 2
    assert (agg.built_shared, agg.reused_shared) == (1, 1)
    assert agg.stage_ms["script"].n == 2 and "rank" not in agg.stage_ms


def test_a_day_with_two_listeners_is_counted_as_such() -> None:
    agg = rc.aggregate([row(1, D1), row(2, D1), row(1, D2), row(1, D2, outcome="script")])
    assert agg.days == 2 and agg.runs == 4
    assert agg.days_with_two_listeners == 1
    assert agg.listeners_per_day is not None and agg.listeners_per_day.max == 2
    assert agg.runs_per_day is not None and agg.runs_per_day.max == 2
    assert agg.outcomes == {"published": 3, "script": 1}


def test_the_report_has_aggregates_and_names_what_cannot_be_separated() -> None:
    out = rc.render(rc.aggregate([row(7, D1), row(7, D2)]))
    assert "Days covered: 2" in out and "days with two or more: 0" in out
    assert "cannot be told apart" in out
    assert "| ingest (shared) |" in out and "| script (per listener) |" in out
    assert "2026-12" not in out  # no dates, and listener 7's id is not printed
    assert "7," not in out.split("Distinct")[0]
    assert rc.render(rc.aggregate([])).startswith("No pipeline_runs")


def test_the_snapshot_url_guard_is_the_shared_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_engine(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("an engine was created")

    import eval.cluster_threshold as ct

    assert rc.snapshot_connection is ct.snapshot_connection
    monkeypatch.setattr(ct, "create_engine", no_engine)
    url = "postgresql+psycopg://u:secret@localhost:5433/earbrief"
    assert rc.main(["--snapshot-url", url]) == 2
    assert "secret" not in capsys.readouterr().err


def test_a_snapshot_url_is_required_with_no_environment_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@localhost:5433/earbrief_snapshot")
    with pytest.raises(SystemExit) as exc:
        rc.main([])
    assert exc.value.code == 2


# ── Added by the tester (EAR-47) ───────────────────────────────────────────


def test_shared_ms_and_p90_ignore_runs_that_reused_the_shared_stories() -> None:
    built = [
        row(day=dt.date(2026, 12, d), stages={"normalize": d * 100, "script": 10})
        for d in range(1, 11)
    ]
    reused = [row(listener=2, day=dt.date(2026, 12, d), stages={"script": 20}) for d in range(1, 4)]
    agg = rc.aggregate(built + reused)
    assert agg.shared_ms is not None and agg.shared_ms.n == 10
    assert agg.shared_ms.median == 550 and agg.shared_ms.p90 == pytest.approx(910.0)
    assert agg.days_with_two_listeners == 3
    assert agg.cost_reused_shared is not None and agg.reused_shared == 3


def test_the_report_does_not_say_no_run_reused_when_some_did() -> None:
    """With a second listener the report must not claim every run built the shared stories."""
    out = rc.render(
        rc.aggregate(
            [
                row(1, D1, stages={"ingest": 1, "script": 1}, cost=20),
                row(2, D1, stages={"script": 1}, cost=5),
            ]
        )
    )
    assert "runs that reused them: 1" in out
    assert "no run reused another's" not in out


def test_main_prints_aggregates_only_from_the_loaded_rows(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from contextlib import contextmanager

    rows = [
        {
            "listener_id": 4242,
            "episode_date": day,
            "outcome": "published",
            "stage_ms": {"ingest": 3000, "normalize": 600000, "cluster": 5000, "script": 25000},
            "tokens": 110000 + i,
            "tts_characters": 6000,
            "cost_cents": 19.5,
            "total_ms": 700000,
        }
        for i, day in enumerate([dt.date(2026, 11, 30), D1, D2])
    ]

    class Result:
        def mappings(self) -> list[dict[str, Any]]:
            return rows

    class Conn:
        def execute(self, q: Any) -> Result:
            assert "INSERT" not in str(q).upper() and "UPDATE" not in str(q).upper()
            return Result()

    seen: list[str] = []

    @contextmanager
    def fake(url: str):  # type: ignore[no-untyped-def]
        seen.append(url)
        yield Conn()

    monkeypatch.setattr(rc, "snapshot_connection", fake)
    url = "postgresql+psycopg://u:p@localhost:5433/x_snapshot"
    assert rc.main(["--snapshot-url", url]) == 0
    out = capsys.readouterr().out
    assert seen == [url]
    assert "Days covered: 3; runs: 3 (3 published)" in out
    assert "| normalize (shared) | 3 | 600.0 |" in out
    assert "4242" not in out and "2026" not in out


def test_a_run_with_no_stage_times_is_not_counted_as_reusing_the_shared_stories() -> None:
    agg = rc.aggregate([row(stages={"ingest": 10, "script": 5}), row(day=D2, stages={})])
    assert (agg.built_shared, agg.reused_shared, agg.no_stages) == (1, 0, 1)
    assert agg.cost_reused_shared is None
    assert agg.listener_ms is not None and agg.listener_ms.n == 1
    out = rc.render(agg)
    assert "recorded no stage times" in out
    assert "no run reused another's" in out


def test_a_run_with_no_finished_at_is_left_out_of_run_times() -> None:
    agg = rc.aggregate([row(total=1000), row(day=D2, total=None)])
    assert agg.unfinished == 1
    assert agg.total_ms is not None and agg.total_ms.n == 1 and agg.total_ms.max == 1000
    assert "no finish time" in rc.render(agg)


def test_load_rows_keeps_a_null_finish_and_null_stages_apart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Round 2 (tester): NULLs from the database reach aggregate() as unfinished / no stages."""
    from contextlib import contextmanager

    found = [
        {
            "listener_id": 1,
            "episode_date": D1,
            "outcome": "published",
            "stage_ms": {"ingest": 10, "script": 5},
            "tokens": 1,
            "tts_characters": 1,
            "cost_cents": 1.0,
            "total_ms": 900,
        },
        {
            "listener_id": 2,
            "episode_date": D1,
            "outcome": "failed",
            "stage_ms": None,
            "tokens": None,
            "tts_characters": None,
            "cost_cents": None,
            "total_ms": None,
        },
    ]

    class Result:
        def mappings(self) -> list[dict[str, Any]]:
            return found

    class Conn:
        def execute(self, q: Any) -> Result:
            return Result()

    @contextmanager
    def fake(url: str):  # type: ignore[no-untyped-def]
        yield Conn()

    monkeypatch.setattr(rc, "snapshot_connection", fake)
    agg = rc.aggregate(rc.load_rows("postgresql+psycopg://u:p@localhost:5433/x_snapshot"))
    assert (agg.unfinished, agg.no_stages, agg.reused_shared, agg.built_shared) == (1, 1, 0, 1)
    assert agg.total_ms is not None and agg.total_ms.n == 1 and agg.total_ms.max == 900

"""Helpers for ``test_run_crash`` and ``test_run_crash_more`` (EAR-B38). No tests here."""

from __future__ import annotations

import datetime as dt
from collections.abc import Awaitable, Callable

import pytest
from sqlalchemy import Engine, text

from earbrief import run as run_command
from earbrief.worker import PipelineResult, pipeline
from test_run_concurrency import episode_rows
from test_script import DAY

MARKER = "zebra-script-text-https://secret.invalid/ear-b38"

Before = Callable[[tuple[object, ...], dict[str, object]], Awaitable[None]]


def before_run(monkeypatch: pytest.MonkeyPatch, hook: Before) -> None:
    """Await ``hook`` with each listener's ``run_pipeline`` arguments, then run it."""
    inner = run_command.run_pipeline

    async def wrapped(*args: object, **kwargs: object) -> PipelineResult:
        await hook(args, kwargs)
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "run_pipeline", wrapped)


def running_listener(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The listener whose run started last: right for sequential runs and for the primary."""
    current: list[int] = []

    async def note(_args: tuple[object, ...], kwargs: dict[str, object]) -> None:
        current[:] = [kwargs["listener_id"]]  # type: ignore[list-item]

    before_run(monkeypatch, note)
    return current


def count_calls(monkeypatch: pytest.MonkeyPatch, *names: str) -> dict[str, int]:
    """Count the calls of these stage functions of the pipeline."""
    calls = dict.fromkeys(names, 0)

    def counted(name: str, real: Callable[..., object]) -> Callable[..., object]:
        def call(*args: object, **kwargs: object) -> object:
            calls[name] += 1
            return real(*args, **kwargs)

        return call

    for name in names:
        monkeypatch.setattr(pipeline, name, counted(name, getattr(pipeline, name)))
    return calls


def stories_built_at(engine: Engine, day: dt.date = DAY) -> dt.datetime | None:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT stories_built_at FROM morning_runs WHERE episode_date = :d"), {"d": day}
        ).scalar_one()


def last_line(capsys: pytest.CaptureFixture[str]) -> str:
    return capsys.readouterr().err.strip().splitlines()[-1]


def published(engine: Engine, day: dt.date = DAY) -> list[int]:
    return sorted(
        i for i, (status, _) in episode_rows(engine, day).items() if status == "published"
    )


def crash_first_call(monkeypatch: pytest.MonkeyPatch, name: str, *, after: bool = False) -> None:
    """The pipeline's ``name`` raises the first time (``after`` having done its work)."""
    real = getattr(pipeline, name)
    calls: list[int] = []

    if name == "ingest":

        async def ingest(*args: object, **kwargs: object) -> object:
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError(MARKER)
            return await real(*args, **kwargs)

        monkeypatch.setattr(pipeline, name, ingest)
        return

    def call(*args: object, **kwargs: object) -> object:
        calls.append(1)
        if len(calls) == 1:
            if after:
                real(*args, **kwargs)
            raise RuntimeError(MARKER)
        return real(*args, **kwargs)

    monkeypatch.setattr(pipeline, name, call)

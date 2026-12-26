"""Audio cleanup: what the morning run removes from ``AUDIO_DIR`` (EAR-65).

- **Selection** — a listener's episode files beyond the feed's latest 50 are
  chosen, per listener, and every episode a feed lists is kept; unpublished
  episodes, files with no row, odd names and ``cache/`` are never chosen.
- **Segments** — directories of episodes dated before the run's date minus
  seven days, published or not; the boundary day is kept.
- **Removal** — only the selected paths go, and a second run removes nothing.
- **The setting** — unset deletes nothing; set deletes.
- **Best effort** — a failing cleanup is one logged line and changes neither the
  run's exit code nor any episode.
- **The feed** — each listener's ``/feed.xml`` lists the same episodes after.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import feedparser
import pytest
from sqlalchemy import Connection, Engine, text

from earbrief import audio_cleanup, feed_tokens
from earbrief import run as run_command
from earbrief.audio_cleanup import SEGMENT_KEEP_DAYS, remove, select
from earbrief.listeners import create
from earbrief.llm import OfflineLLMClient
from earbrief.tts import FakeTTSClient
from earbrief.web.app import FEED_LIMIT, WebConfig
from earbrief.worker import PipelineResult
from test_web import DAY, TOKEN, client_for, published

pytestmark = pytest.mark.anyio


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return WebConfig(feed_token=TOKEN, public_base_url="https://x.test", audio_dir=tmp_path)


class ConnEngine:
    """An engine whose connections are the test's rolled-back one."""

    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    @contextmanager
    def connect(self) -> Iterator[Connection]:
        yield self.conn

    # The step opens its own transaction (``engine.begin()``); here it is the test's.
    begin = connect


def episode(conn: Connection, day: dt.date, *, listener: int = 1, status: str = "scripted") -> int:
    return conn.execute(
        text("""
            INSERT INTO episodes (listener_id, episode_date, status)
            VALUES (:l, :d, :s) RETURNING id
        """),
        {"l": listener, "d": day, "s": status},
    ).scalar_one()


def segment_dir(root: Path, episode_id: int) -> Path:
    path = root / "segments" / str(episode_id)
    path.mkdir(parents=True)
    (path / "0.mp3").write_bytes(b"seg")
    return path


def two_listeners(conn: Connection, config: WebConfig) -> tuple[list[int], list[int], int]:
    """Listener 1: 52 published episodes; listener 2: 3. Newest first."""
    guest = create(conn, "guest").id
    one = [published(conn, config, DAY - dt.timedelta(days=n)) for n in range(FEED_LIMIT + 2)]
    two = [
        published(
            conn,
            config,
            DAY - dt.timedelta(days=n),
            episode_id=episode(conn, DAY - dt.timedelta(days=n), listener=guest),
        )
        for n in range(3)
    ]
    return one, two, guest


def names(paths: list[Path]) -> set[str]:
    return {p.name for p in paths}


def test_only_the_episodes_beyond_a_listeners_latest_fifty_are_selected(
    conn: Connection, config: WebConfig
) -> None:
    one, two, _ = two_listeners(conn, config)

    selection = select(conn, config.audio_dir, DAY)

    assert names(selection.episode_files) == {f"{one[-1]}.mp3", f"{one[-2]}.mp3"}
    for kept in [*one[:FEED_LIMIT], *two]:
        assert config.audio_dir / "episodes" / f"{kept}.mp3" not in selection.episode_files


def test_unpublished_unknown_oddly_named_and_cached_files_are_never_selected(
    conn: Connection, config: WebConfig
) -> None:
    for n in range(FEED_LIMIT):
        published(conn, config, DAY - dt.timedelta(days=n))
    unpublished = published(conn, config, DAY - dt.timedelta(days=90), status="rendered")
    root = config.audio_dir
    (root / "episodes" / "999999.mp3").write_bytes(b"no row")
    (root / "episodes" / "notes.mp3").write_bytes(b"odd")
    (root / "episodes" / ".5.mp3.partial").write_bytes(b"temp")
    (root / "cache").mkdir()
    (root / "cache" / "abc.mp3").write_bytes(b"cached")
    (root / "segments" / "other").mkdir(parents=True)
    (root / "segments" / "999999").mkdir()

    selection = select(conn, root, DAY)

    assert selection.episode_files == []
    assert selection.segment_dirs == []
    assert (root / "episodes" / f"{unpublished}.mp3").exists()


def test_segment_directories_older_than_seven_days_go_whatever_their_status(
    conn: Connection, tmp_path: Path
) -> None:
    keep_days = SEGMENT_KEEP_DAYS
    cutoff = DAY - dt.timedelta(days=keep_days)
    just_old = episode(conn, cutoff - dt.timedelta(days=1), status="published")
    unpublished_old = episode(conn, cutoff - dt.timedelta(days=5), status="scripted")
    rendered_old = episode(conn, cutoff - dt.timedelta(days=9), status="rendered")
    boundary = episode(conn, cutoff)
    recent = episode(conn, DAY)
    dirs = {
        i: segment_dir(tmp_path, i)
        for i in (just_old, unpublished_old, rendered_old, boundary, recent)
    }

    selection = select(conn, tmp_path, DAY)

    # A rendered episode resumes at publish, which needs its segment files.
    assert set(selection.segment_dirs) == {dirs[just_old], dirs[unpublished_old]}


def test_removal_takes_the_selected_files_only_and_a_second_run_takes_nothing(
    conn: Connection, config: WebConfig
) -> None:
    one, _, _ = two_listeners(conn, config)
    old = episode(conn, DAY - dt.timedelta(days=60))
    segment_dir(config.audio_dir, old)
    (config.audio_dir / "cache").mkdir()
    (config.audio_dir / "cache" / "k.mp3").write_bytes(b"cached")
    before = {p for p in config.audio_dir.rglob("*")}

    first = remove(select(conn, config.audio_dir, DAY))

    after = {p for p in config.audio_dir.rglob("*")}
    gone = before - after
    # The 52nd and 51st published episodes' files, and the old segment directory with its file.
    assert gone == {
        config.audio_dir / "episodes" / f"{one[-1]}.mp3",
        config.audio_dir / "episodes" / f"{one[-2]}.mp3",
        config.audio_dir / "segments" / str(old),
        config.audio_dir / "segments" / str(old) / "0.mp3",
    }
    assert after <= before
    assert (first.episode_files, first.segment_dirs) == (2, 1)
    assert first.bytes_freed > 0

    again = select(conn, config.audio_dir, DAY)
    assert again.episode_files == [] and again.segment_dirs == []
    second = remove(again)
    assert second == audio_cleanup.Removed()
    assert {p for p in config.audio_dir.rglob("*")} == after


def test_with_the_setting_unset_nothing_is_deleted_and_set_it_is(
    conn: Connection, config: WebConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    one, _, _ = two_listeners(conn, config)
    oldest = config.audio_dir / "episodes" / f"{one[-1]}.mp3"
    engine = ConnEngine(conn)

    monkeypatch.delenv("AUDIO_CLEANUP", raising=False)
    run_command.audio_cleanup_best_effort(engine, config.audio_dir, DAY)  # type: ignore[arg-type]
    assert oldest.exists()

    monkeypatch.setenv("AUDIO_CLEANUP", "1")
    run_command.audio_cleanup_best_effort(engine, config.audio_dir, DAY)  # type: ignore[arg-type]
    assert not oldest.exists()


@pytest.mark.parametrize("value", ["", "0", "no", "off"])
def test_other_values_leave_it_off(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("AUDIO_CLEANUP", value)
    assert not audio_cleanup.enabled()


@pytest.mark.parametrize("value", ["1", "true", "TRUE"])
def test_one_and_true_turn_it_on(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("AUDIO_CLEANUP", value)
    assert audio_cleanup.enabled()


def test_the_summary_is_one_line(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="earbrief.audio_cleanup"):
        audio_cleanup.log_summary(audio_cleanup.Removed(2, 1, 4096))

    (record,) = caplog.records
    assert "\n" not in record.getMessage()
    assert "2 episode files" in record.getMessage() and "4096 bytes" in record.getMessage()


async def test_a_cleanup_that_raises_changes_neither_the_exit_code_nor_an_episode(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def done(*_: object, **kwargs: object) -> PipelineResult:
        return PipelineResult(episode_date=DAY)

    def boom(*_: object, **__: object) -> None:
        raise RuntimeError("disk on fire")

    ready = run_command.Preflight(OfflineLLMClient({}), FakeTTSClient(), [])
    monkeypatch.setenv("AUDIO_CLEANUP", "1")
    monkeypatch.setenv("AUDIO_DIR", str(tmp_path))  # the cache step runs for real (EAR-B40)
    monkeypatch.setattr(run_command, "preflight", lambda: ready)
    monkeypatch.setattr(run_command, "run_pipeline", done)
    monkeypatch.setattr(run_command, "sessionize_best_effort", lambda _e: None)
    monkeypatch.setattr(run_command, "profile_update_best_effort", lambda _e: None)
    monkeypatch.setattr(run_command, "write_run_best_effort", lambda _e, _r: None)
    monkeypatch.setattr(audio_cleanup, "select", boom)
    with engine.connect() as c:
        before = c.execute(text("SELECT id, status FROM episodes ORDER BY id")).all()

    with caplog.at_level(logging.WARNING, logger="earbrief.run"):
        assert await run_command._main(DAY) == 0

    lines = [r.getMessage() for r in caplog.records if "audio cleanup" in r.getMessage()]
    assert len(lines) == 1 and "disk on fire" in lines[0] and "\n" not in lines[0]
    with engine.connect() as c:
        assert c.execute(text("SELECT id, status FROM episodes ORDER BY id")).all() == before


def test_every_feed_lists_the_same_episodes_after_cleanup(
    conn: Connection, config: WebConfig
) -> None:
    _, two, guest = two_listeners(conn, config)
    guest_token = feed_tokens.rotate(conn, None, dt.datetime.now(dt.UTC), listener_id=guest).token
    client = client_for(conn, config)

    def listed(token: str) -> list[str]:
        response = client.get("/feed.xml", params={"t": token})
        assert response.status_code == 200
        return [e.id for e in feedparser.parse(response.content).entries]

    before = (listed(TOKEN), listed(guest_token))
    assert len(before[0]) == FEED_LIMIT and len(before[1]) == len(two)

    removed = remove(select(conn, config.audio_dir, DAY))

    assert removed.episode_files == 2
    assert (listed(TOKEN), listed(guest_token)) == before


# ── Added by the tester: the run's own wiring, on a rolled-back connection ──


class _NoCommit:
    """The test's connection, with ``commit`` a no-op so the rollback still holds."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        pass

    def __getattr__(self, name: str) -> object:
        return getattr(self._conn, name)


class _TestEngine:
    """What ``run._main`` gets from ``create_engine``: the test's connection, never committed."""

    def __init__(self, conn: Connection) -> None:
        self.conn = _NoCommit(conn)

    @contextmanager
    def connect(self) -> Iterator[object]:
        yield self.conn

    begin = connect

    def dispose(self) -> None:
        pass


def _patch_run(
    monkeypatch: pytest.MonkeyPatch, conn: Connection, audio_dir: Path, failing: str | None = None
) -> None:
    """``_main`` with every listener's pipeline stubbed: published, or failing for ``failing``."""
    from earbrief.worker.pipeline import PipelineError

    async def pipeline(*_: object, **kwargs: object) -> PipelineResult:
        result = PipelineResult(episode_date=DAY)
        if failing is not None and kwargs.get("listener_id") != 1:
            raise PipelineError(failing, result, RuntimeError("stub failure"))
        return result

    ready = run_command.Preflight(OfflineLLMClient({}), FakeTTSClient(), [])
    monkeypatch.setenv("AUDIO_DIR", str(audio_dir))
    monkeypatch.setattr(run_command, "create_engine", lambda *_a, **_k: _TestEngine(conn))
    monkeypatch.setattr(run_command, "preflight", lambda: ready)
    monkeypatch.setattr(run_command, "run_pipeline", pipeline)
    monkeypatch.setattr(run_command, "sessionize_best_effort", lambda _e: None)
    monkeypatch.setattr(run_command, "profile_update_best_effort", lambda _e: None)
    monkeypatch.setattr(run_command, "write_run_best_effort", lambda _e, _r: None)


def _snapshot(conn: Connection, root: Path) -> tuple[set[Path], list[tuple[int, str]]]:
    rows = conn.execute(text("SELECT id, status FROM episodes ORDER BY id")).all()
    return {p for p in root.rglob("*")}, [tuple(r) for r in rows]


async def test_the_morning_run_deletes_nothing_unset_and_cleans_once_when_set(
    conn: Connection, config: WebConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    one, two, _ = two_listeners(conn, config)
    old = episode(conn, DAY - dt.timedelta(days=FEED_LIMIT + 10), status="scripted")
    segment_dir(config.audio_dir, old)
    _patch_run(monkeypatch, conn, config.audio_dir)
    files, rows = _snapshot(conn, config.audio_dir)

    monkeypatch.delenv("AUDIO_CLEANUP", raising=False)
    assert await run_command._main(DAY) == 0
    assert _snapshot(conn, config.audio_dir) == (files, rows)

    monkeypatch.setenv("AUDIO_CLEANUP", "true")
    assert await run_command._main(DAY) == 0
    after, after_rows = _snapshot(conn, config.audio_dir)
    assert after_rows == rows
    assert files - after == {
        config.audio_dir / "episodes" / f"{one[-1]}.mp3",
        config.audio_dir / "episodes" / f"{one[-2]}.mp3",
        config.audio_dir / "segments" / str(old),
        config.audio_dir / "segments" / str(old) / "0.mp3",
    }
    for kept in [*one[:FEED_LIMIT], *two]:
        assert (config.audio_dir / "episodes" / f"{kept}.mp3").is_file()

    # EI-6: the same date again removes nothing more.
    assert await run_command._main(DAY) == 0
    assert _snapshot(conn, config.audio_dir) == (after, rows)


async def test_a_raising_cleanup_keeps_a_failed_runs_exit_code_and_every_episode(
    conn: Connection,
    config: WebConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    two_listeners(conn, config)
    _patch_run(monkeypatch, conn, config.audio_dir, failing="tts")

    monkeypatch.delenv("AUDIO_CLEANUP", raising=False)
    without = await run_command._main(DAY)
    assert without == 1
    files, rows = _snapshot(conn, config.audio_dir)

    def boom(*_: object) -> None:
        raise OSError("read-only file system")

    monkeypatch.setenv("AUDIO_CLEANUP", "1")
    monkeypatch.setattr(audio_cleanup, "remove", boom)
    with caplog.at_level(logging.WARNING, logger="earbrief.run"):
        assert await run_command._main(DAY) == without

    lines = [r.getMessage() for r in caplog.records if "audio cleanup" in r.getMessage()]
    assert len(lines) == 1 and "read-only file system" in lines[0]
    assert _snapshot(conn, config.audio_dir) == (files, rows)


def test_segment_directories_of_every_listener_are_selected(
    conn: Connection, config: WebConfig
) -> None:
    guest = create(conn, "guest").id
    old = DAY - dt.timedelta(days=SEGMENT_KEEP_DAYS + 3)
    mine = segment_dir(config.audio_dir, episode(conn, old))
    theirs = segment_dir(config.audio_dir, episode(conn, old, listener=guest))

    assert set(select(conn, config.audio_dir, DAY).segment_dirs) == {mine, theirs}


def test_symlinks_and_a_segment_path_that_is_a_file_are_never_selected(
    conn: Connection, config: WebConfig, tmp_path_factory: pytest.TempPathFactory
) -> None:
    ids = [published(conn, config, DAY - dt.timedelta(days=n)) for n in range(FEED_LIMIT + 2)]
    outside = tmp_path_factory.mktemp("outside")
    target = outside / "precious.mp3"
    target.write_bytes(b"not ours")
    linked = config.audio_dir / "episodes" / f"{ids[-1]}.mp3"
    linked.unlink()
    linked.symlink_to(target)
    old = DAY - dt.timedelta(days=FEED_LIMIT + 10)
    as_file = config.audio_dir / "segments" / str(episode(conn, old))
    as_file.parent.mkdir(parents=True, exist_ok=True)
    as_file.write_bytes(b"x")
    as_link = config.audio_dir / "segments" / str(episode(conn, old - dt.timedelta(days=1)))
    as_link.symlink_to(outside, target_is_directory=True)

    selection = select(conn, config.audio_dir, DAY)
    remove(selection)

    assert names(selection.episode_files) == {f"{ids[-2]}.mp3"}
    assert selection.segment_dirs == []
    assert target.read_bytes() == b"not ours"
    assert as_file.is_file()


def test_a_path_that_cannot_be_removed_is_counted_and_the_rest_still_go(
    conn: Connection, config: WebConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    one, _, _ = two_listeners(conn, config)
    stuck = config.audio_dir / "episodes" / f"{one[-1]}.mp3"
    other = config.audio_dir / "episodes" / f"{one[-2]}.mp3"
    old = episode(conn, DAY - dt.timedelta(days=60))
    segments = segment_dir(config.audio_dir, old)
    real = Path.unlink

    def unlink(self: Path, *args: object, **kwargs: object) -> None:
        if self == stuck:
            raise PermissionError("read-only")
        real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "unlink", unlink)

    removed = remove(select(conn, config.audio_dir, DAY))

    assert removed.failed == 1
    assert (removed.episode_files, removed.segment_dirs) == (1, 1)
    assert removed.bytes_freed == other_size(other, segments)
    assert stuck.exists() and not other.exists() and not segments.exists()


def other_size(other: Path, segments: Path) -> int:
    # Both are gone by now; their sizes are the fixtures' (see published(), segment_dir()).
    return len(b"ID3" + bytes(range(256)) * 40) + len(b"seg")


def test_an_import_error_in_the_cleanup_is_logged_and_not_raised(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    import builtins
    import sys

    monkeypatch.delitem(sys.modules, "earbrief.audio_cleanup", raising=False)
    real_import = builtins.__import__

    def fail(name: str, *args: object, **kwargs: object) -> object:
        if name == "earbrief" and args[2:3] == (("audio_cleanup",),):
            raise ImportError("web code is broken")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", fail)
    with caplog.at_level(logging.WARNING, logger="earbrief.run"):
        run_command.audio_cleanup_best_effort(None, tmp_path, DAY)  # type: ignore[arg-type]

    (record,) = [r for r in caplog.records if "audio cleanup" in r.getMessage()]
    assert "web code is broken" in record.getMessage()


# ── Added by the tester, round 2 ────────────────────────────────────────────


def test_a_locked_episodes_table_makes_the_cleanup_give_up_not_wait(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A migration holding ``episodes`` cannot hold the worker open: the lock timeout ends it."""
    import time

    monkeypatch.setenv("AUDIO_CLEANUP", "1")
    locker = engine.connect()
    tx = locker.begin()
    try:
        locker.execute(text("LOCK TABLE episodes IN ACCESS EXCLUSIVE MODE"))
        started = time.monotonic()
        with caplog.at_level(logging.WARNING, logger="earbrief.run"):
            run_command.audio_cleanup_best_effort(engine, tmp_path, DAY)
        waited = time.monotonic() - started
    finally:
        tx.rollback()
        locker.close()

    assert waited < 30
    lines = [r.getMessage() for r in caplog.records if "audio cleanup skipped" in r.getMessage()]
    assert len(lines) == 1 and "lock timeout" in lines[0]


async def test_the_morning_run_keeps_an_old_rendered_episodes_segments(
    conn: Connection, config: WebConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rendered episode resumes at publish, which reads its segment files (EI-6)."""
    old = DAY - dt.timedelta(days=SEGMENT_KEEP_DAYS + 30)
    rendered = segment_dir(config.audio_dir, episode(conn, old, status="rendered"))
    scripted = segment_dir(config.audio_dir, episode(conn, old - dt.timedelta(days=1)))
    _patch_run(monkeypatch, conn, config.audio_dir)
    monkeypatch.setenv("AUDIO_CLEANUP", "1")

    assert await run_command._main(DAY) == 0

    assert (rendered / "0.mp3").read_bytes() == b"seg"
    assert not scripted.exists()

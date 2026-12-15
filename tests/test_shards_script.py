"""scripts/test.sh's step order, run against stub tools (EAR-69 tester).

docker, uv, node, ffmpeg and ffprobe are replaced by shell stubs on PATH that only log their
arguments, so these tests never touch Docker or the loop database. The stub ``uv`` answers
``alembic heads`` and ``alembic current`` from environment variables, which is how the
"run shard 1 first" stop is exercised without moving the shared database off its head.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import shards

ROOT = Path(__file__).resolve().parent.parent
TEST_SH = ROOT / "scripts" / "test.sh"

_LOGGING_STUB = '#!/bin/sh\necho "{name} $*" >> "$STUB_LOG"\n'
_DOCKER_STUB = """#!/bin/sh
echo "docker $*" >> "$STUB_LOG"
case "$*" in *psql*) echo 1 ;; esac
exit 0
"""
_UV_STUB = """#!/bin/sh
echo "uv $*" >> "$STUB_LOG"
case "$*" in
  "run alembic heads") echo "$STUB_HEAD (head)" ;;
  "run alembic current") [ -n "$STUB_CURRENT" ] && echo "$STUB_CURRENT (head)" ;;
esac
exit 0
"""


def _run(
    tmp_path: Path, *args: str, current: str = "aaa111"
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stubs = {
        "docker": _DOCKER_STUB,
        "uv": _UV_STUB,
        "node": _LOGGING_STUB.format(name="node"),
        "ffmpeg": _LOGGING_STUB.format(name="ffmpeg"),
        "ffprobe": _LOGGING_STUB.format(name="ffprobe"),
    }
    for name, body in stubs.items():
        p = bin_dir / name
        p.write_text(body)
        p.chmod(0o755)
    log = tmp_path / "calls.log"
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"RECORD_DURATIONS", "EARBRIEF_DURATIONS_OUT", "FRESH_DB"}
    }
    env.update(
        PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
        STUB_LOG=str(log),
        STUB_HEAD="aaa111",
        STUB_CURRENT=current,
    )
    r = subprocess.run(
        [str(TEST_SH), *args], cwd=ROOT, env=env, capture_output=True, text=True, check=False
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return r, calls


def _steps(calls: list[str]) -> list[str]:
    """The checks that ran, in order, without the docker and alembic-query plumbing."""
    out = []
    for c in calls:
        if c.startswith(("docker ", "uv run alembic heads", "uv run alembic current")):
            continue
        out.append(c)
    return out


def test_bad_shard_never_calls_docker_or_uv(tmp_path: Path) -> None:
    for spec in ["0/5", "6/5", "x/5", "1/0", "01/5"]:
        r, calls = _run(tmp_path, "--shard", spec)
        assert r.returncode == 2, spec
        assert calls == [], spec
    r, calls = _run(tmp_path, "--shard")
    assert r.returncode == 2
    assert calls == []


def test_shard_2_stops_when_database_is_behind_head(tmp_path: Path) -> None:
    r, calls = _run(tmp_path, "--shard", "2/5", current="000old")
    assert r.returncode == 2
    assert (
        "scripts/test.sh: the loop database is not at the migration head; run shard 1 first"
        in r.stderr
    )
    assert "== all checks passed" not in r.stdout
    assert _steps(calls) == []


def test_shard_2_stops_when_database_has_no_revision(tmp_path: Path) -> None:
    r, calls = _run(tmp_path, "--shard", "3/5", current="")
    assert r.returncode == 2
    assert "run shard 1 first" in r.stderr
    assert _steps(calls) == []


def test_shard_2_at_head_runs_only_its_files(tmp_path: Path) -> None:
    r, calls = _run(tmp_path, "--shard", "2/5", "-x")
    assert r.returncode == 0, r.stderr
    files = shards.shard_files(2, 5)
    assert _steps(calls) == [f"uv run pytest {' '.join(files)} -x"]
    assert f"== pytest (shard 2/5, {len(files)} files)" in r.stdout
    assert r.stdout.rstrip().splitlines()[-1] == "== all checks passed"


def test_shard_1_runs_lint_format_migrations_files_and_worker(tmp_path: Path) -> None:
    r, calls = _run(tmp_path, "--shard", "1/5", current="000old")
    assert r.returncode == 0, r.stderr
    files = shards.shard_files(1, 5)
    assert _steps(calls) == [
        "uv run ruff check .",
        "uv run ruff format --check .",
        "uv run alembic upgrade head",
        f"uv run pytest {' '.join(files)}",
        "node --test",
    ]
    assert r.stdout.rstrip().splitlines()[-1] == "== all checks passed"


def test_empty_shard_passes_without_pytest(tmp_path: Path) -> None:
    m = len(shards.test_files()) + 5
    r, calls = _run(tmp_path, "--shard", f"{m}/{m}")
    assert r.returncode == 0, r.stderr
    assert _steps(calls) == []
    assert "has no files" in r.stdout
    assert r.stdout.rstrip().splitlines()[-1] == "== all checks passed"


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            [],
            [
                "uv run ruff check .",
                "uv run ruff format --check .",
                "uv run alembic upgrade head",
                "uv run pytest",
                "node --test",
            ],
        ),
        (
            ["tests/test_rank.py", "-k", "follow_up"],
            [
                "uv run ruff check .",
                "uv run ruff format --check .",
                "uv run alembic upgrade head",
                "uv run pytest tests/test_rank.py -k follow_up",
            ],
        ),
    ],
)
def test_unsharded_paths_unchanged(tmp_path: Path, args: list[str], expected: list[str]) -> None:
    r, calls = _run(tmp_path, *args)
    assert r.returncode == 0, r.stderr
    assert _steps(calls) == expected
    assert r.stdout.rstrip().splitlines()[-1] == "== all checks passed"


def test_shard_parsing_runs_after_env_scrub(tmp_path: Path) -> None:
    """EI-3 (review round 1): the provider-key unset and CI=1 come before the --shard check.

    A stub python3 on PATH records the env it was started with; shards.py is the first thing
    the --shard block runs, so it must already see CI=1 and no provider key.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    py = bin_dir / "python3"
    py.write_text(
        '#!/bin/sh\necho "CI=${CI:-} KEY=${LLM_API_KEY:-} TTS=${TTS_API_KEY:-}" > "$STUB_LOG"\n'
        "exit 2\n"
    )
    py.chmod(0o755)
    log = tmp_path / "env.log"
    env = {k: v for k, v in os.environ.items() if k != "CI"}
    env.update(
        PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
        STUB_LOG=str(log),
        LLM_API_KEY="leaked-llm",
        TTS_API_KEY="leaked-tts",
    )
    r = subprocess.run(
        [str(TEST_SH), "--shard", "1/5"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 2
    assert log.read_text().strip() == "CI=1 KEY= TTS="


def test_out_of_range_spec_keeps_its_message() -> None:
    with pytest.raises(ValueError, match="out of range"):
        shards.parse("9/4")
    with pytest.raises(ValueError, match="expected N/M with integers"):
        shards.parse("01/5")

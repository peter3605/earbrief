"""The test shards (EAR-69, decision 0021): the split is complete, disjoint and deterministic."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import shards

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def collected_files() -> set[str]:
    """Files pytest collects tests from.

    ``-m ''`` overrides the default ``-m 'not script_regression'`` so a file holding only
    script-regression tests is still in the comparison. addopts already carries ``-q``, which
    prints one node id per line.
    """
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-m", "", "tests/"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    return {line.split("::")[0] for line in out.splitlines() if "::" in line}


@pytest.mark.parametrize("m", [*range(1, 9), shards.DEFAULT_SHARDS])
def test_shards_cover_every_collected_file_exactly_once(m: int, collected_files: set[str]) -> None:
    files = shards.test_files()
    split = shards.assign(files, shards.load_weights(shards.DURATIONS, files), m)
    flat = [f for s in split for f in s]
    assert len(flat) == len(set(flat))
    assert set(flat) == collected_files


def test_assign_is_deterministic_and_balanced() -> None:
    weights = {"a": 5.0, "b": 4.0, "c": 3.0, "d": 3.0, "e": 1.0}
    files = sorted(weights)
    first = shards.assign(files, weights, 2)
    assert first == shards.assign(list(reversed(files)), weights, 2)
    assert first == [["a", "d"], ["b", "c", "e"]]
    assert [sum(weights[f] for f in s) for s in first] == [8.0, 8.0]


def test_assign_breaks_ties_by_path() -> None:
    assert shards.assign(["b", "a", "c"], {"a": 1.0, "b": 1.0, "c": 1.0}, 2) == [["a", "c"], ["b"]]


def test_assign_with_more_shards_than_files() -> None:
    assert shards.assign(["a", "b"], {"a": 2.0, "b": 1.0}, 4) == [["a"], ["b"], [], []]
    with pytest.raises(ValueError):
        shards.assign(["a"], {"a": 1.0}, 0)


def test_load_weights_missing_file_uses_size(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("x" * 10)
    w = shards.load_weights(tmp_path / "nope.json", ["tests/test_a.py"], root=tmp_path)
    assert w == {"tests/test_a.py": 10.0}


def test_load_weights_unrecorded_file_uses_median_seconds_per_byte(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    for name, size in [("test_a.py", 10), ("test_b.py", 100), ("test_c.py", 50)]:
        (tmp_path / "tests" / name).write_text("x" * size)
    durations = tmp_path / "durations.json"
    durations.write_text(json.dumps({"tests/test_a.py": 20.0, "tests/test_b.py": 100.0}))
    files = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]
    w = shards.load_weights(durations, files, root=tmp_path)
    # Rates are 2.0 and 1.0 s/byte; the median is 1.5, so the 50-byte file weighs 75 s.
    assert w == {"tests/test_a.py": 20.0, "tests/test_b.py": 100.0, "tests/test_c.py": 75.0}


def test_load_weights_unreadable_json_falls_back_to_size(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("x" * 7)
    bad = tmp_path / "durations.json"
    bad.write_text("{not json")
    assert shards.load_weights(bad, ["tests/test_a.py"], root=tmp_path) == {"tests/test_a.py": 7.0}


@pytest.mark.parametrize(
    "spec",
    ["0/4", "5/4", "1/0", "a/b", "3", "1/2/3", "-1/4", "", "01/5", "+1/5", " 1/5", "1_0/20"],
)
def test_cli_rejects_bad_spec(spec: str) -> None:
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "shards.py"), spec],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 2
    assert r.stderr


def test_cli_prints_a_shard() -> None:
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "shards.py"), "1/1"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert r.stdout.split() == shards.test_files()


def test_test_sh_bad_shard_exits_2_before_docker() -> None:
    r = subprocess.run(
        [str(ROOT / "scripts" / "test.sh"), "--shard", "9/4"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 2
    assert "out of range" in r.stderr

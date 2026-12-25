"""Split the test files into shards balanced by recorded durations (EAR-69, decision 0021).

    python scripts/shards.py N/M     print shard N of M, one test file per line

The unit is a test file, so module- and session-scoped fixtures behave as in a full run.
Stdlib only: tests import it, and scripts/test.sh runs it before anything else is installed.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

# The smallest M for which every shard's recorded total is at most 240 s, 2.5x headroom under the
# 10-minute cap (decision 0021, EAR-69b). Shard 1's total includes SHARD1_EXTRA_S.
DEFAULT_SHARDS = 12
# Seconds for shard 1's extra steps (ruff, the format check, alembic upgrade, the Worker tests):
# about 7 s measured outside pytest on 2026-12-06, rounded up to the next 10 s.
SHARD1_EXTRA_S = 10.0

ROOT = Path(__file__).resolve().parent.parent
DURATIONS = ROOT / "tests" / "durations.json"
_SKIP_DIRS = {"fixtures", "__pycache__"}


def test_files(root: Path = ROOT) -> list[str]:
    """Every ``tests/test_*.py`` under ``root``, repo-relative and sorted."""
    tests = Path(root) / "tests"
    found = [
        p.relative_to(root).as_posix()
        for p in tests.rglob("test_*.py")
        if not _SKIP_DIRS.intersection(p.relative_to(tests).parts)
    ]
    return sorted(found)


# Not a test, whatever pytest's name matching thinks of it when this module is imported.
test_files.__test__ = False  # type: ignore[attr-defined]


def load_weights(path: Path, files: list[str], root: Path = ROOT) -> dict[str, float]:
    """Seconds per file. Files with no recording are sized: bytes times the median s/byte."""
    recorded: dict[str, float] = {}
    try:
        data = json.loads(Path(path).read_text())
        if isinstance(data, dict):
            recorded = {
                k: float(v)
                for k, v in data.items()
                if isinstance(v, int | float) and not isinstance(v, bool)
            }
    except (OSError, ValueError):
        recorded = {}

    def size(f: str) -> int:
        try:
            return (Path(root) / f).stat().st_size
        except OSError:
            return 0

    rates = [recorded[f] / size(f) for f in files if f in recorded and size(f) > 0]
    per_byte = statistics.median(rates) if rates else 1.0
    return {f: recorded[f] if f in recorded else size(f) * per_byte for f in files}


def assign(
    files: list[str], weights: dict[str, float], m: int, *, head_start: float = 0.0
) -> list[list[str]]:
    """Greedy longest-first onto the lightest shard; ties broken by path. Deterministic.

    Shard 1 starts at ``head_start`` seconds, for the steps it runs besides pytest.
    """
    if m < 1:
        raise ValueError("m must be at least 1")
    shards: list[list[str]] = [[] for _ in range(m)]
    totals = [0.0] * m
    totals[0] = head_start
    for f in sorted(files, key=lambda f: (-weights.get(f, 0.0), f)):
        i = min(range(m), key=lambda i: (totals[i], i))
        shards[i].append(f)
        totals[i] += weights.get(f, 0.0)
    return [sorted(s) for s in shards]


def shard_files(n: int, m: int) -> list[str]:
    files = test_files()
    return assign(files, load_weights(DURATIONS, files), m, head_start=SHARD1_EXTRA_S)[n - 1]


def parse(spec: str) -> tuple[int, int]:
    if not re.fullmatch(r"[1-9][0-9]*/[1-9][0-9]*", spec):
        raise ValueError(f"expected N/M with integers, got {spec!r}")
    n_s, m_s = spec.split("/")
    n, m = int(n_s), int(m_s)
    if m < 1 or n < 1 or n > m:
        raise ValueError(f"shard {spec!r} is out of range: need 1 <= N <= M")
    return n, m


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python scripts/shards.py N/M", file=sys.stderr)
        return 2
    try:
        n, m = parse(argv[0])
    except ValueError as exc:
        print(f"scripts/shards.py: {exc}", file=sys.stderr)
        return 2
    for f in shard_files(n, m):
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

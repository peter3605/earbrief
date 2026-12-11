"""Shellcheck over the repo's shell scripts (EAR-B36).

Covers:
- Every scripts/*.sh and box/deploy-box.sh linted, one case each, found by glob.
- The collection includes the known scripts, and a script with a finding fails the helper.
- Missing shellcheck fails under CI and skips otherwise.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def collect_scripts(root: Path) -> list[Path]:
    """Return scripts/*.sh and box/deploy-box.sh under root, sorted."""
    found = sorted((root / "scripts").glob("*.sh"))
    deploy = root / "box" / "deploy-box.sh"
    if deploy.exists():
        found.append(deploy)
    return found


def _shellcheck() -> str:
    tool = shutil.which("shellcheck")
    if tool is None:
        if os.environ.get("CI"):
            pytest.fail("CI must lint the shell scripts; shellcheck is missing")
        pytest.skip("shellcheck is not installed")
    return tool


def lint(script: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    tool = _shellcheck()
    return subprocess.run(
        [tool, str(script.relative_to(cwd)) if script.is_relative_to(cwd) else str(script)],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )


@pytest.mark.parametrize(
    "script", collect_scripts(ROOT), ids=lambda p: p.relative_to(ROOT).as_posix()
)
def test_script_passes_shellcheck(script: Path) -> None:
    result = lint(script, ROOT)
    assert result.returncode == 0, result.stdout + result.stderr


def test_collection_includes_known_scripts() -> None:
    rel = {p.relative_to(ROOT).as_posix() for p in collect_scripts(ROOT)}
    assert {
        "scripts/test.sh",
        "scripts/record-replies.sh",
        "scripts/ios-test.sh",
        "box/deploy-box.sh",
    } <= rel


def test_new_script_is_collected_and_finding_fails(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    bad = tmp_path / "scripts" / "new.sh"
    bad.write_text("#!/usr/bin/env bash\nrm $1\n")
    assert collect_scripts(tmp_path) == [bad]
    result = lint(bad, tmp_path)
    assert result.returncode != 0
    assert "SC2086" in result.stdout


def test_missing_shellcheck_fails_in_ci(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.setenv("CI", "1")
    with pytest.raises(pytest.fail.Exception):
        lint(tmp_path / "x.sh", tmp_path)


def test_missing_shellcheck_skips_locally(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.delenv("CI", raising=False)
    with pytest.raises(pytest.skip.Exception):
        lint(tmp_path / "x.sh", tmp_path)


def test_collection_takes_only_the_scoped_scripts(tmp_path: Path) -> None:
    # Tester (EAR-B36): only scripts/*.sh and box/deploy-box.sh, nothing else in scope.
    (tmp_path / "scripts" / "sub").mkdir(parents=True)
    (tmp_path / "box").mkdir()
    for name in ("scripts/b.sh", "scripts/a.sh", "box/deploy-box.sh"):
        (tmp_path / name).write_text("#!/usr/bin/env bash\necho ok\n")
    for name in ("scripts/shards.py", "scripts/sub/nested.sh", "box/other.sh"):
        (tmp_path / name).write_text("x\n")
    assert collect_scripts(tmp_path) == [
        tmp_path / "scripts" / "a.sh",
        tmp_path / "scripts" / "b.sh",
        tmp_path / "box" / "deploy-box.sh",
    ]
    for script in collect_scripts(tmp_path):
        assert lint(script, tmp_path).returncode == 0

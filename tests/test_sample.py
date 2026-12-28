"""Installing the demo page's sample episode: chapters in, every other tag out.

Needs ffmpeg and ffprobe: skips locally without them, fails in CI.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from earbrief.publish import audio_offset
from earbrief.web import sample as samples


@pytest.fixture(autouse=True)
def ffmpeg() -> None:
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        if os.environ.get("CI"):
            pytest.fail(f"CI must test real audio; missing {missing}")
        pytest.skip(f"needs {' and '.join(missing)}. Run: brew install ffmpeg")


PRIVATE = "Peter's Tuesday briefing"


@pytest.fixture
def episode(tmp_path: Path) -> Path:
    """A published-style episode: CBR, chapters, and tags that must not travel."""
    meta = tmp_path / "meta.txt"
    meta.write_text(
        ";FFMETADATA1\n"
        f"title={PRIVATE}\n"
        "comment=listener 1\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=1500\ntitle=Open\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=1500\nEND=3000\ntitle=Rates \\= held\\; again\n"
    )
    path = tmp_path / "in.mp3"
    args = [
        "ffmpeg", "-nostdin", "-v", "error", "-y",
        "-f", "lavfi", "-t", "3", "-i", "sine=frequency=440:sample_rate=44100",
        "-f", "ffmetadata", "-i", str(meta),
        "-map", "0:a", "-map_metadata", "1", "-map_chapters", "1",
        "-c:a", "libmp3lame", "-b:a", "128k", "-write_xing", "0",
        "-id3v2_version", "3", str(path),
    ]  # fmt: skip
    subprocess.run(args, check=True)
    return path


def test_install_keeps_the_chapters_and_the_audio(episode: Path, tmp_path: Path) -> None:
    out = tmp_path / "sample"

    sample = samples.install(episode, out)

    assert [(c.start_s, c.title) for c in sample.chapters] == [
        (0.0, "Open"),
        (1.5, "Rates = held; again"),
    ]
    assert sample.chapters[1].timestamp == "0:01"
    assert sample.duration == "0:03"
    assert not sample.placeholder
    assert sample.audio_path == "/static/sample/episode.mp3"
    original, copy = episode.read_bytes(), (out / samples.AUDIO_NAME).read_bytes()
    assert copy[audio_offset(copy) :] == original[audio_offset(original) :]
    assert json.loads((out / samples.META_NAME).read_text())["chapters"][1]["start_s"] == 1.5
    assert sorted(p.name for p in out.iterdir()) == ["episode.json", "episode.mp3"]


def test_install_drops_every_tag_but_the_chapters(episode: Path, tmp_path: Path) -> None:
    out = tmp_path / "sample"

    samples.install(episode, out)

    copy = (out / samples.AUDIO_NAME).read_bytes()
    assert PRIVATE.encode() not in copy
    assert b"listener 1" not in copy
    assert b"Lavf" not in copy  # no encoder tag either
    args = ["ffprobe", "-v", "error", "-of", "json", "-show_entries", "format_tags:stream_tags"]
    probed = json.loads(
        subprocess.run(
            [*args, str(out / samples.AUDIO_NAME)], check=True, capture_output=True
        ).stdout
    )
    assert probed["format"].get("tags", {}) == {}


def test_install_writes_no_section_or_short_title_and_says_to_add_them(
    episode: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install = samples.install
    out = tmp_path / "sample"
    monkeypatch.setattr(samples, "install", lambda source, **kw: install(source, out, **kw))

    assert samples.main(["install", str(episode)]) == 0

    for chapter in json.loads((out / samples.META_NAME).read_text())["chapters"]:
        assert sorted(chapter) == ["start_s", "title"]
    assert 'add each story\'s "section" and "short_title" to episode.json by hand' in (
        capsys.readouterr().out
    )


def test_placeholder_is_recorded_for_the_page(episode: Path, tmp_path: Path) -> None:
    assert samples.install(episode, tmp_path / "s", placeholder=True).placeholder


def test_no_sample_installed_loads_as_none(tmp_path: Path) -> None:
    assert samples.load(tmp_path) is None


def test_the_checked_in_sample_loads() -> None:
    sample = samples.load()

    assert sample is not None
    assert sample.chapters
    assert (samples.SAMPLE_DIR / samples.AUDIO_NAME).stat().st_size > 0


@pytest.fixture
def three_chapters(tmp_path: Path) -> Path:
    """Open, a local segment that must not travel, then a story."""
    meta = tmp_path / "meta3.txt"
    meta.write_text(
        ";FFMETADATA1\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=1000\ntitle=Open\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=1000\nEND=3000\ntitle=Traffic and weather\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=3000\nEND=5000\ntitle=Story\n"
    )
    path = tmp_path / "in3.mp3"
    args = [
        "ffmpeg", "-nostdin", "-v", "error", "-y",
        "-f", "lavfi", "-t", "5", "-i", "sine=frequency=440:sample_rate=44100",
        "-f", "ffmetadata", "-i", str(meta),
        "-map", "0:a", "-map_metadata", "1", "-map_chapters", "1",
        "-c:a", "libmp3lame", "-b:a", "128k", "-write_xing", "0",
        "-id3v2_version", "3", str(path),
    ]  # fmt: skip
    subprocess.run(args, check=True)
    return path


def test_drop_chapter_cuts_its_audio_and_moves_the_rest_up(
    three_chapters: Path, tmp_path: Path
) -> None:
    out = tmp_path / "sample"

    sample = samples.install(three_chapters, out, drop={"Traffic and weather"})

    assert [c.title for c in sample.chapters] == ["Open", "Story"]
    assert sample.chapters[0].start_s == 0.0
    assert sample.chapters[1].start_s == pytest.approx(1.0, abs=0.03)
    assert sample.duration_s == pytest.approx(3.0, abs=0.06)
    copy = (out / samples.AUDIO_NAME).read_bytes()
    assert b"Traffic" not in copy
    assert sorted(p.name for p in out.iterdir()) == ["episode.json", "episode.mp3"]


def test_drop_chapter_refuses_a_title_that_is_not_there(
    three_chapters: Path, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="Weather"):
        samples.install(three_chapters, tmp_path / "s", drop={"Weather"})

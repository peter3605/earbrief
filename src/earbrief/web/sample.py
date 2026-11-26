"""The public demo page's sample episode: install one, and load it for the page.

The demo page (``GET /``) plays a checked-in episode from
``web/static/sample/``. It is a copy of a real published episode, but only its
audio and its chapters: the copy must not carry anything that says who listens
to earbrief or what they listen to (EAR-32). So this command

- copies the audio stream as-is (no re-encode),
- **drops every tag** but the chapters: title, comment, artist, cover art and
  anything else publish or a later edit put in the ID3 tag,
- keeps the ``CTOC``/``CHAP`` chapters, and writes them again to
  ``episode.json``, which is what the page lists under the player.

What is *spoken* cannot be stripped: listen to an episode before installing it.
A whole segment can be cut, though: ``--drop-chapter TITLE`` (repeatable) removes
that chapter's audio and moves the later chapters up. The local traffic and
weather segment says where the listener lives, so drop it.

    uv run python -m earbrief.web.sample install var/audio/episodes/<id>.mp3 \
        --drop-chapter "Traffic and weather"

The cut is a stream copy at MP3 frame boundaries, so every kept segment's audio
is unchanged; only the joins move, by at most a frame (about 26 ms).

``--placeholder`` marks the copy as a stand-in, and the page says so.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

#: Served at ``/static``; the sample lives in ``sample/`` under it.
STATIC_DIR = Path(__file__).parent / "static"
SAMPLE_DIR = STATIC_DIR / "sample"
AUDIO_NAME = "episode.mp3"
META_NAME = "episode.json"


@dataclass(frozen=True)
class Chapter:
    start_s: float
    title: str

    @property
    def timestamp(self) -> str:
        minutes, seconds = divmod(int(self.start_s), 60)
        return f"{minutes}:{seconds:02d}"


@dataclass(frozen=True)
class Sample:
    #: Path under ``/static`` the page's player points at.
    audio_path: str
    duration_s: float
    chapters: tuple[Chapter, ...]
    placeholder: bool

    @property
    def duration(self) -> str:
        minutes, seconds = divmod(round(self.duration_s), 60)
        return f"{minutes}:{seconds:02d}"


def load(sample_dir: Path = SAMPLE_DIR) -> Sample | None:
    """The installed sample, or ``None`` when there is none to play."""
    meta = sample_dir / META_NAME
    if not (meta.is_file() and (sample_dir / AUDIO_NAME).is_file()):
        return None
    data = json.loads(meta.read_text())
    return Sample(
        audio_path=f"/static/{sample_dir.name}/{AUDIO_NAME}",
        duration_s=float(data["duration_s"]),
        chapters=tuple(Chapter(float(c["start_s"]), str(c["title"])) for c in data["chapters"]),
        placeholder=bool(data.get("placeholder", False)),
    )


def _probe(path: Path) -> dict:
    args = [
        "ffprobe", "-v", "error", "-of", "json",
        "-show_chapters", "-show_entries", "format=duration", str(path),
    ]  # fmt: skip
    return json.loads(subprocess.run(args, check=True, capture_output=True).stdout)


def _ffmeta_escape(value: str) -> str:
    for char in ("\\", "=", ";", "#", "\n"):
        value = value.replace(char, "\\" + char)
    return value


def _ffmetadata(chapters: list[dict]) -> str:
    """An ffmetadata document with these probed chapters and no global tags."""
    lines = [";FFMETADATA1"]
    for chapter in chapters:
        lines += [
            "[CHAPTER]",
            f"TIMEBASE={chapter['time_base']}",
            f"START={chapter['start']}",
            f"END={chapter['end']}",
        ]
        if title := chapter.get("tags", {}).get("title"):
            lines.append(f"title={_ffmeta_escape(title)}")
    return "\n".join(lines) + "\n"


def _seconds(chapter: dict, key: str) -> float:
    num, den = (int(part) for part in chapter["time_base"].split("/"))
    return int(chapter[key]) * num / den


def _cut(source: Path, chapters: list[dict], drop: Collection[str], workdir: Path) -> list[dict]:
    """Write ``workdir/cut.mp3``: ``source`` without the ``drop`` chapters.

    Returns the kept chapters, retimed (time base 1/1000) to the cut audio.
    """
    titles = [c.get("tags", {}).get("title", "") for c in chapters]
    if missing := sorted(set(drop) - set(titles)):
        raise ValueError(f"no chapter titled {missing}; chapters are {titles}")
    # Contiguous runs of kept chapters, as (start_s, end_s) source ranges.
    ranges: list[list[float]] = []
    kept: list[tuple[str, float, float]] = []
    for chapter, title in zip(chapters, titles, strict=True):
        if title in drop:
            continue
        start, end = _seconds(chapter, "start"), _seconds(chapter, "end")
        if ranges and abs(ranges[-1][1] - start) < 1e-6:
            ranges[-1][1] = end
        else:
            ranges.append([start, end])
        kept.append((title, start, end))
    listing = workdir / "cut.txt"
    quoted = str(source.resolve()).replace("'", "'\\''")
    listing.write_text(
        "ffconcat version 1.0\n"
        + "".join(f"file '{quoted}'\ninpoint {a}\noutpoint {b}\n" for a, b in ranges)
    )
    args = [
        "ffmpeg", "-nostdin", "-v", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-map", "0:a:0", "-c", "copy", "-map_metadata", "-1", "-map_chapters", "-1",
        "-write_xing", "0", str(workdir / "cut.mp3"),
    ]  # fmt: skip
    subprocess.run(args, check=True)
    # Shift each kept chapter back by the dropped audio before it.
    retimed, removed, previous_end = [], 0.0, 0.0
    for title, start, end in kept:
        removed += start - previous_end
        previous_end = end
        retimed.append(
            {
                "time_base": "1/1000",
                "start": round((start - removed) * 1000),
                "end": round((end - removed) * 1000),
                "tags": {"title": title},
            }
        )
    return retimed


def install(
    source: Path,
    sample_dir: Path = SAMPLE_DIR,
    *,
    placeholder: bool = False,
    drop: Collection[str] = (),
) -> Sample:
    """Copy ``source`` in as the sample, chapters only, and write its JSON.

    ``drop`` names chapters (by exact title) whose audio is cut out first.
    """
    sample_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        chapters = _probe(source).get("chapters", [])
        if drop:
            chapters = _cut(source, chapters, drop, Path(work))
            source = Path(work) / "cut.mp3"
        return _install(source, chapters, sample_dir, placeholder=placeholder)


def _install(source: Path, chapters: list[dict], sample_dir: Path, *, placeholder: bool) -> Sample:
    audio = sample_dir / AUDIO_NAME
    # The metadata comes from a file holding the source's chapters and nothing
    # else, so no global or stream tag can ride along. (-map_metadata -1 alone
    # also drops the chapter titles.)
    chapters_only = sample_dir / ".chapters.ffmeta"
    chapters_only.write_text(_ffmetadata(chapters))
    args = [
        "ffmpeg", "-nostdin", "-v", "error", "-y",
        "-i", str(source), "-f", "ffmetadata", "-i", str(chapters_only),
        "-map", "0:a:0", "-c", "copy",
        "-map_metadata", "1", "-map_metadata:s:a", "-1", "-map_chapters", "1",
        # No encoder tag either: nothing in the tag but the chapters. No Xing
        # frame: the audio stays byte for byte what publish wrote.
        "-fflags", "+bitexact", "-flags:a", "+bitexact",
        "-id3v2_version", "3", "-write_id3v1", "0", "-write_xing", "0",
        str(audio),
    ]  # fmt: skip
    try:
        subprocess.run(args, check=True)
    finally:
        chapters_only.unlink(missing_ok=True)
    probed = _probe(audio)
    chapters = [
        {
            "start_s": round(float(c["start_time"]), 3),
            "title": c.get("tags", {}).get("title", f"Chapter {n}"),
        }
        for n, c in enumerate(probed.get("chapters", []), start=1)
    ]
    meta = {
        "duration_s": round(float(probed["format"]["duration"]), 3),
        "chapters": chapters,
        "placeholder": placeholder,
    }
    (sample_dir / META_NAME).write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")
    sample = load(sample_dir)
    assert sample is not None
    return sample


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m earbrief.web.sample")
    commands = parser.add_subparsers(dest="command", required=True)
    install_cmd = commands.add_parser("install", help="install an episode MP3 as the demo sample")
    install_cmd.add_argument("source", type=Path)
    install_cmd.add_argument("--placeholder", action="store_true", help="mark it a stand-in")
    install_cmd.add_argument(
        "--drop-chapter",
        action="append",
        default=[],
        metavar="TITLE",
        help="cut this chapter's audio out (exact title; repeatable)",
    )
    args = parser.parse_args(argv)

    sample = install(args.source, placeholder=args.placeholder, drop=args.drop_chapter)
    print(f"installed {sample.duration} with {len(sample.chapters)} chapters:")
    for chapter in sample.chapters:
        print(f"  {chapter.timestamp}  {chapter.title}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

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

The home page (EAR-B43, ``docs/specs/home-page.md``) also shows each story's
section and a short headline. ``install`` writes neither: add ``section`` (a key
from ``config/sections.yaml``'s ``display``) and ``short_title`` to each story in
``episode.json`` by hand. A story without them shows as a neutral row under its
full title.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import subprocess
import sys
import tempfile
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from earbrief import sections

log = logging.getLogger(__name__)

#: Served at ``/static``; the sample lives in ``sample/`` under it.
STATIC_DIR = Path(__file__).parent / "static"
SAMPLE_DIR = STATIC_DIR / "sample"
AUDIO_NAME = "episode.mp3"
META_NAME = "episode.json"


#: The chapter titles ``publish`` gives segments that are not news stories.
NOT_STORIES = ("Open", "Sign-off", "Traffic and weather")
#: The home page's row heights, in seconds of story: the CSS has one class per step.
HEIGHT_STEP, HEIGHT_MIN, HEIGHT_MAX = 5, 30, 150


def _minutes_seconds(value: float) -> str:
    minutes, seconds = divmod(int(value), 60)
    return f"{minutes}:{seconds:02d}"


@dataclass(frozen=True)
class Chapter:
    start_s: float
    title: str
    #: Hand-written in ``episode.json``; ``None`` when missing or not one we know.
    section: sections.SectionTag | None = None
    short_title: str | None = None
    #: To the next chapter's start, or for the last one to the end of the audio.
    length_s: float = 0.0

    @property
    def timestamp(self) -> str:
        return _minutes_seconds(self.start_s)

    @property
    def length(self) -> str:
        return _minutes_seconds(round(self.length_s))

    @property
    def end_s(self) -> float:
        return round(self.start_s + self.length_s, 3)

    @property
    def height_step(self) -> int:
        """The length to the nearest step, clamped: the row's height class."""
        nearest = HEIGHT_STEP * round(self.length_s / HEIGHT_STEP)
        return min(max(nearest, HEIGHT_MIN), HEIGHT_MAX)


@dataclass(frozen=True)
class Sample:
    #: Path under ``/static`` the page's player points at.
    audio_path: str
    duration_s: float
    chapters: tuple[Chapter, ...]
    placeholder: bool

    @property
    def duration(self) -> str:
        return _minutes_seconds(round(self.duration_s))

    @property
    def duration_words(self) -> str:
        minutes, seconds = divmod(round(self.duration_s), 60)
        parts = [(minutes, "minute"), (seconds, "second")]
        said = [f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in parts if n]
        return " ".join(said) or "0 seconds"

    @property
    def stories(self) -> tuple[Chapter, ...]:
        """The chapters that are news stories, in playing order."""
        return tuple(c for c in self.chapters if c.title not in NOT_STORIES)


def _section(key: object) -> sections.SectionTag | None:
    """The section ``key`` names, or ``None``: a bad value or file is never an error (EI-11)."""
    if not isinstance(key, str):
        return None
    try:
        known = sections.load().display.values()
    except Exception:  # an unreadable or malformed sections file, whatever the parser raises
        log.warning("sections file unreadable: the sample shows no sections", exc_info=True)
        return None
    return next((tag for tag in known if tag.key == key), None)


def _short_title(value: object) -> str | None:
    return (value.strip() or None) if isinstance(value, str) else None


def _finite(value: object) -> float:
    """``value`` as a finite number: NaN and infinity parse, then fail as the page renders."""
    number = float(value)  # type: ignore[arg-type]
    if not math.isfinite(number):
        raise ValueError(f"not a finite number of seconds: {number}")
    return number


def _title(value: object) -> str:
    """A chapter's title. Anything but text would be printed as it is ("None")."""
    if not isinstance(value, str):
        raise TypeError(f"a chapter title is not text: {value!r}")
    return value


def _chapters(entries: list[dict], duration_s: float) -> tuple[Chapter, ...]:
    starts = [_finite(c["start_s"]) for c in entries]
    ends = [*starts[1:], duration_s]
    return tuple(
        Chapter(
            start,
            _title(c["title"]),
            section=_section(c.get("section")),
            short_title=_short_title(c.get("short_title")),
            length_s=round(max(end - start, 0.0), 3),
        )
        for c, start, end in zip(entries, starts, ends, strict=False)
    )


def load(sample_dir: Path = SAMPLE_DIR) -> Sample | None:
    """The installed sample, or ``None`` when there is none to play."""
    meta = sample_dir / META_NAME
    if not (meta.is_file() and (sample_dir / AUDIO_NAME).is_file()):
        return None
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        duration_s = _finite(data["duration_s"])
        return Sample(
            audio_path=f"/static/{sample_dir.name}/{AUDIO_NAME}",
            duration_s=duration_s,
            chapters=_chapters(data["chapters"], duration_s),
            placeholder=bool(data.get("placeholder", False)),
        )
    except (OSError, ValueError, OverflowError, KeyError, TypeError, AttributeError):
        log.warning("unreadable demo sample %s: the page shows none", meta, exc_info=True)
        return None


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
    print(f'add each story\'s "section" and "short_title" to {META_NAME} by hand')
    return 0


if __name__ == "__main__":
    sys.exit(main())

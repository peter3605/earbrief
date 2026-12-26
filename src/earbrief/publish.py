"""Stage 7: stitch the segments into one episode, normalize it, publish it.

Input is an episode TTS left ``rendered``: one CBR MP3 per segment under
``AUDIO_DIR``, each row carrying ``start_ms``/``end_ms`` on the episode
timeline with :data:`~earbrief.tts.GAP_MS` of silence between segments. Output
is ``$AUDIO_DIR/episodes/<episode_id>.mp3`` and the row set ``published``.

- **The rows are the timeline.** Each segment is padded or trimmed to exactly
  ``end - start + GAP_MS`` samples before the concat, so segment ``n`` starts
  at its ``start_ms`` to the sample. Concatenating the files as they are would
  let each one's encoder padding (~25 ms) push every later segment a little
  further from where the database says it is.
- **EBU R128 at -16 LUFS**, the spoken-word target, in two passes: measure,
  then apply ``loudnorm`` with the measurements. One pass guesses as it goes
  and can land a LU or two off.
- **CBR all the way.** The episode is re-encoded at the segments' bitrate, CBR,
  with no Xing frame, so v1 can map a byte range to a time range (section 8).
  The stage checks the result frame by frame and refuses to publish otherwise.
- **ID3v2 chapters** (``CTOC``/``CHAP``, one per segment) at the rows' offsets,
  for navigation in the podcast app. ffmpeg writes them in the encode pass,
  from an ffmetadata file, as ID3v2.3, which more podcast apps read than 2.4.
  (Not mutagen: it orders frames by size, and apps that ignore ``CTOC`` play
  ``CHAP`` frames in stored order.) The tag sits in front of the audio, so a
  byte-offset index must start counting after it: :func:`audio_offset` gives
  where the frames begin.
- **A byte range per segment.** Each row gets ``start_byte``/``end_byte``, the
  offsets in the published file of the MPEG frames holding its ``start_ms``
  and ``end_ms`` (:func:`byte_offset`), found by walking the encoded frames
  rather than assumed from the bitrate. v1's listen tracking maps ``Range``
  requests onto segments with them. The same rows give the web app its
  Podcasting 2.0 chapters file (:func:`chapters`), so the ID3 chapters and the
  JSON ones cannot disagree.
- **Deterministic.** Same segments, same bytes: ``-bitexact`` keeps the encoder
  string out of both the audio and the tag. EAR-13's re-run check compares
  hashes.

Hosting: the file stays on the box's disk and ``audio_url`` is the path the web
app serves it on (``/audio/<id>.mp3``). A timer outside the container copies
``AUDIO_DIR`` to S3; there is no upload step and no AWS code here.

ffmpeg streams the audio, so memory stays well under the shared box's ~400 MB
budget: no process passed 65 MB publishing a two-minute dev episode, and the
only thing that grows with length is the finished MP3 (~1 MB a minute at
128k), held in memory once to be checked.

As with the other stages, **the caller owns the transaction**. The episode file
is written atomically and only ever replaced by the same episode's audio.
"""

from __future__ import annotations

import argparse
import bisect
import datetime as dt
import json
import logging
import os
import re
import shutil
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import anyio
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief.db import database_url, display_database_url
from earbrief.listeners import PRIMARY
from earbrief.script import visible_raw_item
from earbrief.tts import (
    DEFAULT_AUDIO_DIR,
    DEFAULT_BITRATE_KBPS,
    _ffmpeg_args,
    _run_ffmpeg,
    _skip_id3,
    is_cbr,
    mp3_frames,
    probe_duration_ms,
)

log = logging.getLogger(__name__)

#: Integrated loudness for spoken word (EBU R128 / the podcast norm).
TARGET_LUFS = -16.0
#: True-peak ceiling and loudness range for ``loudnorm``.
TARGET_TRUE_PEAK = -1.5
TARGET_LRA = 11.0
SAMPLE_RATE = 44_100


@dataclass(frozen=True)
class PublishConfig:
    audio_dir: Path
    bitrate_kbps: int = DEFAULT_BITRATE_KBPS

    @classmethod
    def from_env(cls) -> PublishConfig:
        return cls(
            audio_dir=Path(os.environ.get("AUDIO_DIR") or DEFAULT_AUDIO_DIR),
            bitrate_kbps=int(os.environ.get("TTS_BITRATE_KBPS") or DEFAULT_BITRATE_KBPS),
        )

    def episode_path(self, episode_id: int) -> Path:
        return self.audio_dir / "episodes" / f"{episode_id}.mp3"


def episode_audio_url(episode_id: int) -> str:
    """The path the web app serves an episode's audio on."""
    return f"/audio/{episode_id}.mp3"


def audio_offset(data: bytes) -> int:
    """Where the MPEG frames begin in a published file, after its ID3 tag."""
    return _skip_id3(data)


def byte_offsets(data: bytes, times_ms: Sequence[int]) -> list[int]:
    """For each time, the offset in ``data`` of the MPEG frame holding it.

    Offsets count from the start of the file, tag included. A time at or past
    the end of the audio maps to ``len(data)``. ``data`` must be clean MP3
    (:func:`~earbrief.tts.mp3_frames` raises otherwise).
    """
    frames = mp3_frames(data)
    starts: list[int] = []  # each frame's first sample
    sample = 0
    for frame in frames:
        starts.append(sample)
        sample += frame.samples
    offsets = []
    for ms in times_ms:
        target = _samples(ms)
        if target >= sample:
            offsets.append(len(data))
            continue
        index = bisect.bisect_right(starts, target) - 1
        offsets.append(frames[index].offset)
    return offsets


@dataclass
class PublishReport:
    episode_id: int | None = None
    #: The episode was already published, so nothing was done.
    already_done: bool = False
    segments: int = 0
    duration_ms: int = 0
    #: Integrated loudness of the published file, measured after encoding.
    lufs: float | None = None
    path: Path | None = None


class PublishError(RuntimeError):
    """The episode could not be published. Its status is left as it was."""


class NotRenderedError(PublishError):
    """There is no rendered episode for the date."""


@dataclass(frozen=True)
class _Segment:
    id: int
    position: int
    kind: str
    audio_url: str | None
    start_ms: int | None
    end_ms: int | None
    title: str | None


@dataclass(frozen=True)
class Chapter:
    start_ms: int
    end_ms: int
    title: str


_EPISODE = text("""
    SELECT id, status FROM episodes WHERE listener_id = :listener AND episode_date = :date
""")

# The headline is NULL for an item the episode's listener may not see (EI-4, EAR-B54): a segment
# from before ``item_id`` falls back to the canonical item. The row itself is always kept.
_SEGMENTS = text(f"""
    SELECT g.episode_id, g.id, g.position, g.kind, g.audio_url, g.start_ms, g.end_ms,
           CASE WHEN {visible_raw_item("e.listener_id")} THEN i.title END AS title
    FROM segments g
    JOIN episodes e ON e.id = g.episode_id
    LEFT JOIN stories st ON st.id = g.story_id
    LEFT JOIN items i ON i.id = COALESCE(g.item_id, st.canonical_item_id)
    LEFT JOIN raw_items r ON r.id = i.raw_item_id
    LEFT JOIN sources s ON s.id = r.source_id
    WHERE g.episode_id = ANY(:ids)
    ORDER BY g.episode_id, g.position
""")


# ── Audio ──────────────────────────────────────────────────────────────────


def _samples(ms: int) -> int:
    return ms * SAMPLE_RATE // 1000


def _stitch_graph(segments: Sequence[_Segment]) -> str:
    """A filter graph laying every input out on the rows' timeline, as ``[cat]``.

    Segment ``n`` is padded with silence, then cut, to the length from its
    start to the next one's (its own length, for the last). Cutting by sample
    count rather than seconds keeps the layout exact.
    """
    parts = []
    for n, segment in enumerate(segments):
        assert segment.start_ms is not None and segment.end_ms is not None
        if n + 1 < len(segments):
            following = segments[n + 1].start_ms
            assert following is not None
            length_ms = following - segment.start_ms
        else:
            length_ms = segment.end_ms - segment.start_ms
        parts.append(
            f"[{n}:a]aresample={SAMPLE_RATE},aformat=channel_layouts=mono,"
            f"apad,atrim=end_sample={_samples(length_ms)}[s{n}]"
        )
    inputs = "".join(f"[s{n}]" for n in range(len(segments)))
    parts.append(f"{inputs}concat=n={len(segments)}:v=0:a=1[cat]")
    return ";".join(parts)


def _inputs(paths: Sequence[Path]) -> list[str]:
    return [arg for path in paths for arg in ("-i", str(path))]


_LOUDNORM = f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TRUE_PEAK}:LRA={TARGET_LRA}"


async def _measure_loudnorm(paths: Sequence[Path], graph: str) -> dict[str, str]:
    """``loudnorm``'s first pass over the stitched audio: what it measured."""
    result = await anyio.run_process(
        [
            "ffmpeg", "-nostdin", "-hide_banner", "-nostats", *_inputs(paths),
            "-filter_complex", f"{graph};[cat]{_LOUDNORM}:print_format=json[out]",
            "-map", "[out]", "-f", "null", "-",
        ],
        check=False,
    )  # fmt: skip
    stderr = result.stderr.decode(errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg loudness pass failed: {stderr.strip()[-2000:]}")
    # The stats are the last JSON object ffmpeg prints.
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr)
    if match is None:
        raise RuntimeError("ffmpeg printed no loudnorm measurements")
    return json.loads(match.group(0))


async def _encode(
    paths: Sequence[Path],
    graph: str,
    measured: dict[str, str],
    bitrate_kbps: int,
    metadata: Path,
) -> bytes:
    """The stitched audio, normalized with ``measured``, as CBR MP3 bytes.

    ``metadata`` is an ffmetadata file whose title and chapters become the ID3
    tag.
    """
    loudnorm = (
        f"{_LOUDNORM}:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
        f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
        f":offset={measured['target_offset']}:linear=true"
    )
    return await _run_ffmpeg(
        _ffmpeg_args(
            *_inputs(paths),
            # loudnorm works at 192 kHz; bring it back to the segments' rate.
            "-filter_complex", f"{graph};[cat]{loudnorm},aresample={SAMPLE_RATE}[out]",
            "-f", "ffmetadata", "-i", str(metadata),
            "-map", "[out]", "-map_metadata", str(len(paths)),
            "-map_chapters", str(len(paths)),
            "-ac", "1", "-c:a", "libmp3lame", "-b:a", f"{bitrate_kbps}k",
            id3v2_version=3,
        )
    )  # fmt: skip


async def measure_lufs(path: Path) -> float:
    """Integrated loudness of an audio file, by ``ffmpeg -af ebur128``."""
    result = await anyio.run_process(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path),
         "-af", "ebur128", "-f", "null", "-"],
        check=False,
    )  # fmt: skip
    stderr = result.stderr.decode(errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg cannot measure {path}: {stderr.strip()[-2000:]}")
    # The summary at the end: "Integrated loudness:\n    I:  -16.0 LUFS".
    found = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", stderr)
    if not found:
        raise RuntimeError(f"ffmpeg printed no loudness for {path}")
    return float(found[-1])


# ── Chapters ───────────────────────────────────────────────────────────────


def load_segments(conn: Connection, episode_id: int) -> list[_Segment]:
    """An episode's segments in order, each with its story's headline."""
    return load_segments_many(conn, [episode_id]).get(episode_id, [])


def load_segments_many(conn: Connection, episode_ids: Sequence[int]) -> dict[int, list[_Segment]]:
    """:func:`load_segments` for several episodes in one query, keyed by episode id."""
    found: dict[int, list[_Segment]] = {}
    for row in conn.execute(_SEGMENTS, {"ids": list(episode_ids)}).mappings():
        fields = dict(row)
        found.setdefault(fields.pop("episode_id"), []).append(_Segment(**fields))
    return found


def _chapter_title(segment: _Segment, story_number: int) -> str:
    if segment.kind == "open":
        return "Open"
    if segment.kind == "signoff":
        return "Sign-off"
    if segment.kind == "local":
        return "Traffic and weather"
    return segment.title or story_words(story_number)


def story_words(number: int) -> str:
    """What stands for a story whose headline cannot be shown: its place among the stories.

    One helper, so chapters, show notes and the feedback and admin pages give one number.
    """
    return f"Story {number}"


def episode_title(episode_date: dt.date) -> str:
    return f"{episode_date:%A}, {episode_date.day} {episode_date:%B %Y}"


def _escape(value: str) -> str:
    # ffmetadata escapes =, ;, #, \ and newlines with a backslash.
    return re.sub(r"([=;#\\\n])", r"\\\1", value)


def chapters(segments: Sequence[_Segment]) -> list[Chapter]:
    """One chapter per segment, titled Open / the story's headline / Sign-off.

    Chapters run back to back: each ends where the next begins, so the gap
    belongs to the segment before it, and the last ends with its segment,
    which is where the stitched audio ends. Segments must have timings.
    """
    result = []
    stories = 0
    for n, segment in enumerate(segments):
        stories += segment.kind == "story"
        start = segment.start_ms
        end = segments[n + 1].start_ms if n + 1 < len(segments) else segment.end_ms
        assert start is not None and end is not None
        result.append(Chapter(start, end, _chapter_title(segment, stories)))
    return result


def chapter_metadata(segments: Sequence[_Segment], *, title: str) -> str:
    """An ffmetadata document: the episode title and one chapter per segment."""
    lines = [";FFMETADATA1", f"title={_escape(title)}"]
    for chapter in chapters(segments):
        lines += [
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={chapter.start_ms}",
            f"END={chapter.end_ms}",
            f"title={_escape(chapter.title)}",
        ]
    return "\n".join(lines) + "\n"


# ── The stage ──────────────────────────────────────────────────────────────


def _segment_files(
    config: PublishConfig, segments: Sequence[_Segment], date: dt.date
) -> list[Path]:
    paths = []
    for segment in segments:
        if segment.audio_url is None or segment.start_ms is None or segment.end_ms is None:
            raise PublishError(
                f"segment {segment.position} of {date} has no audio; run the TTS stage again"
            )
        path = config.audio_dir / segment.audio_url
        if not path.is_file():
            raise PublishError(f"{path} is missing; run the TTS stage again for {date}")
        paths.append(path)
    return paths


async def publish(
    conn: Connection,
    *,
    episode_date: dt.date,
    config: PublishConfig,
    report: PublishReport | None = None,
    listener_id: int = PRIMARY,
) -> PublishReport:
    """Stitch ``listener_id``'s rendered ``episode_date`` segments into one episode and publish it.

    Raises :class:`PublishError` (or a subclass) when it cannot. Nothing is
    written to ``conn`` in that case.
    """
    report = report if report is not None else PublishReport()
    episode = conn.execute(_EPISODE, {"listener": listener_id, "date": episode_date}).one_or_none()
    if episode is None:
        raise NotRenderedError(f"no episode for {episode_date}; run the earlier stages first")
    episode_id, status = episode
    report.episode_id = episode_id
    if status == "published":
        report.already_done = True
        return report
    if status != "rendered":
        raise NotRenderedError(f"episode {episode_date} is {status!r}, not rendered")

    segments = load_segments(conn, episode_id)
    if not segments:
        raise NotRenderedError(f"episode {episode_date} has no segments")
    paths = _segment_files(config, segments, episode_date)

    target = config.episode_path(episode_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{target.name}.partial")
    metadata = target.with_name(f".{episode_id}.ffmetadata")
    metadata.write_text(chapter_metadata(segments, title=episode_title(episode_date)))

    graph = _stitch_graph(segments)
    measured = await _measure_loudnorm(paths, graph)
    log.info("publish: stitched audio measures %s LUFS", measured["input_i"])
    try:
        audio = await _encode(paths, graph, measured, config.bitrate_kbps, metadata)
    finally:
        metadata.unlink()
    if not is_cbr(audio):
        raise PublishError(f"episode {episode_date} did not encode as CBR MP3")

    # Write aside, check, then move into place: the published path only ever
    # holds a finished episode.
    partial.write_bytes(audio)
    try:
        duration_ms = await probe_duration_ms(partial)
        expected_ms = segments[-1].end_ms
        assert expected_ms is not None
        if abs(duration_ms - expected_ms) > 1000:
            raise PublishError(
                f"episode {episode_date} came out {duration_ms} ms long, "
                f"its segments add up to {expected_ms} ms"
            )
        report.lufs = await measure_lufs(partial)
        times = [ms for s in segments for ms in (s.start_ms, s.end_ms) if ms is not None]
        offsets = byte_offsets(audio, times)
    except BaseException:
        partial.unlink()
        raise
    partial.replace(target)

    for segment, start, end in zip(segments, offsets[::2], offsets[1::2], strict=True):
        conn.execute(
            text("UPDATE segments SET start_byte = :start, end_byte = :end WHERE id = :id"),
            {"start": start, "end": end, "id": segment.id},
        )

    conn.execute(
        text("""
            UPDATE episodes
            SET status = 'published', audio_url = :url, duration_ms = :duration,
                published_at = now()
            WHERE id = :id
        """),
        {"url": episode_audio_url(episode_id), "duration": duration_ms, "id": episode_id},
    )
    report.segments = len(segments)
    report.duration_ms = duration_ms
    report.path = target
    return report


# ── Command ────────────────────────────────────────────────────────────────


@contextmanager
def _connect() -> Iterator[Connection]:
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.connect() as conn:
            yield conn
    finally:
        engine.dispose()


def _summary(report: PublishReport) -> str:
    if report.already_done:
        return f"episode {report.episode_id}: already published, nothing to do"
    return (
        f"episode {report.episode_id}: {report.segments} segments, "
        f"{report.duration_ms / 1000:.1f}s, {report.lufs:.1f} LUFS\n"
        f"published to {report.path}"
    )


async def _main(episode_date: dt.date) -> int:
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            print(f"{tool} is not on the PATH; the publish stage needs it", file=sys.stderr)
            return 2
    config = PublishConfig.from_env()
    report = PublishReport()
    try:
        with _connect() as conn:
            try:
                await publish(conn, episode_date=episode_date, config=config, report=report)
            except PublishError as exc:
                print(exc, file=sys.stderr)
                return 1
            conn.commit()
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    print(_summary(report))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.publish",
        description="Stitch, loudness-normalize and publish an episode (stage 7).",
    )
    parser.add_argument(
        "--date",
        type=dt.date.fromisoformat,
        default=dt.datetime.now(dt.UTC).date(),
        help="episode date, YYYY-MM-DD (default: today, UTC)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return anyio.run(_main, args.date)


if __name__ == "__main__":
    sys.exit(main())

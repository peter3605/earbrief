"""Stage 7: one stitched, loudness-normalized, chaptered MP3 per episode.

Every episode here is scripted by the real script stage on the offline LLM
client and voiced by the real TTS stage on the fake client, which emits real
CBR MP3 tones at about -22 LUFS, so loudnorm has real gain to apply.

Needs ffmpeg and ffprobe: skips locally without them, fails in CI.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import itertools
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from mutagen.id3 import ID3
from sqlalchemy import Connection, Engine, text

from conftest import NewSource
from earbrief.publish import (
    TARGET_LUFS,
    NotRenderedError,
    PublishConfig,
    PublishError,
    PublishReport,
    audio_offset,
    byte_offsets,
    main,
    measure_lufs,
    publish,
)
from earbrief.tts import GAP_MS, TTSConfig, mp3_bitrates, mp3_frames
from test_script import DAY
from test_tts import ffprobe, render, scripted_episode, segments, set_status, status

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def ffmpeg() -> None:
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        if os.environ.get("CI"):
            pytest.fail(f"CI must test real audio; missing {missing}")
        pytest.skip(f"needs {' and '.join(missing)}. Run: brew install ffmpeg")


@pytest.fixture
def tts_config(tmp_path: Path) -> TTSConfig:
    return TTSConfig(voice="narrator", model="fake", settings={}, audio_dir=tmp_path)


@pytest.fixture
def config(tmp_path: Path) -> PublishConfig:
    return PublishConfig(audio_dir=tmp_path)


async def rendered_episode(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, stories: int = 6
) -> int:
    episode_id = await scripted_episode(conn, new_source, stories)
    await render(conn, tts_config)
    return episode_id


def episode_row(conn: Connection, episode_id: int) -> dict:
    return dict(
        conn.execute(
            text("""
                SELECT status, audio_url, duration_ms, published_at
                FROM episodes WHERE id = :id
            """),
            {"id": episode_id},
        )
        .mappings()
        .one()
    )


# ── The stage ──────────────────────────────────────────────────────────────


async def test_the_episode_is_one_mp3_as_long_as_its_segments_and_gaps(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, config: PublishConfig
) -> None:
    episode_id = await rendered_episode(conn, new_source, tts_config)
    rows = segments(conn, episode_id)
    seconds = [r["end_ms"] - r["start_ms"] for r in rows]

    report = await publish(conn, episode_date=DAY, config=config)

    path = config.audio_dir / "episodes" / f"{episode_id}.mp3"
    assert report.path == path
    assert sorted(p.name for p in path.parent.iterdir()) == [f"{episode_id}.mp3"]
    probe = ffprobe(path)
    assert probe["format"]["format_name"] == "mp3"
    expected_ms = sum(seconds) + GAP_MS * (len(rows) - 1)
    assert expected_ms == rows[-1]["end_ms"]
    assert float(probe["format"]["duration"]) * 1000 == pytest.approx(expected_ms, abs=1000)
    row = episode_row(conn, episode_id)
    assert row["status"] == "published"
    assert row["audio_url"] == f"/audio/{episode_id}.mp3"
    assert row["duration_ms"] == report.duration_ms
    assert row["duration_ms"] == pytest.approx(expected_ms, abs=1000)
    assert row["published_at"] is not None


async def test_the_episode_measures_minus_16_lufs(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, config: PublishConfig
) -> None:
    episode_id = await rendered_episode(conn, new_source, tts_config)
    first = config.audio_dir / segments(conn, episode_id)[1]["audio_url"]
    assert await measure_lufs(first) < TARGET_LUFS - 3  # there is gain to apply

    report = await publish(conn, episode_date=DAY, config=config)

    assert report.path is not None
    assert await measure_lufs(report.path) == pytest.approx(TARGET_LUFS, abs=1)
    assert report.lufs == pytest.approx(TARGET_LUFS, abs=1)


async def test_the_audio_after_the_tag_is_cbr_at_the_segments_bitrate(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, config: PublishConfig
) -> None:
    await rendered_episode(conn, new_source, tts_config)

    report = await publish(conn, episode_date=DAY, config=config)

    assert report.path is not None
    data = report.path.read_bytes()
    assert data[:3] == b"ID3" and audio_offset(data) > 10
    assert set(mp3_bitrates(data[audio_offset(data) :])) == {128}
    probe = ffprobe(report.path)
    assert probe["streams"][0]["sample_rate"] == "44100"


async def test_one_chapter_per_segment_at_the_rows_offsets_in_order(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, config: PublishConfig
) -> None:
    episode_id = await rendered_episode(conn, new_source, tts_config)
    rows = segments(conn, episode_id)
    story_items = """
        FROM segments s
        JOIN stories st ON st.id = s.story_id
        JOIN items i ON i.id = st.canonical_item_id
        WHERE s.episode_id = :id
    """
    # ffmetadata's special characters, to prove they are escaped.
    awkward = "Q&A = done; #1 \\ 'quoted' \u2013 dash"
    conn.execute(
        text(f"""
            UPDATE items SET title = :t WHERE id = (
                SELECT i.id {story_items} ORDER BY s.position LIMIT 1
            )
        """),
        {"t": awkward, "id": episode_id},
    )
    titles = [
        t
        for (t,) in conn.execute(
            text(f"SELECT i.title {story_items} ORDER BY s.position"), {"id": episode_id}
        )
    ]
    assert titles[0] == awkward

    report = await publish(conn, episode_date=DAY, config=config)

    assert report.path is not None
    data = report.path.read_bytes()
    assert data[:4] == b"ID3\x03"  # ID3v2.3
    assert b"CTOC" in data[: audio_offset(data)]
    probe = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_chapters", "-show_entries", "format_tags=title",
             "-of", "json", str(report.path)],
            check=True, capture_output=True,
        ).stdout
    )  # fmt: skip
    assert probe["format"]["tags"]["title"] == "Sunday, 8 November 2026"
    # In stored order: an app that ignores CTOC must still see them in sequence.
    chapters = probe["chapters"]
    assert [c["start"] for c in chapters] == [r["start_ms"] for r in rows]
    assert [c["end"] for c in chapters] == [r["start_ms"] for r in rows[1:]] + [rows[-1]["end_ms"]]
    assert [c["tags"]["title"] for c in chapters] == ["Open", *titles, "Sign-off"]


async def test_mutagen_reads_the_chapters_back(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, config: PublishConfig
) -> None:
    episode_id = await rendered_episode(conn, new_source, tts_config)
    rows = segments(conn, episode_id)

    report = await publish(conn, episode_date=DAY, config=config)

    assert report.path is not None
    tag = ID3(report.path)
    (toc,) = tag.getall("CTOC")
    assert toc.flags & 0x03 == 0x03  # top-level and ordered
    chaps = {chap.element_id: chap for chap in tag.getall("CHAP")}
    assert len(chaps) == len(rows)
    ordered = [chaps[element_id] for element_id in toc.child_element_ids]
    assert [c.start_time for c in ordered] == [r["start_ms"] for r in rows]
    assert ordered[0].sub_frames["TIT2"].text == ["Open"]
    assert ordered[-1].sub_frames["TIT2"].text == ["Sign-off"]


def byte_rows(conn: Connection, episode_id: int) -> list[dict]:
    rows = conn.execute(
        text("""
            SELECT start_ms, end_ms, start_byte, end_byte
            FROM segments WHERE episode_id = :id ORDER BY position
        """),
        {"id": episode_id},
    ).mappings()
    return [dict(r) for r in rows]


async def test_each_segment_has_byte_offsets_that_match_the_file(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, config: PublishConfig
) -> None:
    episode_id = await rendered_episode(conn, new_source, tts_config)

    report = await publish(conn, episode_date=DAY, config=config)

    assert report.path is not None
    data = report.path.read_bytes()
    start = audio_offset(data)
    frames = {frame.offset: n for n, frame in enumerate(mp3_frames(data))}
    rows = byte_rows(conn, episode_id)
    assert rows and all(r["start_byte"] is not None for r in rows)
    for row in rows:
        for ms, offset in ((row["start_ms"], row["start_byte"]), (row["end_ms"], row["end_byte"])):
            # On a frame boundary, so a range from it is playable MP3 ...
            assert offset in frames or offset == len(data)
            # ... in the frame holding that time: 1152 samples to a frame.
            if offset < len(data):
                first_ms = frames[offset] * 1152 * 1000 / 44_100
                assert first_ms <= ms < first_ms + 1152 * 1000 / 44_100
            # ... which at 128k CBR is 16 bytes a millisecond after the tag.
            assert offset == pytest.approx(start + ms * 16, abs=2 * 418)
    assert rows[0]["start_byte"] == start
    for before, after in itertools.pairwise(rows):
        assert before["end_byte"] <= after["start_byte"]
    assert rows[-1]["end_byte"] <= len(data)


def test_byte_offsets_map_past_the_end_to_the_file_length() -> None:
    frame = b"\xff\xfb\x90\x00" + bytes(413)  # 128k, 44.1 kHz, unpadded: 417 bytes
    data = b"ID3\x03\x00\x00\x00\x00\x00\x00" + frame * 3

    # Frames start at 0, 26.12 and 52.24 ms; the audio ends at 78.37 ms.
    assert byte_offsets(data, [0, 26, 27, 52, 53, 78, 79, 10_000]) == [
        10,
        10,
        10 + 417,
        10 + 417,
        10 + 2 * 417,
        10 + 2 * 417,
        len(data),
        len(data),
    ]


async def test_the_same_segments_give_the_same_bytes(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, config: PublishConfig
) -> None:
    episode_id = await rendered_episode(conn, new_source, tts_config)
    first = await publish(conn, episode_date=DAY, config=config)
    assert first.path is not None
    before = hashlib.sha256(first.path.read_bytes()).hexdigest()
    set_status(conn, episode_id, "rendered")

    second = await publish(conn, episode_date=DAY, config=config)

    assert second.path is not None
    assert hashlib.sha256(second.path.read_bytes()).hexdigest() == before


async def test_a_published_episode_is_left_alone(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, config: PublishConfig
) -> None:
    await rendered_episode(conn, new_source, tts_config)
    first = await publish(conn, episode_date=DAY, config=config)
    assert first.path is not None
    first.path.unlink()

    report = await publish(conn, episode_date=DAY, config=config)

    assert report.already_done
    assert not first.path.exists()


async def test_an_episode_that_is_not_rendered_is_refused(
    conn: Connection, new_source: NewSource, config: PublishConfig
) -> None:
    with pytest.raises(NotRenderedError, match="no episode"):
        await publish(conn, episode_date=DAY, config=config)

    episode_id = await scripted_episode(conn, new_source)
    with pytest.raises(NotRenderedError, match="scripted"):
        await publish(conn, episode_date=DAY, config=config)
    assert status(conn, episode_id) == "scripted"


async def test_a_missing_segment_file_fails_without_publishing(
    conn: Connection, new_source: NewSource, tts_config: TTSConfig, config: PublishConfig
) -> None:
    episode_id = await rendered_episode(conn, new_source, tts_config)
    (config.audio_dir / segments(conn, episode_id)[2]["audio_url"]).unlink()
    report = PublishReport()

    with pytest.raises(PublishError, match="TTS stage"):
        await publish(conn, episode_date=DAY, config=config, report=report)

    assert status(conn, episode_id) == "rendered"
    assert not config.episode_path(episode_id).exists()
    assert episode_row(conn, episode_id)["audio_url"] is None
    assert all(r["start_byte"] is None for r in byte_rows(conn, episode_id))


def test_the_command_reports_a_missing_episode(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    engine: Engine,
    tmp_path: Path,
) -> None:
    # The command opens its own connection, so not the conn fixture (whose
    # TRUNCATE would block it). A date no run will ever use finds nothing.
    monkeypatch.setenv("AUDIO_DIR", str(tmp_path))

    assert main(["--date", dt.date(1999, 1, 1).isoformat()]) == 1
    assert "no episode" in capsys.readouterr().err

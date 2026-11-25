"""Stage 6: one CBR MP3 per segment, the text-hash cache, and a provider failing.

Every episode here is made by the real script stage running on the offline LLM
client, so the segments are exactly what TTS will see in production: an open
and a sign-off with no story, story segments in between.

The fake TTS client shells out to ffmpeg for real MP3, and the stage measures
durations with ffprobe. Without them the tests skip locally and fail in CI,
the same rule as the database.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief.cluster import cluster
from earbrief.llm import OfflineLLMClient, TokenBudget
from earbrief.script import RESPONDERS, script
from earbrief.tts import (
    GAP_MS,
    CharacterBudget,
    FakeTTSClient,
    NotScriptedError,
    ProviderNotConfiguredError,
    SpeechRequest,
    TTSConfig,
    TTSError,
    TTSReport,
    client_from_env,
    ensure_cbr,
    is_cbr,
    main,
    mp3_bitrates,
    read_aloud_seconds,
    tts,
)
from test_script import CONFIG as SCRIPT_CONFIG
from test_script import DAY, Items

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def ffmpeg() -> None:
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        if os.environ.get("CI"):
            pytest.fail(f"CI must test real audio; missing {missing}")
        pytest.skip(f"needs {' and '.join(missing)}. Run: brew install ffmpeg")


@pytest.fixture
def config(tmp_path: Path) -> TTSConfig:
    return TTSConfig(voice="narrator", model="fake", settings={}, audio_dir=tmp_path)


def ffprobe(path: Path) -> dict[str, Any]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,format_name:"
         "stream=codec_name,sample_rate", "-of", "json", str(path)],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    return json.loads(out)


async def scripted_episode(conn: Connection, new_source: NewSource, stories: int = 6) -> int:
    Items(conn, *(new_source(f"Wire {n}") for n in range(3))).many(stories)
    cluster(conn, episode_date=DAY)
    report = await script(
        conn,
        OfflineLLMClient(RESPONDERS),
        episode_date=DAY,
        config=SCRIPT_CONFIG,
        budget=TokenBudget(limit=1_000_000),
    )
    assert report.episode_id is not None
    return report.episode_id


async def render(
    conn: Connection,
    config: TTSConfig,
    client: FakeTTSClient | None = None,
    budget: CharacterBudget | None = None,
) -> tuple[TTSReport, FakeTTSClient]:
    client = client or FakeTTSClient()
    report = await tts(
        conn,
        client,
        episode_date=DAY,
        config=config,
        budget=budget or CharacterBudget(limit=1_000_000),
    )
    return report, client


def segments(conn: Connection, episode_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        text("""
            SELECT position, kind, script_text, audio_url, start_ms, end_ms
            FROM segments WHERE episode_id = :id ORDER BY position
        """),
        {"id": episode_id},
    ).mappings()
    return [dict(r) for r in rows]


def status(conn: Connection, episode_id: int) -> str:
    return conn.execute(
        text("SELECT status FROM episodes WHERE id = :id"), {"id": episode_id}
    ).scalar_one()


def set_status(conn: Connection, episode_id: int, value: str) -> None:
    conn.execute(
        text("UPDATE episodes SET status = :s WHERE id = :id"), {"s": value, "id": episode_id}
    )


# ── The stage ──────────────────────────────────────────────────────────────


async def test_every_segment_becomes_a_cbr_mp3_ffprobe_reads(
    conn: Connection, new_source: NewSource, config: TTSConfig
) -> None:
    episode_id = await scripted_episode(conn, new_source)

    report, client = await render(conn, config)

    rows = segments(conn, episode_id)
    assert [r["kind"] for r in rows] == ["open"] + ["story"] * 6 + ["signoff"]
    assert [r.text for r in client.requests] == [r["script_text"] for r in rows]
    for row in rows:
        path = config.audio_dir / "segments" / str(episode_id) / f"{row['position']}.mp3"
        assert row["audio_url"] == f"segments/{episode_id}/{row['position']}.mp3"
        assert (config.audio_dir / row["audio_url"]) == path
        probe = ffprobe(path)
        assert probe["format"]["format_name"] == "mp3"
        assert probe["streams"][0]["codec_name"] == "mp3"
        assert set(mp3_bitrates(path.read_bytes())) == {128}
        seconds = float(probe["format"]["duration"])
        assert seconds == pytest.approx(read_aloud_seconds(row["script_text"]), abs=0.1)
        assert row["end_ms"] - row["start_ms"] == pytest.approx(seconds * 1000, abs=1)
    assert status(conn, episode_id) == "rendered"
    assert report.segments == 8 and report.synthesized == 8 and report.cache_hits == 0
    assert report.characters == sum(len(r["script_text"]) for r in rows)


async def test_segments_are_laid_end_to_end_with_gaps(
    conn: Connection, new_source: NewSource, config: TTSConfig
) -> None:
    episode_id = await scripted_episode(conn, new_source)

    report, _ = await render(conn, config)

    rows = segments(conn, episode_id)
    assert rows[0]["start_ms"] == 0
    for before, after in pairwise(rows):
        assert after["start_ms"] == before["end_ms"] + GAP_MS
    assert report.duration_ms == rows[-1]["end_ms"]


async def test_a_second_run_makes_no_calls(
    conn: Connection, new_source: NewSource, config: TTSConfig
) -> None:
    await scripted_episode(conn, new_source)
    await render(conn, config)

    report, client = await render(conn, config)

    assert report.already_done
    assert client.requests == []


async def test_lost_segment_files_come_back_from_the_cache(
    conn: Connection, new_source: NewSource, config: TTSConfig
) -> None:
    episode_id = await scripted_episode(conn, new_source)
    await render(conn, config)
    directory = config.segment_dir(episode_id)
    before = {p.name: p.read_bytes() for p in directory.glob("*.mp3")}
    shutil.rmtree(directory)
    set_status(conn, episode_id, "scripted")

    report, client = await render(conn, config)

    assert client.requests == []
    assert report.cache_hits == 8 and report.synthesized == 0
    assert {p.name: p.read_bytes() for p in directory.glob("*.mp3")} == before
    assert status(conn, episode_id) == "rendered"


async def test_only_changed_text_is_voiced_again(
    conn: Connection, new_source: NewSource, config: TTSConfig
) -> None:
    episode_id = await scripted_episode(conn, new_source)
    await render(conn, config)
    set_status(conn, episode_id, "scripted")
    conn.execute(
        text("""
            UPDATE segments SET script_text = 'A rewritten open.'
            WHERE episode_id = :id AND kind = 'open'
        """),
        {"id": episode_id},
    )

    _, client = await render(conn, config)

    assert [r.text for r in client.requests] == ["A rewritten open."]


async def test_a_story_segment_the_provider_fails_is_dropped_and_the_rest_renumbered(
    conn: Connection, new_source: NewSource, config: TTSConfig
) -> None:
    episode_id = await scripted_episode(conn, new_source)
    original = segments(conn, episode_id)
    doomed = original[3]["script_text"]
    # A stale file at the last position, as if from an earlier, longer render.
    config.segment_dir(episode_id).mkdir(parents=True)
    (config.segment_dir(episode_id) / "7.mp3").write_bytes(b"stale")

    report, _ = await render(conn, config, FakeTTSClient(fail=lambda r: r.text == doomed))

    rows = segments(conn, episode_id)
    assert [r["script_text"] for r in rows] == [
        r["script_text"] for r in original if r["script_text"] != doomed
    ]
    assert [r["position"] for r in rows] == list(range(7))
    assert sorted(p.name for p in config.segment_dir(episode_id).glob("*.mp3")) == sorted(
        f"{i}.mp3" for i in range(7)
    )
    assert report.dropped == 1 and report.segments == 7
    assert status(conn, episode_id) == "rendered"


async def test_a_failed_open_fails_the_run_and_keeps_what_was_paid_for(
    conn: Connection, new_source: NewSource, config: TTSConfig
) -> None:
    episode_id = await scripted_episode(conn, new_source)
    opening = segments(conn, episode_id)[0]["script_text"]

    with pytest.raises(TTSError, match="open"):
        await render(conn, config, FakeTTSClient(fail=lambda r: r.text == opening))
    assert status(conn, episode_id) == "scripted"
    assert all(r["audio_url"] is None for r in segments(conn, episode_id))

    _, client = await render(conn, config)
    assert [r.text for r in client.requests] == [opening]


async def test_the_character_cap_stops_the_run(
    conn: Connection, new_source: NewSource, config: TTSConfig
) -> None:
    episode_id = await scripted_episode(conn, new_source)
    first = len(segments(conn, episode_id)[0]["script_text"])
    report = TTSReport()

    with pytest.raises(TTSError, match="cap"):
        await tts(
            conn,
            FakeTTSClient(),
            episode_date=DAY,
            config=config,
            budget=CharacterBudget(limit=first),
            report=report,
        )
    assert report.synthesized == 1
    assert status(conn, episode_id) == "scripted"


async def test_an_unscripted_episode_is_refused(
    conn: Connection, new_source: NewSource, config: TTSConfig
) -> None:
    with pytest.raises(NotScriptedError, match="no episode"):
        await render(conn, config)

    episode_id = await scripted_episode(conn, new_source)
    set_status(conn, episode_id, "failed")
    with pytest.raises(NotScriptedError, match="failed"):
        await render(conn, config)


# ── Audio, the cache key and the provider switch ───────────────────────────


async def test_the_fake_makes_distinct_cbr_audio_as_long_as_the_text() -> None:
    client = FakeTTSClient(bitrate_kbps=64)
    words = " ".join(["word"] * 25)  # ten seconds at 2.5 words a second

    one = await client.synthesize(SpeechRequest(text=words, voice="narrator"))
    two = await client.synthesize(SpeechRequest(text=words + "!", voice="narrator"))

    assert is_cbr(one.audio) and set(mp3_bitrates(one.audio)) == {64}
    assert one.audio != two.audio
    assert one.characters == len(words)
    frames = len(mp3_bitrates(one.audio))
    assert frames * 1152 / 44100 == pytest.approx(10, abs=0.1)


async def test_audio_that_is_not_cbr_is_re_encoded() -> None:
    low = (await FakeTTSClient(bitrate_kbps=64).synthesize(SpeechRequest("a b c", "v"))).audio
    high = (await FakeTTSClient(bitrate_kbps=128).synthesize(SpeechRequest("a b c", "v"))).audio
    mixed = low + high
    assert not is_cbr(mixed)

    fixed = await ensure_cbr(mixed, 96)

    assert set(mp3_bitrates(fixed)) == {96}
    assert await ensure_cbr(high, 96) == high


def test_mp3_bitrates_rejects_what_is_not_mp3() -> None:
    with pytest.raises(ValueError):
        mp3_bitrates(b"[narrator]good morning")
    assert not is_cbr(b"")


@pytest.mark.parametrize(
    "change",
    [
        {"voice": "other"},
        {"model": "other"},
        {"settings": {"stability": 0.5}},
        {"bitrate_kbps": 64},
    ],
)
def test_the_cache_key_covers_voice_settings_and_model(
    config: TTSConfig, change: dict[str, Any]
) -> None:
    changed = TTSConfig(**{**config.__dict__, **change})

    assert config.cache_key("hello") == config.cache_key("hello")
    assert config.cache_key("hello") != config.cache_key("hello there")
    assert changed.cache_key("hello") != config.cache_key("hello")


def test_the_provider_must_be_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TTS_PROVIDER", raising=False)
    with pytest.raises(ProviderNotConfiguredError, match="not set"):
        client_from_env()
    monkeypatch.setenv("TTS_PROVIDER", "elevenlabs")
    with pytest.raises(ProviderNotConfiguredError, match="no client"):
        client_from_env()
    monkeypatch.setenv("TTS_PROVIDER", "fake")
    assert isinstance(client_from_env(), FakeTTSClient)


def test_the_command_refuses_to_guess_a_provider(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("TTS_PROVIDER", raising=False)

    assert main(["--date", dt.date(2026, 11, 8).isoformat()]) == 2
    assert "TTS_PROVIDER" in capsys.readouterr().err

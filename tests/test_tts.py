"""The TTS boundary holds, and the fake's bytes distinguish segments."""

from __future__ import annotations

import pytest

from earbrief.tts import FakeTTSClient, SpeechRequest

pytestmark = pytest.mark.anyio


async def test_synthesize_reports_audio_and_billable_characters() -> None:
    client = FakeTTSClient()

    speech = await client.synthesize(SpeechRequest(text="good morning", voice="narrator"))

    assert speech.audio == b"[narrator]good morning"
    assert speech.content_type == "audio/mpeg"
    assert speech.characters == len("good morning")


async def test_different_segments_produce_different_bytes() -> None:
    client = FakeTTSClient()

    one = await client.synthesize(SpeechRequest(text="segment one", voice="narrator"))
    two = await client.synthesize(SpeechRequest(text="segment two", voice="narrator"))

    assert one.audio != two.audio
    assert [r.text for r in client.requests] == ["segment one", "segment two"]

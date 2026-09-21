"""The text-to-speech boundary.

ElevenLabs for quality or OpenAI for cost, chosen by config and never imported
here (design section 14). Stage 6 calls this once per segment, so the unit is a
segment of script, not a whole episode.

:class:`FakeTTSClient` returns deterministic bytes, which keeps audio-assembly
tests byte-exact and free.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class Speech:
    """Synthesized audio for one segment, plus what the cost model needs."""

    audio: bytes
    content_type: str = "audio/mpeg"
    characters: int = 0


@dataclass(frozen=True)
class SpeechRequest:
    text: str
    voice: str
    model: str | None = None


@runtime_checkable
class TTSClient(Protocol):
    """Anything that can turn a :class:`SpeechRequest` into :class:`Speech`."""

    async def synthesize(self, request: SpeechRequest) -> Speech: ...


class FakeTTSClient:
    """A :class:`TTSClient` that fabricates audio and records what it was asked.

    The bytes are derived from the text so two different segments never collide,
    which is what makes ordering bugs in episode assembly visible.
    """

    def __init__(self, content_type: str = "audio/mpeg") -> None:
        self.content_type = content_type
        self.requests: list[SpeechRequest] = []

    async def synthesize(self, request: SpeechRequest) -> Speech:
        self.requests.append(request)
        return Speech(
            audio=f"[{request.voice}]{request.text}".encode(),
            content_type=self.content_type,
            characters=len(request.text),
        )

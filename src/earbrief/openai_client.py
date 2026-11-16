"""The live OpenAI clients: completions, embeddings and speech.

OpenAI serves all three (EAR-01): one account, one billing cap. Selected by
``LLM_PROVIDER=openai`` and ``TTS_PROVIDER=openai``; nothing else imports this
module, so the tests and the offline path never touch the network.

Plain ``httpx`` against the REST API rather than the SDK: three endpoints do
not justify a dependency, and owning the error mapping is the point. The
boundaries each promise one error type for "the provider could not answer":

- :class:`OpenAILLMClient` raises :class:`~earbrief.llm.ProviderError` for a
  timeout, a dropped connection, a rate limit or a 5xx. That is what
  :class:`~earbrief.llm.FallbackLLMClient` retries.
- :class:`OpenAITTSClient` raises :class:`~earbrief.tts.SynthesisError` for a
  request it could not voice after its retries. That drops one story segment.

Anything else (a bad key, an unknown model, a malformed request) is a
configuration bug, raised as :class:`OpenAIRequestError`, and fails the run
rather than being retried or quietly dropping segments.

Keys come from ``LLM_API_KEY`` and ``TTS_API_KEY``. They hold the same key
today, but keeping two names means one can move to another provider without
renaming the other's secret.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import anyio
import httpx

from earbrief import llm, tts
from earbrief.llm import EMBEDDING_DIMS, Completion, Embeddings, LLMRequest, ProviderError
from earbrief.tts import Speech, SpeechRequest, SynthesisError

DEFAULT_BASE_URL = "https://api.openai.com/v1"
#: A script completion is the slowest call: a few thousand output tokens.
COMPLETION_TIMEOUT_S = 180.0
SPEECH_TIMEOUT_S = 120.0
#: ``/audio/speech`` refuses longer input. A segment is far shorter (~90 s of
#: speech is ~1,400 characters), so hitting this means a script bug.
MAX_SPEECH_CHARACTERS = 4096
#: Attempts per speech request before the segment is given up on. Completions
#: are retried by FallbackLLMClient instead, so the LLM client never retries.
SPEECH_ATTEMPTS = 3
SPEECH_BACKOFF_S = 2.0


class OpenAIRequestError(RuntimeError):
    """OpenAI refused the request itself: a bad key, model or parameter.

    Retrying cannot help and no other request will fare better, so this fails
    the run instead of being treated as an outage.
    """


def _transient(status: int) -> bool:
    return status == 429 or status >= 500


def _describe(response: httpx.Response) -> str:
    try:
        error = response.json().get("error") or {}
        message = error.get("message") or response.text
        code = error.get("code") or error.get("type")
    except ValueError:
        message, code = response.text, None
    detail = f"{code}: {message}" if code else message
    return f"HTTP {response.status_code} from {response.request.url.path}: {detail[:300]}"


def _key(env: str, missing: type[Exception]) -> str:
    # Each boundary has its own ProviderNotConfiguredError, which its commands
    # catch to exit 2 with the message instead of a traceback.
    key = os.environ.get(env, "").strip()
    if not key:
        raise missing(f"{env} is not set; the OpenAI client needs a key.")
    return key


@dataclass
class _Http:
    #: Kept out of the repr, so a traceback or a test failure cannot print it.
    api_key: str = field(repr=False)
    base_url: str = DEFAULT_BASE_URL
    #: Tests inject an ``httpx.MockTransport`` here.
    transport: httpx.AsyncBaseTransport | None = None

    async def post(self, path: str, body: dict[str, Any], *, timeout: float) -> httpx.Response:
        async with httpx.AsyncClient(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=timeout,
            transport=self.transport,
        ) as http:
            return await http.post(path, json=body)


@dataclass
class OpenAILLMClient:
    """Chat completions and embeddings, reporting OpenAI's own token counts."""

    http: _Http

    @classmethod
    def from_env(cls) -> OpenAILLMClient:
        return cls(
            _Http(
                api_key=_key("LLM_API_KEY", llm.ProviderNotConfiguredError),
                base_url=os.environ.get("OPENAI_BASE_URL") or DEFAULT_BASE_URL,
            )
        )

    async def _post(self, path: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
        try:
            response = await self.http.post(path, body, timeout=timeout)
        except httpx.TransportError as exc:  # timeouts, refused and dropped connections
            raise ProviderError(f"{type(exc).__name__} calling {path}: {exc}") from exc
        if _transient(response.status_code):
            raise ProviderError(_describe(response))
        if response.is_error:
            raise OpenAIRequestError(_describe(response))
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderError(f"unreadable reply from {path}: {response.text[:200]}") from exc

    async def complete(self, request: LLMRequest) -> Completion:
        messages = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages.append({"role": "user", "content": request.prompt})
        reply = await self._post(
            "/chat/completions",
            {
                "model": request.model,
                "messages": messages,
                # max_tokens is refused by newer models; this works on all.
                "max_completion_tokens": request.max_output_tokens,
            },
            COMPLETION_TIMEOUT_S,
        )
        try:
            text = reply["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"completion reply has no message: {str(reply)[:200]}") from exc
        usage = reply.get("usage") or {}
        return Completion(
            text,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        if not texts:
            return Embeddings(vectors=[])
        reply = await self._post(
            "/embeddings",
            # The endpoint rejects empty strings; a blank item still needs a vector.
            {"model": model, "input": [t if t.strip() else " " for t in texts]},
            COMPLETION_TIMEOUT_S,
        )
        data = sorted(reply.get("data") or [], key=lambda d: d["index"])
        vectors = [d["embedding"] for d in data]
        if len(vectors) != len(texts):
            raise ProviderError(f"asked to embed {len(texts)} texts, got {len(vectors)} vectors")
        if any(len(v) != EMBEDDING_DIMS for v in vectors):
            # Not an outage: the model is wrong for items.embedding.
            raise OpenAIRequestError(
                f"EMBED_MODEL={model!r} returned {len(vectors[0])} dimensions; "
                f"items.embedding needs {EMBEDDING_DIMS}"
            )
        usage = reply.get("usage") or {}
        return Embeddings(vectors=vectors, input_tokens=int(usage.get("prompt_tokens") or 0))


@dataclass
class OpenAITTSClient:
    """``/audio/speech`` as MP3. Billed per input character (tts-1, tts-1-hd).

    OpenAI's MP3 is not guaranteed to be CBR; the stage checks every file and
    re-encodes when it is not, so no format is forced here.
    """

    http: _Http
    attempts: int = SPEECH_ATTEMPTS
    backoff_s: float = SPEECH_BACKOFF_S
    sleep: Callable[[float], Awaitable[None]] = field(default=anyio.sleep)

    @classmethod
    def from_env(cls) -> OpenAITTSClient:
        return cls(
            _Http(
                api_key=_key("TTS_API_KEY", tts.ProviderNotConfiguredError),
                base_url=os.environ.get("OPENAI_BASE_URL") or DEFAULT_BASE_URL,
            )
        )

    async def synthesize(self, request: SpeechRequest) -> Speech:
        if len(request.text) > MAX_SPEECH_CHARACTERS:
            raise SynthesisError(
                f"segment is {len(request.text)} characters; the speech endpoint takes "
                f"at most {MAX_SPEECH_CHARACTERS}"
            )
        body = {
            **request.settings,
            "model": request.model,
            "voice": request.voice,
            "input": request.text,
            "response_format": "mp3",
        }
        problem = "no attempt made"
        for attempt in range(1, self.attempts + 1):
            try:
                response = await self.http.post("/audio/speech", body, timeout=SPEECH_TIMEOUT_S)
            except httpx.TransportError as exc:
                problem = f"{type(exc).__name__}: {exc}"
            else:
                if response.is_success:
                    return Speech(audio=response.content, characters=len(request.text))
                if response.status_code in (401, 403, 404):
                    # The key or model is wrong: every segment would fail the same way.
                    raise OpenAIRequestError(_describe(response))
                problem = _describe(response)
                if not _transient(response.status_code):
                    break  # a 400 for this text; retrying will not change it
            if attempt < self.attempts:
                await self.sleep(self.backoff_s * 2 ** (attempt - 1))
        raise SynthesisError(f"OpenAI could not voice {request.text[:40]!r}: {problem}")

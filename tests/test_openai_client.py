"""The live OpenAI clients map the API onto the boundaries' promises.

Every test runs against ``httpx.MockTransport``: nothing here reaches the
network or spends money.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from earbrief import llm, tts
from earbrief.llm import (
    EMBEDDING_DIMS,
    FallbackLLMClient,
    LLMRequest,
    ProviderError,
)
from earbrief.openai_client import (
    MAX_SPEECH_CHARACTERS,
    OpenAILLMClient,
    OpenAIRequestError,
    OpenAITTSClient,
    _Http,
)
from earbrief.tts import SpeechRequest, SynthesisError

pytestmark = pytest.mark.anyio

Handler = Callable[[httpx.Request], httpx.Response]


def _http(handler: Handler) -> _Http:
    return _Http(api_key="sk-test", transport=httpx.MockTransport(handler))


def _recording(reply: httpx.Response) -> tuple[list[httpx.Request], Handler]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return reply

    return seen, handler


def _error(status: int, code: str = "x") -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": "nope"}})


# ── Completions ────────────────────────────────────────────────────────────


async def test_a_completion_sends_the_prompt_and_reports_real_usage() -> None:
    seen, handler = _recording(
        httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "hello"}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 7},
            },
        )
    )
    client = OpenAILLMClient(_http(handler))

    reply = await client.complete(
        LLMRequest(model="gpt-4.1-mini", prompt="p", system="s", max_output_tokens=50)
    )

    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("hello", 120, 7)
    (request,) = seen
    assert request.url.path == "/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer sk-test"
    assert json.loads(request.content) == {
        "model": "gpt-4.1-mini",
        "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "p"}],
        "max_completion_tokens": 50,
    }


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_an_outage_is_a_provider_error(status: int) -> None:
    client = OpenAILLMClient(_http(lambda _: _error(status)))

    with pytest.raises(ProviderError, match=str(status)):
        await client.complete(LLMRequest(model="m", prompt="p"))


async def test_a_dropped_connection_is_a_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ProviderError, match="ReadTimeout"):
        await OpenAILLMClient(_http(handler)).complete(LLMRequest(model="m", prompt="p"))


@pytest.mark.parametrize("status", [400, 401, 404])
async def test_a_bad_request_is_not_an_outage(status: int) -> None:
    # A wrong key or model must fail the run, not be retried and fallen back on.
    client = OpenAILLMClient(_http(lambda _: _error(status, "model_not_found")))

    with pytest.raises(OpenAIRequestError, match="model_not_found"):
        await client.complete(LLMRequest(model="m", prompt="p"))


async def test_the_fallback_retries_an_openai_outage() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return _error(503)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    async def no_sleep(_: float) -> None:
        return None

    client = FallbackLLMClient(OpenAILLMClient(_http(handler)), sleep=no_sleep)

    assert (await client.complete(LLMRequest(model="m", prompt="p"))).text == "ok"
    assert len(calls) == 2


# ── Embeddings ─────────────────────────────────────────────────────────────


def _vector(x: float) -> list[float]:
    return [x] * EMBEDDING_DIMS


async def test_embeddings_come_back_in_input_order_with_usage() -> None:
    seen, handler = _recording(
        httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": _vector(0.2)},
                    {"index": 0, "embedding": _vector(0.1)},
                ],
                "usage": {"prompt_tokens": 9},
            },
        )
    )

    result = await OpenAILLMClient(_http(handler)).embed(["a", ""], model="e")

    assert [v[0] for v in result.vectors] == [0.1, 0.2]
    assert result.input_tokens == 9
    # A blank text still gets a vector; the endpoint refuses empty strings.
    assert json.loads(seen[0].content) == {"model": "e", "input": ["a", " "]}


async def test_no_texts_make_no_call() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no call expected")

    assert (await OpenAILLMClient(_http(handler)).embed([], model="e")).vectors == []


async def test_a_model_of_the_wrong_width_is_refused() -> None:
    _, handler = _recording(
        httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1] * 3072}]})
    )

    with pytest.raises(OpenAIRequestError, match="3072 dimensions"):
        await OpenAILLMClient(_http(handler)).embed(["a"], model="text-embedding-3-large")


# ── Speech ─────────────────────────────────────────────────────────────────


async def _no_sleep(_: float) -> None:
    return None


def _speech(text: str = "Good morning.") -> SpeechRequest:
    return SpeechRequest(text=text, voice="alloy", model="tts-1", settings={"speed": 1.1})


async def test_speech_sends_the_request_and_bills_its_characters() -> None:
    seen, handler = _recording(httpx.Response(200, content=b"ID3mp3"))

    speech = await OpenAITTSClient(_http(handler)).synthesize(_speech())

    assert (speech.audio, speech.characters) == (b"ID3mp3", len("Good morning."))
    (request,) = seen
    assert request.url.path == "/v1/audio/speech"
    assert json.loads(request.content) == {
        "speed": 1.1,
        "model": "tts-1",
        "voice": "alloy",
        "input": "Good morning.",
        "response_format": "mp3",
    }


async def test_speech_retries_an_outage_then_gives_up_on_the_segment() -> None:
    seen, handler = _recording(_error(503))
    client = OpenAITTSClient(_http(handler), sleep=_no_sleep)

    with pytest.raises(SynthesisError, match="503"):
        await client.synthesize(_speech())
    assert len(seen) == client.attempts


async def test_speech_recovers_when_a_retry_succeeds() -> None:
    replies = iter([_error(500), httpx.Response(200, content=b"mp3")])
    client = OpenAITTSClient(_http(lambda _: next(replies)), sleep=_no_sleep)

    assert (await client.synthesize(_speech())).audio == b"mp3"


async def test_a_refused_text_is_dropped_without_retrying() -> None:
    seen, handler = _recording(_error(400, "invalid_request"))

    with pytest.raises(SynthesisError, match="invalid_request"):
        await OpenAITTSClient(_http(handler), sleep=_no_sleep).synthesize(_speech())
    assert len(seen) == 1


@pytest.mark.parametrize("status", [401, 404])
async def test_a_bad_key_or_model_fails_the_run_not_the_segment(status: int) -> None:
    # SynthesisError would drop every story and then fail on the open, after
    # paying for nothing. This is not a per-request failure.
    client = OpenAITTSClient(_http(lambda _: _error(status)), sleep=_no_sleep)

    with pytest.raises(OpenAIRequestError):
        await client.synthesize(_speech())


async def test_overlong_text_is_dropped_before_any_call() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no call expected")

    with pytest.raises(SynthesisError, match="characters"):
        await OpenAITTSClient(_http(handler)).synthesize(_speech("x" * (MAX_SPEECH_CHARACTERS + 1)))


# ── Selection ──────────────────────────────────────────────────────────────


def test_openai_is_selected_by_the_env_switches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "sk-a")
    monkeypatch.setenv("TTS_PROVIDER", "openai")
    monkeypatch.setenv("TTS_API_KEY", "sk-b")
    monkeypatch.delenv("LLM_FALLBACK_PROVIDER", raising=False)

    llm_client = llm.client_from_env({})
    tts_client = tts.client_from_env()

    assert isinstance(llm_client, OpenAILLMClient)
    assert llm_client.http.api_key == "sk-a"
    assert isinstance(tts_client, OpenAITTSClient)
    assert tts_client.http.api_key == "sk-b"


@pytest.mark.parametrize(("switch", "key"), [("LLM", "LLM_API_KEY"), ("TTS", "TTS_API_KEY")])
def test_a_missing_key_is_a_configuration_error(
    monkeypatch: pytest.MonkeyPatch, switch: str, key: str
) -> None:
    monkeypatch.setenv(f"{switch}_PROVIDER", "openai")
    monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("LLM_FALLBACK_PROVIDER", raising=False)

    expected = llm.ProviderNotConfiguredError if switch == "LLM" else tts.ProviderNotConfiguredError
    with pytest.raises(expected, match=key):
        llm.client_from_env({}) if switch == "LLM" else tts.client_from_env()

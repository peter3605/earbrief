"""The LLM boundary holds, and the fake fails loudly rather than improvising."""

from __future__ import annotations

import math

import pytest

from earbrief.llm import (
    DEFAULT_TOKEN_CAP,
    EMBEDDING_DIMS,
    BudgetExhaustedError,
    Completion,
    FakeLLMClient,
    LLMClient,
    LLMRequest,
    OfflineLLMClient,
    ProviderNotConfiguredError,
    TokenBudget,
    client_from_env,
)

pytestmark = pytest.mark.anyio


async def test_fake_satisfies_the_protocol() -> None:
    client: LLMClient = FakeLLMClient(["hi"])

    assert isinstance(client, LLMClient)
    assert await client.complete(LLMRequest(model="small", prompt="p")) == Completion("hi")


async def test_replies_come_back_in_order_and_requests_are_recorded() -> None:
    client = FakeLLMClient(["first", Completion("second", input_tokens=9, output_tokens=3)])

    first = await client.complete(LLMRequest(model="small", prompt="a", system="s"))
    second = await client.complete(LLMRequest(model="large", prompt="b"))

    assert (first.text, second.text) == ("first", "second")
    assert (second.input_tokens, second.output_tokens) == (9, 3)
    assert [r.model for r in client.requests] == ["small", "large"]
    assert client.requests[0].system == "s"


async def test_running_out_of_replies_raises_instead_of_inventing_one() -> None:
    client = FakeLLMClient(["only one"])
    await client.complete(LLMRequest(model="small", prompt="a"))

    with pytest.raises(AssertionError, match="2 calls but was given 1 replies"):
        await client.complete(LLMRequest(model="small", prompt="b"))


async def test_a_callable_reply_can_echo_the_prompt() -> None:
    client = FakeLLMClient([lambda request: request.prompt.upper()])

    completion = await client.complete(LLMRequest(model="small", prompt="echo"))

    assert completion.text == "ECHO"


async def test_fake_embeddings_are_deterministic_unit_vectors() -> None:
    client = FakeLLMClient()

    first = await client.embed(["a", "b"], model="embed")
    second = await client.embed(["a"], model="embed")

    assert len(first.vectors[0]) == EMBEDDING_DIMS
    assert first.vectors[0] == second.vectors[0]
    assert first.vectors[0] != first.vectors[1]
    assert math.isclose(sum(x * x for x in first.vectors[0]), 1.0)
    assert client.calls == 2


def test_the_budget_is_checked_before_and_charged_after() -> None:
    budget = TokenBudget(limit=100)
    budget.check()
    budget.charge(150)

    assert budget.exhausted
    with pytest.raises(BudgetExhaustedError, match="150 of 100"):
        budget.check()


def test_the_budget_reads_its_cap_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_TOKEN_CAP", "1234")
    assert TokenBudget.from_env().limit == 1234
    monkeypatch.delenv("LLM_TOKEN_CAP")
    assert TokenBudget.from_env().limit == DEFAULT_TOKEN_CAP


async def test_the_offline_client_routes_by_task_and_refuses_unknown_tasks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    client = client_from_env({"normalize": lambda request: "ok"})

    assert isinstance(client, OfflineLLMClient)
    reply = await client.complete(LLMRequest(model="m", prompt="p", task="normalize"))
    assert reply.text == "ok"
    assert reply.input_tokens > 0
    with pytest.raises(LookupError, match="script"):
        await client.complete(LLMRequest(model="m", prompt="p", task="script"))


@pytest.mark.parametrize("provider", ["", "anthropic"])
def test_no_provider_is_ever_guessed(monkeypatch: pytest.MonkeyPatch, provider: str) -> None:
    monkeypatch.setenv("LLM_PROVIDER", provider)

    with pytest.raises(ProviderNotConfiguredError):
        client_from_env({})

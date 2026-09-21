"""The LLM boundary holds, and the fake fails loudly rather than improvising."""

from __future__ import annotations

import pytest

from earbrief.llm import Completion, FakeLLMClient, LLMClient, LLMRequest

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

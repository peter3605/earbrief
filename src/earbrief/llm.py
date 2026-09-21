"""The LLM boundary.

Provider-specific code lives behind :class:`LLMClient` so a swap is a config
change (design section 14). Two stages call it: normalize, with a small model
over ~150 items, and script, with a larger one. The model is therefore a
per-call argument, not a property of the client.

:class:`FakeLLMClient` is the only implementation in the tree today. Tests bind
to it so the suite can never spend money.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class Completion:
    """One model response, with the token counts the cost model needs.

    Section 13 budgets the run per day, which is only auditable if usage is
    reported at the boundary rather than estimated after the fact.
    """

    text: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class LLMRequest:
    model: str
    prompt: str
    system: str | None = None
    max_output_tokens: int = 1024


@runtime_checkable
class LLMClient(Protocol):
    """Anything that can turn an :class:`LLMRequest` into a :class:`Completion`."""

    async def complete(self, request: LLMRequest) -> Completion: ...


class FakeLLMClient:
    """A scripted :class:`LLMClient` that records what it was asked.

    Replies are returned in order. Running past the end raises rather than
    inventing a response, so a test that makes an unexpected call fails loudly
    instead of passing on a silent default.
    """

    def __init__(self, replies: Sequence[str | Completion] = ()) -> None:
        self._replies = [
            reply if isinstance(reply, Completion) else Completion(reply) for reply in replies
        ]
        self.requests: list[LLMRequest] = []

    async def complete(self, request: LLMRequest) -> Completion:
        self.requests.append(request)
        if len(self.requests) > len(self._replies):
            raise AssertionError(
                f"FakeLLMClient got {len(self.requests)} calls but was given "
                f"{len(self._replies)} replies; last prompt: {request.prompt!r}"
            )
        return self._replies[len(self.requests) - 1]

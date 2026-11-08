"""The LLM boundary.

Provider-specific code lives behind :class:`LLMClient` so a swap is a config
change (design section 14). Two stages call it: normalize, with a small model
over ~150 items, and script, with a larger one. The model is therefore a
per-call argument, not a property of the client.

Normalize also embeds each item (``title + summary``) once it is extracted, so
the boundary carries embeddings too. ``items.embedding`` is ``vector(1536)``,
which fixes :data:`EMBEDDING_DIMS` for whichever provider is chosen.

No live provider is in the tree yet: the accounts do not exist (EAR-01), and the
live client arrives with the first real run (EAR-34). What is here:

- :class:`FakeLLMClient` — scripted replies for tests, so the suite can never
  spend money.
- :class:`OfflineLLMClient` — what ``LLM_PROVIDER=fake`` selects. Each stage
  registers a deterministic responder for its task, so a stage's command runs
  end to end against a real database with no network.
- :class:`TokenBudget` — the per-run cap. One budget is shared by every call in
  a run, and a stage stops when it is spent rather than overspending.
"""

from __future__ import annotations

import hashlib
import math
import os
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

#: The width of ``items.embedding`` and ``stories.embedding``.
EMBEDDING_DIMS = 1536

#: Tokens one run may spend across every LLM call, unless overridden. About
#: ten times the expected normalize + script spend (design section 13), so it
#: stops a runaway loop without ever biting a normal night.
DEFAULT_TOKEN_CAP = 400_000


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
    #: Which stage is asking ("normalize", "script"). Providers ignore it; the
    #: offline client routes on it.
    task: str = ""


@dataclass(frozen=True)
class Embeddings:
    """One vector per input text, in input order."""

    vectors: list[list[float]]
    input_tokens: int = 0


@runtime_checkable
class LLMClient(Protocol):
    """Anything that can complete a prompt and embed text."""

    async def complete(self, request: LLMRequest) -> Completion: ...

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings: ...


class BudgetExhaustedError(RuntimeError):
    """Raised by :meth:`TokenBudget.check` once the run's cap is spent."""


@dataclass
class TokenBudget:
    """Tokens left for this run.

    Checked before a call and charged after it. A call cannot be priced in
    advance, so the cap can be overshot by at most one call — which is why the
    check happens before every call, not once per stage.
    """

    limit: int
    used: int = 0

    @classmethod
    def from_env(cls) -> TokenBudget:
        return cls(limit=int(os.environ.get("LLM_TOKEN_CAP") or DEFAULT_TOKEN_CAP))

    @property
    def exhausted(self) -> bool:
        return self.used >= self.limit

    def check(self) -> None:
        if self.exhausted:
            raise BudgetExhaustedError(f"token cap reached: {self.used} of {self.limit} used")

    def charge(self, tokens: int) -> None:
        self.used += tokens


def fake_embedding(text: str, dims: int = EMBEDDING_DIMS) -> list[float]:
    """A deterministic unit vector derived from ``text``.

    Equal texts give equal vectors and different texts give near-orthogonal
    ones, which is all the fake path needs.
    """
    rng = random.Random(hashlib.sha256(text.encode()).digest())
    raw = [rng.gauss(0.0, 1.0) for _ in range(dims)]
    norm = math.sqrt(sum(x * x for x in raw))
    return [x / norm for x in raw]


def _approx_tokens(text: str) -> int:
    # About four characters a token for English. Only used where no provider
    # reports real counts, so the budget is still exercised offline.
    return max(1, len(text) // 4)


Reply = str | Completion | Callable[[LLMRequest], "str | Completion"]


class FakeLLMClient:
    """A scripted :class:`LLMClient` that records what it was asked.

    Replies are returned in order. A reply may be a callable, for a test that
    has to echo something from the prompt (a database id it could not know when
    it wrote the reply). Running past the end raises rather than inventing a
    response, so a test that makes an unexpected call fails loudly instead of
    passing on a silent default.

    Embeddings are unscripted: :func:`fake_embedding` of each text.
    """

    def __init__(self, replies: Sequence[Reply] = ()) -> None:
        self._replies = list(replies)
        self.requests: list[LLMRequest] = []
        self.embed_requests: list[list[str]] = []

    async def complete(self, request: LLMRequest) -> Completion:
        self.requests.append(request)
        if len(self.requests) > len(self._replies):
            raise AssertionError(
                f"FakeLLMClient got {len(self.requests)} calls but was given "
                f"{len(self._replies)} replies; last prompt: {request.prompt!r}"
            )
        reply = self._replies[len(self.requests) - 1]
        if callable(reply):
            reply = reply(request)
        return reply if isinstance(reply, Completion) else Completion(reply)

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        self.embed_requests.append(list(texts))
        return Embeddings(
            vectors=[fake_embedding(t) for t in texts],
            input_tokens=sum(_approx_tokens(t) for t in texts),
        )

    @property
    def calls(self) -> int:
        """Completions plus embedding calls: everything a provider would bill."""
        return len(self.requests) + len(self.embed_requests)


@dataclass
class OfflineLLMClient:
    """Deterministic answers with no network, for ``LLM_PROVIDER=fake``.

    Each stage registers a responder for its ``task``. A request for a task with
    no responder raises: an offline run must never quietly produce output a
    stage did not ask for.
    """

    responders: Mapping[str, Callable[[LLMRequest], str]]
    requests: list[LLMRequest] = field(default_factory=list)

    async def complete(self, request: LLMRequest) -> Completion:
        self.requests.append(request)
        try:
            responder = self.responders[request.task]
        except KeyError:
            raise LookupError(
                f"OfflineLLMClient has no responder for task {request.task!r}"
            ) from None
        text = responder(request)
        return Completion(
            text,
            input_tokens=_approx_tokens((request.system or "") + request.prompt),
            output_tokens=_approx_tokens(text),
        )

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        return Embeddings(
            vectors=[fake_embedding(t) for t in texts],
            input_tokens=sum(_approx_tokens(t) for t in texts),
        )


class ProviderNotConfiguredError(RuntimeError):
    """``LLM_PROVIDER`` is unset or names a provider with no client yet."""


def client_from_env(responders: Mapping[str, Callable[[LLMRequest], str]]) -> LLMClient:
    """The client ``LLM_PROVIDER`` selects.

    There is deliberately no default. A missing setting falling back to the fake
    would publish a fabricated episode; falling back to a live provider would
    spend money nobody approved.
    """
    provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if provider == "fake":
        return OfflineLLMClient(responders)
    if not provider:
        raise ProviderNotConfiguredError(
            "LLM_PROVIDER is not set. Use LLM_PROVIDER=fake to run offline."
        )
    raise ProviderNotConfiguredError(
        f"LLM_PROVIDER={provider!r} has no client yet; the live client lands with "
        "EAR-34 once the provider accounts exist (EAR-01). Use LLM_PROVIDER=fake."
    )

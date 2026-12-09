"""The record-missing-only mode of the script-regression recorder (EAR-B33).

Covers:
- MissingOnlyLLMClient: replays recorded replies, records only calls with no reply.
- Loading base calls and keying prompts by hash.
- The recorder_for wiring of the mode.
- scripts/record-replies.sh passing shellcheck (skipped locally if absent, fails in CI).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import anyio
import pytest

import test_script_regression as mod
from earbrief.judge import THRESHOLD, JudgeConfig
from earbrief.llm import Completion, Embeddings, LLMRequest
from earbrief.script import DEFAULT_VOICE_PATH, ScriptConfig
from test_script_regression import (
    MissingOnlyLLMClient,
    Payload,
    RecordingLLMClient,
    ReplayLLMClient,
    load_base_calls,
    prompt_key,
    recorder_for,
)


def req(prompt: str, *, task: str = "script", model: str = "m1") -> LLMRequest:
    return LLMRequest(task=task, model=model, system="sys", prompt=prompt, max_output_tokens=100)


def entry(request: LLMRequest, text: str) -> dict[str, Any]:
    return {
        "task": request.task,
        "model": request.model,
        "prompt_sha256": prompt_key(request),
        "input_tokens": 7,
        "output_tokens": 3,
        "text": text,
    }


class FakeInner:
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    async def complete(self, request: LLMRequest) -> Completion:
        self.requests.append(request)
        return Completion(f"live:{request.prompt}", input_tokens=1, output_tokens=2)

    async def embed(self, texts: Any, *, model: str) -> Embeddings:
        raise AssertionError("no embeddings")


def run(client: Any, *requests: LLMRequest) -> list[str]:
    async def go() -> list[str]:
        return [(await client.complete(r)).text for r in requests]

    return anyio.run(go)


def payload() -> Payload:
    return Payload(name="demo", episode_date=dt.date(2026, 12, 9), picks=[], yesterday=[])


def test_a_matching_call_is_answered_from_the_recording() -> None:
    a = req("a")
    inner = FakeInner()
    client = MissingOnlyLLMClient(inner, [entry(a, "recorded")])
    assert run(client, a) == ["recorded"]
    assert inner.requests == []
    assert (client.replayed, client.live) == (1, 0)


@pytest.mark.parametrize(
    "later",
    [req("changed"), req("a", model="m2"), req("a", task="judge")],
    ids=["prompt", "model", "task"],
)
def test_a_call_that_differs_goes_live(later: LLMRequest) -> None:
    inner = FakeInner()
    client = MissingOnlyLLMClient(inner, [entry(req("a"), "recorded")])
    assert run(client, later) == [f"live:{later.prompt}"]
    assert inner.requests == [later]


def test_a_call_past_the_end_goes_live() -> None:
    a, b = req("a"), req("b")
    inner = FakeInner()
    client = MissingOnlyLLMClient(inner, [entry(a, "recorded")])
    assert run(client, a, b) == ["recorded", "live:b"]
    assert inner.requests == [b]


def test_a_call_never_matches_an_entry_elsewhere() -> None:
    a, b = req("a"), req("b")
    inner = FakeInner()
    client = MissingOnlyLLMClient(inner, [entry(a, "ra"), entry(b, "rb")])
    # b first: the cursor entry is a, so b goes live; then the cursor is on b but a is asked.
    assert run(client, b, a) == ["live:b", "live:a"]


def test_the_saved_recording_is_the_calls_made_and_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b, c, unused = req("a"), req("b"), req("c"), req("z")
    base = [entry(a, "ra"), entry(b, "old-b"), entry(c, "rc"), entry(unused, "rz")]
    inner = FakeInner()
    client = MissingOnlyLLMClient(inner, base)
    changed_b = req("b2")
    # a replays, b2 goes live (cursor on old b), c matches base[2] at the cursor.
    assert run(client, a, changed_b, c) == ["ra", "live:b2", "rc"]
    assert client.calls[0] == base[0] and client.calls[2] == base[2]
    assert len(client.calls) == 3  # the unused entry is dropped

    config = ScriptConfig(
        model="m1",
        length_budget_s=60,
        voice_path=DEFAULT_VOICE_PATH,
        ranking_path=ScriptConfig.from_env().ranking_path,
        judge=JudgeConfig(model="j1", threshold=THRESHOLD),
    )
    monkeypatch.setattr(mod, "REPLIES", tmp_path)
    path = client.save(payload(), config)
    document = json.loads(path.read_text("utf-8"))
    assert document["calls"] == client.calls
    replay = ReplayLLMClient(path)
    assert run(replay, a, changed_b, c) == ["ra", "live:b2", "rc"]
    replay.check_used_up()


def test_a_missing_base_file_sends_every_call_live(tmp_path: Path) -> None:
    assert load_base_calls(tmp_path / "none.json") == []
    inner = FakeInner()
    client = MissingOnlyLLMClient(inner, load_base_calls(tmp_path / "none.json"))
    assert run(client, req("a"), req("b")) == ["live:a", "live:b"]
    assert len(inner.requests) == 2


def test_the_env_value_picks_the_recorder() -> None:
    inner = FakeInner()
    p = payload()
    one = recorder_for(inner, p, "1")
    assert type(one) is RecordingLLMClient
    assert recorder_for(inner, p, None) is None
    assert recorder_for(inner, p, "") is None
    assert isinstance(recorder_for(inner, p, "missing"), MissingOnlyLLMClient)
    # mode 1 sends every call live even when a recording would match
    a = req("a")
    run(one, a)
    assert inner.requests == [a]


@pytest.mark.parametrize("value", ["0", "yes", "MISSING", "missing-only", "true"])
def test_any_other_value_means_no_recorder(value: str) -> None:
    assert recorder_for(FakeInner(), payload(), value) is None


def test_missing_mode_reads_the_payloads_own_recording_as_its_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = req("a"), req("b", task="judge", model="j1")
    monkeypatch.setattr(mod, "REPLIES", tmp_path)
    document = {"payload": "demo.json", "calls": [entry(a, "ra"), entry(b, "old-judge")]}
    (tmp_path / "demo.json").write_text(json.dumps(document), "utf-8")
    inner = FakeInner()

    client = recorder_for(inner, payload(), "missing")

    assert isinstance(client, MissingOnlyLLMClient)
    changed_judge = req("b-new", task="judge", model="j1")
    assert run(client, a, changed_judge) == ["ra", "live:b-new"]
    assert inner.requests == [changed_judge]
    assert "missing-only demo: 1 replayed, 1 live" in client.summary(payload())


def test_a_replayed_entry_is_not_aliased_to_the_base() -> None:
    a = req("a")
    base = [entry(a, "ra")]
    client = MissingOnlyLLMClient(FakeInner(), base)
    run(client, a)
    client.calls[0]["text"] = "mutated"
    assert base[0]["text"] == "ra"


def test_record_replies_script_passes_shellcheck() -> None:
    tool = shutil.which("shellcheck")
    if tool is None:
        if os.environ.get("CI"):
            pytest.fail("CI must lint record-replies.sh; shellcheck is missing")
        pytest.skip("shellcheck is not installed")
    script = Path(__file__).resolve().parents[1] / "scripts" / "record-replies.sh"
    result = subprocess.run([tool, str(script)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr

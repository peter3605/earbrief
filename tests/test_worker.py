"""The pipeline's shape is fixed by design section 7."""

from __future__ import annotations

import pytest

from earbrief.llm import FakeLLMClient
from earbrief.tts import FakeTTSClient
from earbrief.worker import STAGES, run_pipeline

pytestmark = pytest.mark.anyio


def test_stages_are_the_seven_in_design_order() -> None:
    assert STAGES == (
        "ingest",
        "normalize",
        "cluster",
        "rank",
        "script",
        "tts",
        "publish",
    )


async def test_run_pipeline_reports_the_stages_it_ran() -> None:
    result = await run_pipeline(llm=FakeLLMClient(), tts=FakeTTSClient())

    assert result.stages_run == STAGES


async def test_run_pipeline_spends_nothing_while_the_stages_are_empty() -> None:
    llm, tts = FakeLLMClient(), FakeTTSClient()

    await run_pipeline(llm=llm, tts=tts)

    assert llm.requests == []
    assert tts.requests == []

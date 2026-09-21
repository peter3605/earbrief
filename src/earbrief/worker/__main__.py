"""Entry point for the ``worker`` console script."""

from __future__ import annotations

import anyio

from earbrief.llm import FakeLLMClient
from earbrief.tts import FakeTTSClient
from earbrief.worker.pipeline import PipelineResult, run_pipeline


async def _run() -> PipelineResult:
    # Real providers arrive with the stages that need them; until then the
    # entry point is wired to fakes so running it cannot spend money.
    return await run_pipeline(llm=FakeLLMClient(), tts=FakeTTSClient())


def main() -> None:
    result = anyio.run(_run)
    print(f"pipeline finished: {len(result.stages_run)} stages")


if __name__ == "__main__":
    main()

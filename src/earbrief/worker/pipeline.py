"""The seven-stage run, named but not yet implemented.

Design section 7 fixes both the stages and their order. Naming them here means
later stories fill in a slot rather than deciding the shape again, and the
ordering is asserted by a test from the first commit.
"""

from __future__ import annotations

from dataclasses import dataclass

from earbrief.llm import LLMClient
from earbrief.tts import TTSClient

STAGES: tuple[str, ...] = (
    "ingest",
    "normalize",
    "cluster",
    "rank",
    "script",
    "tts",
    "publish",
)


@dataclass(frozen=True)
class PipelineResult:
    """What one nightly run did. Counts stay zero until the stages land."""

    stages_run: tuple[str, ...]
    items_ingested: int = 0
    segments_published: int = 0


async def run_pipeline(llm: LLMClient, tts: TTSClient) -> PipelineResult:
    """Run the pipeline end to end.

    Both clients are passed in rather than constructed, which is what lets the
    tests bind fakes and what lets the provider be a config change.
    """
    return PipelineResult(stages_run=STAGES)

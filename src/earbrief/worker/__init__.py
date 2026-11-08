"""The nightly pipeline: ingest, normalize, cluster, rank, script, TTS, publish.

:func:`run_pipeline` wires the stage modules into one resumable run, and
``python -m earbrief.run`` (the ``worker`` entry point) is its command.
"""

from earbrief.worker.pipeline import (
    STAGES,
    PipelineConfig,
    PipelineError,
    PipelineResult,
    run_pipeline,
)

__all__ = ["STAGES", "PipelineConfig", "PipelineError", "PipelineResult", "run_pipeline"]

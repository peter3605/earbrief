"""The nightly pipeline: ingest, normalize, cluster, rank, script, TTS, publish.

The stages themselves land in later stories; this package exists now so the
``worker`` entry point and the one image that carries it are real.
"""

from earbrief.worker.pipeline import STAGES, PipelineResult, run_pipeline

__all__ = ["STAGES", "PipelineResult", "run_pipeline"]

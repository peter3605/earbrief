"""Entry point for the ``worker`` console script: the daily run."""

from __future__ import annotations

import sys

from earbrief.run import main as run_main


def main() -> None:
    # No provider is defaulted: the run refuses to start without LLM_PROVIDER
    # and TTS_PROVIDER, so the worker cannot spend money nobody configured.
    sys.exit(run_main())


if __name__ == "__main__":
    main()

# Earbrief

A personal, automatically generated daily podcast. Every morning a scheduled job reads a curated allowlist of credible news sources, picks the stories most relevant to me, writes a grounded script, voices it, and publishes it to a private RSS feed that any podcast app can subscribe to. It learns from which segments I finish or skip, and from preferences I type in plain English.

See `docs/DESIGN.md` for the full design.

## Development

Requires [uv](https://docs.astral.sh/uv/). The Python version comes from
`requires-python`, so uv fetches 3.12 regardless of what is on your PATH.

```sh
uv sync          # create the venv and install everything
uv run ruff check .      # lint
uv run ruff format --check .
uv run pytest            # tests
```

Two entry points ship from the one package:

```sh
uv run worker    # the nightly pipeline
uv run web       # the RSS/audio service, on $PORT (default 8000)
```

Provider code sits behind `LLMClient` (`src/earbrief/llm.py`) and `TTSClient`
(`src/earbrief/tts.py`). Tests bind the fakes in those modules, so the suite
never makes a paid API call.

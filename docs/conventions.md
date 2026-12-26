# Conventions

How code in this repo is laid out and written, for the agent loop and anyone else. Follow the
nearest existing module before inventing a pattern. The orchestrator may extend this file; record
why in `docs/decisions/`.

## Layout

| Path | What goes there |
|---|---|
| `src/earbrief/<module>.py` | One module per concern (`rank.py`, `profile.py`). Rules live in pure functions that take what they need; I/O and wiring stay thin around them. Each module starts with a docstring that says what it does, why, and which design section and story it serves. |
| `src/earbrief/web/app.py` | Routes only: parse the request, check the credential, call a module, render. Account, topic, rating and onboarding logic go in their own modules so the iOS API (EAR-B26) can call the same functions. |
| `src/earbrief/web/templates/` | Jinja templates, autoescaped. After EAR-57 every page extends the base template and uses the shared stylesheet (plus its area's own, decision 0033) in `web/static/`. Server-rendered, HTMX where it helps; no SPA, no JS build step. |
| `src/earbrief/worker/` | The morning pipeline's wiring. New best-effort steps follow the pattern of sessionize and the profile update in `run.py`: their own transaction, lock and statement timeouts, and a failure logged, not raised. |
| `migrations/versions/NNNN_<name>.py` | One Alembic revision per change, numbered in sequence, with a docstring like `0017_listeners.py`: what it adds and why. Additive, with defaults that keep existing rows valid, and a working `downgrade`. |
| `tests/test_<module>.py` | Tests for a module, with a docstring listing what they cover. Database tests use the `conn` fixture from `tests/conftest.py`, which rolls back. |
| `tests/test_<module>_more.py`, `tests/<name>_support.py` | When one test file outgrows a shard's 240 s (EAR-69b), its tests split into `test_<module>.py` and `test_<module>_more.py`, with shared helpers in a `_support.py` module (no tests in it). New tests go next to their siblings. |
| `config/*.yaml` | Checked-in configuration (sources, ranking, topics). Secrets never. |
| `prompts/` | Prompt text the model sees. A change here means re-recording script-regression replies. |
| `eval/` | Offline evaluation (replay, labelled samples). |
| `docs/specs/`, `docs/decisions/`, `docs/checklists/` | Written by the orchestrator (see `CLAUDE.md`). |
| `ios/` | The iOS app (EAR-B27 on): an XcodeGen `project.yml`, SwiftUI sources, unit tests, and `scripts/ios-test.sh` to build and test it on a simulator. |

## Code

- Python 3.12, `from __future__ import annotations`, type hints on every function.
- `ruff check` and `ruff format` as configured in `pyproject.toml` (line length 100).
- Comments and docstrings say why, not what. Cite the design section or story ID when a choice
  comes from one.
- Settings are environment variables read in one place per module (`from_env`), each with a safe
  default, and each listed in the README's settings table. Unset must mean "off" or "as before".
- Time and randomness are injected (`now=`, `rng=`) so tests can fix them.
- SQL through SQLAlchemy `text()` with bound parameters, as the existing modules do. Every query on
  per-listener data has a `listener_id` condition.
- Every engine the web app or an admin command creates sets `hide_parameters=True`: SQL
  parameters hold emails and token hashes, and a database error must not print them (EI-8,
  decision 0006).
- Network calls go through `httpx` clients that tests replace with a mock transport.
- No new dependencies (Python or JavaScript) without Peter.

## Tests

- Every "Done when" item has a test that would fail if the behaviour were wrong.
- No network, no provider keys, no sleeps. Fake providers (`LLM_PROVIDER=fake`, `TTS_PROVIDER=fake`
  set inside the test), recorded replies, mocked HTTP, an injected clock.
- Run everything through `scripts/test.sh`, which runs what CI runs against the loop's database with
  skips turned into failures.
- Private routes get a test for the wrong credential, the missing credential and another listener's
  credential, each a 404.

## README

Every new command, route, page, table or setting gets an entry in the matching README section, in
the existing style: what it does, the reasons that are not obvious, and the test command that
covers it. The case study at the top changes only in stories that ask for it.

## Git (the loop)

- The loop works on `loop/public` in the `~/Repos/earbrief-loop` worktree. One commit per story:
  `EAR-NN: <story title>`. Only the orchestrator commits and pushes, and only to `loop/public`.
- Peter merges to `main`, which deploys. Nothing in the loop merges.

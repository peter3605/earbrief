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

### The database

Postgres with pgvector, in Docker. It publishes on **5433**, not 5432, to stay
out of the way of any Postgres you already run.

```sh
docker compose up -d db          # start it
uv run alembic upgrade head      # create the schema
uv run pytest tests/test_schema.py
```

The schema is design section 6, written by hand in `migrations/versions/` —
there are no ORM models yet, so autogenerate is deliberately not wired up.
`raw_items` is append-only: it is the substrate offline replay reads, and
everything downstream is derivable from it only while nothing rewrites it.

The DSN comes from `DATABASE_URL`, defaulting to the compose database (see
`src/earbrief/db.py`). Without a reachable database the schema tests skip
locally and fail in CI, so a green CI run always means they really ran.

### Stage 1 — ingest

`src/earbrief/ingest.py` fetches every enabled feed and writes `raw_items`. It
sends the `ETag`/`Last-Modified` the source last gave us, so an unchanged feed
costs one 304 and no parsing; inserts go through `ON CONFLICT DO NOTHING`, so a
re-run inserts nothing rather than erroring.

A failed fetch is a return value, not an exception — that is what keeps one dead
source from taking the run down with it. Five consecutive failures disable the
source (design section 11); a single success clears the streak.

It never fetches anything but the feed URL. No article scraping, by design
(section 7): a headline-only feed yields a thin item, and that is reflected in
ranking rather than papered over.

Which sources exist is not this module's business — it reads the `sources`
table. The allowlist is curated below; the email-in path for newsletters is a
separate story.

```sh
uv run pytest tests/test_ingest.py
```

The tests drive the real fetch code through an `httpx.MockTransport` over
trimmed recordings of real feeds in `tests/fixtures/`, so the conditional-GET
headers and the retry loop are exercised rather than stubbed. Nothing in the
suite touches the network.

### The source allowlist

`config/sources.yaml` is the hand-curated allowlist of design section 3: every
source with its `kind`, `class`, `trust_score` and `topics`. The header of the
file records the rules for adding one, the feeds that were tried and left out,
and the wire gap — AP and Reuters publish no official feed, so nothing is at
wire trust yet.

```sh
uv run python -m earbrief.sources check
```

fetches every enabled source once and exits 0 only if each returns a 200 that
parses to at least one item. It goes through ingest's own `new_client`,
`fetch_all` and `parse_feed`, so passing means ingest would get items from it
too. It also refuses an enabled `api` or `sitemap` source, which ingest would
otherwise skip without a word. The file is validated against the `sources`
table's constraints; the tests insert it into the real table to prove that.

Two entry points ship from the one package:

```sh
uv run worker    # the nightly pipeline
uv run web       # the RSS/audio service, on $PORT (default 8000)
```

Provider code sits behind `LLMClient` (`src/earbrief/llm.py`) and `TTSClient`
(`src/earbrief/tts.py`). Tests bind the fakes in those modules, so the suite
never makes a paid API call.

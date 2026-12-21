# Topic catalog

Story: EAR-51. Written 2026-12-02. Design: DESIGN.md §18.4. Decision: `docs/decisions/0005-topic-catalog.md`.
Consumers later: onboarding (EAR-58) and the account pages (EAR-60) store a listener's choices in
`listener_topics`, which references `topics.key`. That table is not built here.

## The file: `config/topics.yaml`

```yaml
topics:
  - key: nfl                      # snake_case, unique, stable: listener_topics stores it
    name: NFL                     # shown on the page; unique
    description: The NFL: games, trades, injuries and the league's business.
    sources: [ESPN NFL, Pro Football Talk, New York Post NFL, Baltimore Ravens]
  - key: dc_traffic_weather
    name: DC traffic and weather
    description: ...
    local: true                   # comes from live local data (local.py), not from outlets
    region: dc
    sources: []
  - key: ...
    beta: true                    # one primary source carries it (see Rules)
```

Fields: `key`, `name`, `description`, `sources` required; `region` (a lowercase word, today only
`dc`), `beta`, `local` and `hidden` (each default false) optional. Unknown keys are an error. File
order is the order the page shows.

## Rules (the loader enforces every one; a test runs the loader on the real file)

1. 15 to 25 topics. Keys unique and match the bandit's pattern `^[a-z0-9]+(_[a-z0-9]+)*$`; names
   unique.
2. `description` is one line, 1-200 characters. It is used as a profile seed statement, so it says
   what the topic covers in plain words, not marketing.
3. Every name in `sources` is a source in `config/sources.yaml` that is enabled and not
   `kind: email` (forwarded newsletters are private to their owner, EAR-50), nor `primary_only`
   unless the topic is `hidden` (EAR-70). A source may serve several topics.
4. **Outlets are counted by publisher** (decision 0001): a source counts as `publisher` if set,
   else its `name`, compared with the same normalisation cluster uses (`outlet_key`). Two feeds of
   one publisher are one outlet.
5. A topic that is not `beta`, `local` or `hidden` has **at least two independent outlets**.
6. A `beta` topic has **exactly one** outlet, and every one of its sources has `class: primary` and
   `trust_score >= SINGLE_SOURCE_MIN_TRUST` (imported from `eligibility`, 0.85 today; never a copied
   number). A topic with two or more outlets is not `beta`.
7. A `local` topic has no sources and has a `region`. It describes the local segment (traffic and
   weather from `local.py`), which never goes through the single-source rule.
8. Region-specific topics carry `region`: at least "DC local news" (`dc_local`) and "DC traffic and
   weather" (`dc_traffic_weather`), both `region: dc`. Region topics are opt-in (onboarding shows
   them under their own heading; EAR-58).
9. A `hidden` topic (EAR-70) is neither `beta` nor `local`. It has too few outlets every listener
   may hear, so rules 5 and 6 do not apply. It keeps its place, its key and the sources it waits
   for, and counts toward rule 1. Sync stores it with `enabled = false`, so no page offers it.
   The recount is in `docs/source-terms.md`.

Errors name the topic and the rule, like `sources.py`'s.

## Code

- `src/earbrief/topics.py`: `Topic` (frozen dataclass of the fields above), `TopicsError`,
  `DEFAULT_PATH` (`config/topics.yaml`), `parse_topics(data, sources) -> list[Topic]` and
  `load_topics(path=None, sources=None) -> list[Topic]` (sources default to `sources.load_sources()`),
  `outlets(topic, sources) -> set[str]`, and `sync_topics(conn, topics) -> SyncResult`.
- `python -m earbrief.sources sync` loads topics after sources, in the same transaction, from
  `--topics PATH` (default `config/topics.yaml`). If the file does not exist, topics are skipped
  with one log line (EI-11). An invalid topics file makes `sync` exit 2 with the error, like an
  invalid sources file, and changes nothing.
- The morning run's own source sync (wherever it calls `sync_sources`) also loads topics, but a
  topics error there is logged and the run goes on without touching `topics` (the catalog does not
  feed the episode yet; EI-11).
- `python -m earbrief.sources check` prints each source's newest entry age and gains
  `--max-age-days N` (default: off, behaviour as today). With it, a source whose newest dated entry is
  older than N days, or that has no dated entry, fails.

## Tables (one migration)

- `topics`: `key text PRIMARY KEY` (same CHECK as `bandit_arms.topic`), `name text NOT NULL UNIQUE`,
  `description text NOT NULL`, `region text NULL`, `beta boolean NOT NULL DEFAULT false`,
  `local boolean NOT NULL DEFAULT false`, `position integer NOT NULL`, `enabled boolean NOT NULL
  DEFAULT true`.
- `topic_sources`: `topic_key text REFERENCES topics(key) ON DELETE CASCADE`, `source_id bigint
  REFERENCES sources(id) ON DELETE CASCADE`, primary key `(topic_key, source_id)`.
- Sync upserts topics by `key`, sets `position` from file order, replaces each topic's
  `topic_sources`, and sets `enabled = false` on topics missing from the file (never deletes: later
  `listener_topics` rows point at them). A second sync of the same file changes nothing.
- Nothing listener-specific: these are shared config tables (EI-7's deletion test is unaffected).

## New sources

The catalog may need feeds the allowlist lacks (health, climate, entertainment, a second outlet for
politics, science, tennis, F1). Each new source:

- is the publisher's own feed (the rules at the top of `config/sources.yaml`), and passes
  `sources check --max-age-days 14` from this machine;
- gets the class-default trust score (`sources.yaml` header: outlet 0.80, primary 0.90, wire 0.95),
  **proposed, not approved**: Peter approves scores in EAR-52;
- gets a row in `docs/source-terms.md` (the terms check): researched as in EAR-48 (WebFetch, quote
  under 15 words), and is added only if that row's recommendation is `keep`;
- uses a topic phrase from `config/interests.md`'s "## Topics" list (the source-topic vocabulary,
  which only tests read). New phrases may be added there, each with a spoken label in
  `config/sections.yaml`;
- is enabled. At most 15 new sources in this story: each adds items, and normalising them is a paid
  call every morning.

A feed tried and left out is recorded in the "Feeds tried and left out" comment in `sources.yaml`,
with the date and the reason.

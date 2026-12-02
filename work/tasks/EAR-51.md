# EAR-51: Build the topic catalog: topics each covered by at least two independent outlets

Story: https://www.notion.so/429074d920fe81b3860cdf30c3c54f06
Depends on: EAR-48 (done)

## Goal
A checked-in catalog of 15-25 topics a listener can pick from, each backed by at least two
independent enabled outlets (or `beta` with one strong primary source), loaded into the database by
the existing `sources sync`. Onboarding (EAR-58) and the account pages (EAR-60) build on it.

## Context to read
- `work/stories.md`, EAR-51: done-when and the notes (candidate topics, no aggregators).
- `docs/specs/topic-catalog.md`: **the contract**. File format, the eight rules, module API, tables,
  sync behaviour, `check --max-age-days`, and the rules for new sources. Build exactly this.
- `docs/decisions/0005-topic-catalog.md`: why it is shaped this way.
- `docs/decisions/0001-*.md`: outlets are counted per publisher.
- `docs/DESIGN.md` §3 (single-source rule) and §18.4 (topic catalog, `beta`).
- `src/earbrief/sources.py`: the pattern to follow (parse/validate/errors, `sync_sources` at ~:337,
  `check_sources` at ~:212, argparse at ~:469). `src/earbrief/cluster.py` `outlet_key` (~:90).
  `src/earbrief/eligibility.py` `SINGLE_SOURCE_MIN_TRUST`. `src/earbrief/worker/pipeline.py` ~:274
  (the morning run's `sync_sources` call).
- `config/sources.yaml` (header rules, trust defaults, "Feeds tried and left out"),
  `config/interests.md` "## Topics", `config/sections.yaml`.
- `docs/source-terms.md` and `tests/test_source_terms.py` (the terms check new sources must pass).
- `README.md`, section "The source allowlist": the section this task updates.

## What to build
1. **`src/earbrief/topics.py`** and **`config/topics.yaml`** as in the spec. Suggested catalog
   (adjust only where a rule cannot be met, and say so in the report): world, us_politics,
   dc_local (region dc), dc_traffic_weather (local, region dc), business_markets, tech, ai,
   cloud_software, science, health, climate, nfl, nba, mlb, nhl, soccer, f1, tennis, golf,
   entertainment. Where a topic lacks a second outlet today (us_politics, science, f1, tennis,
   golf) or has none (health, climate, entertainment), add sources as below or, if it qualifies,
   mark it `beta`; if neither works, leave the topic out and record why in the report (the total
   must stay 15-25).
2. **New sources** in `config/sources.yaml`, following the spec's "New sources" section: publisher's
   own feed, never an aggregator and never a host the file's comments already rejected; class-default
   trust (proposal, comment `# proposed, EAR-52` on each); a `config/interests.md` topic phrase (new
   phrases allowed, each with a `config/sections.yaml` label); a `docs/source-terms.md` row in file
   order with recommendation `keep`, researched with WebFetch as in EAR-48 (quote under 15 words);
   at most 15. Feeds tried and rejected go in the "Feeds tried and left out" comment with date and
   reason. Do not add a source whose terms row would not be `keep`.
   **You may** run `uv run python -m earbrief.sources check --max-age-days 14` (network reads of
   public feeds, no cost) and use WebFetch for feeds and terms pages. Nothing else on the network.
3. **Migration**: `topics` and `topic_sources` as in the spec, one Alembic revision after the
   current head, upgrade and downgrade.
4. **Sync**: `sources sync` loads topics in the same transaction (`--topics PATH`, default
   `config/topics.yaml`; missing file is skipped with one log line; invalid file exits 2, changes
   nothing). The morning run's sync loads topics too, but a topics error is logged and the run goes
   on. A successful topics sync logs one line starting `topics:` with the counts (loaded, disabled).
5. **`sources check`** prints each source's newest entry age and gains `--max-age-days N` (default
   off: exactly today's behaviour).
6. **Tests** (`tests/test_topics.py`, plus updates to `test_sources.py` / `test_source_terms.py` as
   needed): the real file loads; each rule has a failing case built from a small in-memory catalog
   (a non-beta topic with one outlet, two feeds of one publisher counting as one outlet, beta with
   two outlets, beta with a 0.80 or non-primary source, local with sources, unknown key, bad key
   pattern, duplicate key/name, multi-line description, disabled/email/unknown source, fewer than
   15 / more than 25); DC topics have `region: dc`; sync into the test DB is idempotent, sets
   position, replaces `topic_sources`, disables a dropped topic, and leaves everything unchanged
   on an invalid file; missing file is skipped; morning-run sync survives a broken topics file;
   `check --max-age-days` passes a fresh feed and fails a stale or undated one (MockTransport).
7. **`tests/test_source_terms.py`**: new rows will change what some of its frozen checks see (e.g.
   `test_method_matches_the_rows`, `_KNOWN_CANDIDATES`). Update those checks to describe the new
   table, keeping every check at least as strict; do not delete or loosen a check. If a check
   cannot be kept as strict, stop and report BLOCKED.
8. **README** "The source allowlist": the catalog file, its rules, the sync, `--max-age-days`.

## Out of scope
- `listener_topics`, onboarding, the account pages, seeding bandit arms from topics.
- Using the catalog to filter or rank stories. The episode is unchanged.
- Changing any existing source's trust score, class or enabled flag, or any threshold
  (`SINGLE_SOURCE_MIN_TRUST`, eligibility rules).
- Acting on EAR-48's `replace`/`ask permission` recommendations (Peter's, EAR-49). A topic may use a
  source whose row says `replace`; list such topics in the report.
- New dependencies.

## Done when
- [ ] `config/topics.yaml` has 15-25 topics meeting rules 1-8, checked by a test that loads the real
      file through `load_topics`.
- [ ] A non-beta topic with fewer than 2 outlets fails the loader and the test (two feeds of one
      publisher count as one).
- [ ] `dc_local` and `dc_traffic_weather` carry `region: dc`, checked by a test.
- [ ] Every new source has a `keep` row in `docs/source-terms.md`, the terms tests pass, and the
      report lists each new source with its `check --max-age-days 14` result line and proposed score.
- [ ] `sources sync` loads topics idempotently, disables dropped ones, exits 2 on an invalid file
      without changing anything, and skips a missing file; tested against the test DB.
- [ ] A broken topics file does not stop the morning run's sync of sources; tested.
- [ ] `sources check` without `--max-age-days` behaves as before (existing tests unchanged and
      passing); with it, stale and undated feeds fail; tested.
- [ ] Migration upgrades and downgrades on a database with rows (schema test).
- [ ] README "The source allowlist" updated.
- [ ] `scripts/test.sh` passes; the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md` by the orchestrator: approve or change the proposed trust
scores (EAR-52); after the first morning run with the new sources, check normalize cost and that
the episode did not drift; disable any new source you do not want in `sources.yaml`.

## Paid calls
none. (`sources check` and WebFetch are free network reads.)

## Invariants
- EI-1: the topic rules use `SINGLE_SOURCE_MIN_TRUST` and the publisher outlet count; no rule or
  threshold is changed.
- EI-3: tests use MockTransport and fixtures; no network in the suite.
- EI-7: new sources are feeds read as published; nothing scraped.
- EI-11: no topics file, or a broken one, leaves the morning run exactly as today.

## Changes

**2026-12-02, after test round 1 (orchestrator).**
- The NPR Science row's "Replace with: no candidate yet" and the matching test change are accepted.
  The candidate EAR-48 named (NASA) is now on the allowlist, and the tester's pin
  (`no candidate yet` rows are exactly ESPN NBA and NPR Science) holds the check to the same
  exactness on the new table. Logged for Peter in `work/BLOCKED.md`. Do not change either further.
- Fix round 1 (implementer), from `work/reports/EAR-51-test.md` "Beyond the brief":
  1. `sync_topics` must handle a name held by a topic that is disabled or being re-keyed, and two
     topics swapping names, without a UniqueViolation (for example, clear or rewrite names in an order
     that cannot collide, or free the names of topics missing from the file first). Add tests for
     re-keying a topic under the same name and for swapping two names. Any database error in the
     topics sync makes `sources sync` exit 2 with a one-line message and no change, not a
     traceback; the morning run logs it and goes on, as today.
  2. The `docs/source-terms.md` header still says no replacement candidate has been fetched or
     checked; say NASA (a candidate) was added in EAR-51 and keep the existing test phrases.

**2026-12-02, after review round 1 (orchestrator).** Tester round 2 PASS; review round 1 PASS with
one should-fix. Fix round 2 (implementer) is report-only, from `work/reports/EAR-51-review.md`:
fix round 1 overwrote `work/reports/EAR-51-impl.md`, so it no longer has the done-when list of new
sources. Add a `## New sources` section to that report: run
`uv run python -m earbrief.sources check --max-age-days 14` once and quote the NASA and FDA press
release result lines, each with "primary, proposed 0.90 (approved by Peter 2026-12-02)". Correct
"Tests whose expected result changed" to list the two changed tests in `tests/test_source_terms.py`.
Change no code, test, config or doc. Because nothing under test changes, this round goes straight to
the reviewer without another tester run.

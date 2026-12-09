# EAR-38: Let NFL, NBA and NHL stories pass the single-source rule with a second independent outlet

Story: https://www.notion.so/429074d920fe81b8a346f7fa033958e1
Depends on: EAR-39

## Goal
A game story only ESPN carries can never air: ESPN is an outlet at 0.80, below the 0.85 single-source
bar. Add at least one more independent US major-league sports outlet so the same game reported by
ESPN and the new outlet has `independent_source_count = 2` and is eligible. Corroboration is the
point of the rule; ESPN's score does not move.

## Context to read
- `config/sources.yaml`: the header's rules for adding a source (publisher's own feed only, no
  generators or aggregators, `kind: rss`), the sports section, and the comments listing feeds already
  tried and ruled out (CBS Sports: mostly betting; WTOP team feeds: stale; NBC Sports Washington and
  Monumental: empty). Do not re-propose those.
- `docs/DESIGN.md` §3: source classes and default trust scores (outlet 0.80).
- `src/earbrief/sources.py`: `check` and `sync` (the morning pipeline runs `sync` before ingest, so a
  merged entry is picked up with no manual step).
- `src/earbrief/cluster.py`: `independent_source_count` and the no-laundering rule (an item crediting
  another outlet counts as that outlet). An outlet that mostly republishes ESPN or AP copy under
  their credit does not add independence.
- `src/earbrief/eligibility.py` and `tests/test_eligibility.py`, `tests/test_cluster.py`,
  `tests/test_sources.py`: patterns for the new tests.
- `README.md`, "The source allowlist".

## What to build
- Find and verify, with plain HTTP fetches of public feeds (no paid calls), one or two US
  major-league sports outlets that are independent of ESPN (different publisher and owner; ESPN is
  Disney) and publish their own RSS/Atom feed with NFL game results. Prefer one that also covers the
  NBA and NHL. For each candidate record: the URL, HTTP status, entry count, newest entry's date
  (must be within the last 48 hours), whether entries cover NFL game results, and whether entries
  credit another outlet. Run `uv run python -m earbrief.sources check` with the new entry. Put
  candidates you tried and rejected, with the reason, in the sources.yaml comments like the existing
  ones.
- Add the chosen outlet(s) to `config/sources.yaml` in the sports section: `class: outlet`,
  `trust_score: 0.80` (the class default; this is a proposal Peter confirms in the PR, so put
  "proposed, EAR-38" in the comment next to it), topic `"US major-league sports: NFL, NBA, MLB, NHL"`.
- Update the sources.yaml comment block on team coverage (Capitals, Wizards) to say what the new
  outlet changes and what it does not.
- Tests: sync adds the new source; a cluster + eligibility test with an ESPN NFL item and an item from
  the new outlet about the same game gives one story with `independent_source_count = 2` that is
  eligible, and the same game from ESPN alone is `single_source`.
- If no candidate passes verification, stop and report BLOCKED with the list of what you tried; do
  not add a feed that fails the rules, and do not change ESPN's trust score.

## Out of scope
- Changing any trust score, threshold or the single-source rule (EI-1). Ingest changes (new kinds,
  sitemaps). Team-specific primary feeds. Anything against the production database.

## Done when
- [ ] `config/sources.yaml` has at least one new independent outlet meeting the rules, with the
      verification evidence in the impl report and rejected candidates in the file's comments.
- [ ] `uv run python -m earbrief.sources check` passes for the new entry (output in the impl report;
      it fetches the network and is run once by hand, not in the suite).
- [ ] A test in `tests/test_sources.py` (or the existing sync test) shows sync adds the new source by
      name, and a second sync changes nothing.
- [ ] A cluster + eligibility test with ESPN NFL and the new outlet on one game: one story,
      `independent_source_count = 2`, eligible; ESPN alone on that game is excluded as single-source.
- [ ] The existing allowlist tests (topics from the interests file, table constraints) pass with the
      new entry.
- [ ] README "The source allowlist" mentions the sports corroboration gap and how it is closed.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
- Confirm the proposed trust score in the PR.
- First Monday after deploy: `python -m earbrief.admin why --date <that Monday> --grep <a team>`
  shows at least one eligible NFL game story (added to `docs/checklists/after-merge.md`).

## Paid calls
none

## Invariants
- EI-1: credibility is code. No threshold or trust rule moves; the new score is the class default and
  flagged for Peter.
- EI-11: the morning run with the new source failing to fetch behaves as today (ingest's existing
  per-source failure handling); no new setting.

## Changes
Fix round 1 (tester FAIL, work/reports/EAR-38-test.md). Build `docs/decisions/0001-sources-have-a-publisher.md`:
- Migration `0019_source_publisher.py`: nullable `sources.publisher text`, working downgrade, upgrade
  over rows. `SourceSpec` gains optional `publisher`; `sources sync` writes it (and a second sync
  changes nothing); `sources check` unaffected.
- Set `publisher` in `config/sources.yaml` for every multi-feed publisher: ESPN (NFL, NBA, MLB, NHL,
  Soccer), New York Post (three), BBC (News World and the three Sport feeds), NPR (two), CNBC (two),
  and Pro Football Talk → "NBC Sports". Others stay unset.
- `cluster`: an item's origin is `outlet_key(cites_source or coalesce(publisher, name))`.
- The tester's two failing tests in `tests/test_eligibility.py` must pass unmodified: an item crediting
  "ESPN" does not corroborate ESPN NFL; one publisher across two of its feeds is one outlet. Add a
  cluster test: ESPN NFL + ESPN NBA on one story counts 1; a single-feed source with no publisher
  behaves as before.
- README: "The source allowlist" explains `publisher`; fix the case-study source count (36).
- `docs/checklists/after-merge.md` EAR-38 Monday item: the orchestrator adds `--grep <a team>`.

Fix round 2 (review CHANGES, work/reports/EAR-38-review.md; decision 0001 updated): resolve every
origin, credits included, through the publisher map as the review's "Fix for the implementer" and the
decision describe, so the count is the old key passed through a function. Add the review's tests (pure:
Pro Football Talk + a credit "Pro Football Talk" = 1, NPR News + a credit "NPR News" = 1; database path:
Pro Football Talk + a Post item crediting it is `single_source`). Existing ESPN, Post and AP tests pass
unmodified.

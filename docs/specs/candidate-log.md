# Candidate log: why each story was or was not picked

Serves EAR-39 (diagnosis from the command line), EAR-38's first-Monday check, EAR-66's admin view
and EAR-B30's "why this story" view. Design §7 stage 4.

## Table `candidate_outcomes` (migration 0018)

| Column | Type | Notes |
|---|---|---|
| `listener_id` | bigint NOT NULL | references `listeners(id)` |
| `episode_date` | date NOT NULL | |
| `story_id` | bigint NOT NULL | references `stories(id)` |
| `outcome` | text NOT NULL | one of the values below (CHECK constraint) |
| `score` | numeric NULL | the story's score under this listener's profile and rules, the same number `segments.predicted_score` records for a pick; NULL only when it cannot be computed |
| `position` | int NULL | the segment position, for `picked` and `exploration` only |
| `detail` | jsonb NOT NULL DEFAULT '{}' | small, optional context (e.g. the rule id for `preference_exclude`, the source for `source_cap`) |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

Primary key `(listener_id, episode_date, story_id)`. Index on `(listener_id, episode_date, score DESC)`.

## Outcomes

Exactly one per story in the day's candidate window (the stories the script stage loads for that
listener and date; not every story in the database).

| Outcome | Meaning | Decided by |
|---|---|---|
| `picked` | aired as a ranked segment | `rank.select` |
| `exploration` | aired as an exploration pick | `rank.select` / bandit |
| `single_source` | one source under the trust threshold | `eligibility.exclusion` |
| `recently_aired` | aired in the last 7 days and not a follow-up | `eligibility.exclusion` |
| `claim_type` | `speculation` or `not_news` (the claim type goes in `detail`) | `eligibility.exclusion` |
| `preference_exclude` | a listener's `exclude` rule | `preferences.excluded` |
| `source_cap` | eligible, but skipped while it outranked the next pick because its source had used its share of slots at that moment | `rank.select` |
| `analysis_cap` | eligible analysis story, skipped while it outranked the next pick because the one allowed was already taken | `rank.select` |
| `topic_floor` | passed over to reach the minimum number of topics | `rank.select` |
| `dropped_grounding` | picked, then dropped because its segment failed grounding | `script` |
| `dropped_script` | picked and sent to the model, but did not air for another reason (the reply failed validation or left it out) | `script` |
| `not_selected` | eligible and allowed, but scored below what was picked | `rank.select` |

The reasons come from the code that decides them (`eligibility.exclusion`, `rank.select`), returned
alongside their result, never re-derived afterwards. A story with several reasons gets the first in
the order eligibility → preference → selection.

Selection reasons (`source_cap`, `analysis_cap`, `topic_floor`) are recorded when the selection loop
skips the story, not inferred from the counters at the end. A story skipped by no rule and not
picked is `not_selected`; so is a normal pick later displaced by an exploration pick.

Known limitation: TTS can still drop a segment after the log is written; that story's row stays
`picked`. EAR-66 decides whether TTS updates the row (see `work/STATE.md`).

## Writing

- Written by the script stage once the episode's segments are final, in the same transaction:
  delete the `(listener_id, episode_date)` rows, then insert. Reading the day's segments, building the rows and writing them all happen under the savepoint. So re-running a date that may still be
  re-scripted writes the same rows, and a published date (which the script stage refuses) keeps
  its rows. Idempotent (EI-6).
- Written under a savepoint: a failure anywhere in building or writing the log is logged (with the listener id and date) and swallowed; the episode's
  segments still commit (EI-11).
- Every query has a `listener_id` condition (EI-4).

## Reading

`python -m earbrief.admin why --date YYYY-MM-DD [--listener NAME] [--grep TEXT]` prints one line per
story, best score first (NULL scores last): score, outcome, position, sources count, max trust,
topic and the canonical title. `--listener` defaults to the primary listener; `--grep` filters on
the title, case-insensitive. No rows for that date prints a one-line message and exits 0.
A module function (`candidates.for_day(conn, listener_id, date)`) returns the rows so EAR-66 and
EAR-B30 reuse it.

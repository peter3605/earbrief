# EAR-39: Record why each candidate story was left out of an episode

Story: https://www.notion.so/429074d920fe818b93e5d533ca494a31
Depends on: none

## Goal
Each script run stores, per listener and date, one row per candidate story with its score and its
outcome (picked, exploration, or why it was left out), and an admin command prints them. Today the
reasons are recomputed and lost, so diagnosing a missing story means reading code.

## Context to read
- `docs/specs/candidate-log.md`: the table, the outcome values, when rows are written, and the
  command. This is the contract; follow it.
- `docs/DESIGN.md` §7 stage 4: eligibility, score, MMR selection, episode policy.
- `src/earbrief/eligibility.py`: `exclusion()` already returns a reason; `eligible()` drops it.
- `src/earbrief/rank.py`: `select()` (around line 204) applies preference excludes, the source cap,
  the analysis limit and the topic floor, and `_with_exploration`. These are the reasons to return.
- `src/earbrief/script.py`: where `select` is called (around line 765) and where a segment dropped by
  grounding is replaced by the next eligible story (around line 880); where segments are written.
- `src/earbrief/admin.py`: existing subcommands (`rotate-feed-token`, `add-listener`) to follow.
- `migrations/versions/0017_listeners.py`: migration style.
- `README.md`, "Stage 5: script": add the log there, plus the command.

## What to build
- Migration `0018_candidate_outcomes.py` creating the table in the spec, with a working downgrade.
- `eligibility` and `rank.select` return each story's reason alongside their current results, with
  no change to what they select (all existing rank, bandit and script tests stay green unchanged).
  Map `speculation`/`not_news` to outcome `claim_type` with the claim type in `detail`.
- A new module `src/earbrief/candidates.py` that holds the outcome values, writes a day's rows
  (delete then insert for `(listener_id, episode_date)`, under a savepoint, failure logged not
  raised) and reads them (`for_day`). The script stage calls it once the episode's segments are final,
  so the rows describe what actually airs, including `dropped_grounding`.
- `python -m earbrief.admin why --date YYYY-MM-DD [--listener NAME] [--grep TEXT]` as in the spec.

## Out of scope
- Any change to what is selected, scored or excluded. Any web page (EAR-66 and EAR-B30 read the rows
  later). Logging stories outside the day's candidate window.

## Done when
- [ ] After a fake-provider script run, there is exactly one row per story in that listener's
      candidate window, with a score, and picked/exploration rows carry their segment position;
      test in `tests/test_candidates.py`.
- [ ] Each outcome in the spec is produced by a test that builds a window where that reason applies:
      `picked`, `exploration`, `single_source`, `recently_aired`, `claim_type`, `preference_exclude`,
      `source_cap`, `analysis_cap`, `topic_floor`, `dropped_grounding`, `not_selected`.
- [ ] Re-scripting the same date writes the same rows (same set, same outcomes and scores).
- [ ] Two listeners on the same date get separate rows; a listener's `exclude` rule changes only
      their rows; `for_day` for one listener never returns the other's.
- [ ] A failure writing the log (e.g. forced error) is logged and the episode's segments still
      commit.
- [ ] `why` prints best score first with NULLs last, filters by `--grep` case-insensitively, picks
      the listener by `--listener`, and prints a one-line message for a date with no rows; tests
      in `tests/test_admin.py` (or the existing admin test file).
- [ ] Migration upgrades on a database with rows, and downgrades; covered by the schema tests.
- [ ] Existing selection is unchanged: the current rank, bandit and script tests pass unmodified.
- [ ] README updated: "Stage 5: script" describes the log and the `why` command, with its test
      command.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
none (EAR-38's first-Monday check reads these rows; it is listed under EAR-38)

## Paid calls
none

## Invariants
- EI-1: reasons are recorded, never changed; no rule or threshold moves.
- EI-4: every read and write is scoped by `listener_id`.
- EI-6: re-running a date writes the same rows.
- EI-11: a failure in the log never stops the episode from being scripted.

## Changes
Fix round 1 (after test and review, both PASS with findings). The spec was updated; build to it:
- `_log_candidates`: the segments read, `entries()` and the write all run inside the one guarded
  savepoint. Test: force `entries` to raise; the episode is still `scripted` and the error is logged.
- The failure warning names the listener id as well as the date; assert on it in the failure test.
- New outcome `dropped_script` (add to the migration 0018 CHECK constraint, still uncommitted, and to
  `candidates`): a story sent to the model that did not air for a reason other than grounding
  (reply validation dropped it or the model left it out). Test both cases.
- `source_cap` and `analysis_cap` are recorded by `rank.select_with_reasons` at the moment the loop
  skips the story, like `topic_floor`, not from the end-of-selection counters. A normal pick displaced
  by an exploration pick is `not_selected`. Test: a story that would have scored below the last pick
  in any case is `not_selected`, not `source_cap`; and the exploration-displacement case.
- Selection is still unchanged: existing rank, bandit and script tests pass unmodified.

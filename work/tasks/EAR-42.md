# EAR-42: Score follow-ups to stories you rated up (follow_up_bonus)

Story: https://www.notion.so/429074d920fe81dba99cc673187fde29
Depends on: none

## Goal
A story that follows up one the listener thumbed up gets section 7's `follow_up_bonus` (weight
0.10), so developing stories the listener cares about rank higher. Today the term does not exist.

## Context to read
- `docs/decisions/0002-follow-up-bonus-from-thumbs.md`: the rule, the defaults, the renormalization.
  Follow it exactly.
- `docs/DESIGN.md` §7 (score formula, eligibility's parent-story exception) and open question 5.
- `src/earbrief/rank.py`: module docstring, `Weights` and `without_similarity`, `load_config`,
  `Candidate`, `score`.
- `src/earbrief/script.py`: `_CANDIDATE_COLUMNS` (around line 490) and where rows become
  `Candidate`s; `last_aired_on` is the pattern for a per-listener subquery.
- `src/earbrief/profile.py`: `_RATINGS` (around line 515) for how `segment_ratings` joins to
  segments and episodes; `migrations/versions/0008_preferences.py` for the table (one row per
  segment, latest press wins, `updated_at`).
- `eval/replay.py`: loads stories through the same columns; it must keep working.
- `config/ranking.yaml`, `tests/test_rank.py`, `tests/test_script.py` (or wherever candidates are
  loaded from the database in tests).
- `README.md`: the ranking / stage 4 section that lists the score terms.

## What to build
- `Weights.follow_up` (default `0.0`) and `weights.follow_up: 0.10` in `config/ranking.yaml`;
  replace the yaml comment that says the term waits for listening data with one line on what earns
  it now.
- `without_similarity` spreads similarity's share over the other terms including follow_up.
- `Candidate.follow_up: bool = False`; `score` adds `weights.follow_up * (1 if follow_up else 0)`.
- The candidate query sets `follow_up` per decision 0002: parent aired in this listener's episode
  dated before `:date`, and this listener's latest-updated rating on that parent's segments is +1.
  Scoped by listener (EI-4).
- Update the `rank.py` docstring line about `follow_up_bonus`, and README's description of the score.
- Do not edit `docs/DESIGN.md` (the orchestrator logs the proposed wording for Peter).

## Out of scope
- Completions, `listen_events`, grandparents, any per-storyline cap, eligibility or the 7-day rule,
  anything sent to the script model, the web pages.

## Done when
- [ ] `config/ranking.yaml` has `weights.follow_up: 0.10`; `load_config` reads it; a ranking file
      without `follow_up` still loads with weight 0 and scores exactly as before; tests in
      `tests/test_rank.py`.
- [ ] `score`: a follow-up candidate scores exactly `0.10` (profile present) above the same story
      with `follow_up=False`; tests in `tests/test_rank.py`.
- [ ] No profile: `without_similarity` includes follow_up, the weights still sum to the original
      total, and the bonus is scaled like the other terms; test.
- [ ] Database (the candidate query), each a test: parent thumbed up gives `follow_up=True`; parent
      aired with no rating gives False; parent thumbed down gives False; up then a later down (latest
      `updated_at`) gives False; a story with no parent gives False.
- [ ] Second listener: the primary's thumbs-up on the parent gives the second listener no bonus,
      and vice versa (EI-4); test.
- [ ] A parent that aired on the episode date being built, or later, does not count; test.
- [ ] Re-scripting the same date with the same ratings gives the same scores (EI-6); existing test
      or a new one.
- [ ] Existing rank, bandit, script and candidate-log tests pass. Where an expected number changes
      only because no-profile scores are rescaled, update it and list each one in the report under
      "Tests whose expected result changed" with the reason; no assertion is removed or loosened.
- [ ] `eval/replay.py` still runs in its tests.
- [ ] README updated: the score terms.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
none in production; the DESIGN §7 wording is a "Needs Peter" entry.

## Paid calls
none (nothing sent to the script or judge model changes)

## Invariants
- EI-1: credibility untouched; this is a ranking term after eligibility.
- EI-4: the follow-up flag reads only this listener's episodes and ratings.
- EI-6: the same date with the same ratings scores the same.
- EI-11: a ranking file without the key behaves as today.

## Changes
Fix round 1 (review CHANGES, work/reports/EAR-42-review.md; decision 0002 updated):
- The blocker, as the review's "Fix" describes: `rated_before: dt.datetime | None = None` on the
  candidate loaders (`load_candidates`, `load_stories`); only ratings with `updated_at < rated_before`
  count when it is given; the morning run passes None (unchanged); `eval/replay.py` passes
  `run_started(date)` to both loads. Test in `tests/test_follow_up.py`: a thumbs-up stamped after the
  cutoff gives False with the cutoff and True without it. README "No leakage" bullet gains one
  clause.
- Rename the subquery's `segment_ratings` alias from `r` to `sr`.
- README case-study bullet: shorten the addition to "...trust, corroboration and a bonus for
  follow-ups to stories the listener rated up." No new README section; the detail stays in the
  `rank.py` docstring and the `ranking.yaml` comment.

Fix round 2 (tester FAIL, work/reports/EAR-42-test.md): README only. In the case-study bullet,
delete the sentence "Without a profile similarity's share is spread over the other terms, so those
scores scale up by the same factor." and rewrap the bullet so it reads "...trust, corroboration and
a bonus for follow-ups to stories the listener rated up. They are then picked ..." with even line
lengths. No other change.

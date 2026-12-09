# EAR-42 test report

Status: PASS
Suite: scripts/test.sh, 1175 passed, 0 skipped, 0 failed (18 deselected, as before this task)

Done when:
- ranking.yaml `follow_up: 0.10`, load_config reads it, old file loads at 0 and scores as before: proven by test_the_shipped_config_is_section_7, test_a_ranking_file_without_follow_up_loads_with_weight_zero_and_scores_as_before (test_rank.py)
- follow-up scores exactly 0.10 above with a profile: proven by test_the_follow_up_bonus_is_its_weight_with_a_profile
- no profile, follow_up in without_similarity, sum preserved, bonus scaled: proven by test_a_null_profile_redistributes_the_similarity_weight_proportionally, test_the_follow_up_bonus_is_scaled_like_the_other_terms_without_a_profile
- candidate query: up True / unrated False / down False / up-then-later-down False / no parent False: proven by the five matching tests in tests/test_follow_up.py (plus down-then-up True)
- second listener both ways (EI-4): proven by test_the_other_listeners_thumbs_up_gives_no_bonus_either_way, and the tester's test_the_second_listeners_thumbs_up_gives_the_primary_no_bonus (the "vice versa" direction was only indirect before)
- parent aired on the date or later does not count: proven by test_a_parent_aired_on_the_episode_date_or_later_does_not_count (fails with `<=` or no date filter)
- same date, same ratings, same scores (EI-6): proven by test_the_same_date_with_the_same_ratings_scores_the_same
- existing rank/bandit/script/candidate-log tests pass; changed expectations are the three listed in the impl report, rescaled not loosened (checked the diff): proven by the suite
- eval/replay.py still runs: proven by tests/test_replay.py and test_load_stories_carries_the_flag_for_replay
- README score terms: updated (ranking bullet); checked by reading
- scripts/test.sh passes: yes, twice

Tests added:
- tests/test_follow_up.py: second listener's up gives the primary (who heard it unrated) no bonus; second listener's up counts for them even if the primary never heard the parent; another listener's later thumbs-down does not cancel this listener's up (EI-4, latest-rating ordering scoped per listener); a thumbed-up grandparent does not count (decision 0002, one level); the bonus reaches the score of a loaded candidate, exactly 0.10/0.70 with no profile.

Failures: none

Beyond the brief: none
Notes: the full suite takes about 4m45s. Source changed only in rank.py, script.py, ranking.yaml and README, as the brief said; credibility and eligibility code is untouched (EI-1).

## Round 2 (fix round 1)

Status: FAIL
Suite: scripts/test.sh, 1180 passed, 0 skipped, 0 failed (18 deselected, as before)

Changes items:
- `rated_before` on `load_candidates`/`load_stories`, counts only `updated_at < rated_before`, morning run passes None: proven by test_a_thumbs_up_after_the_cutoff_does_not_count_for_replay (impl) and the tester's test_a_rating_stamped_exactly_at_the_cutoff_does_not_count (fails with `<=`); script.py:785 passes no cutoff (read)
- `eval/replay.py` passes `run_started(date)` to both loads: NOT proven before this round (no test went through `load_days`); now proven by the tester's test_replay_ignores_a_thumbs_up_on_the_parent_given_after_that_days_run (fails if replay drops the cutoff) and ..._given_before_that_days_run. The `load_stories` call's cutoff is checked by reading only (hard to make an aired story fall out of the window in a test)
- Alias `r` renamed `sr`: done (read)
- README "No leakage" clause: done
- README case-study bullet shortened to "...trust, corroboration and a bonus for follow-ups to stories the listener rated up.": NOT MET. README.md:61-64 still carries the inserted sentence "Without a profile similarity's share is spread over the other terms, so those scores scale up by the same factor." The brief (and the review: "drop the rest of the inserted sentences") asks for it to go; the impl report says it was shortened as asked. Also the line break after "a bonus for" leaves a ragged short line.
- All round 1 "Done when" items still pass unchanged.

Tests added:
- tests/test_follow_up.py: replay via `load_days` ignores a parent thumbs-up stamped after that day's 05:00 run and counts one before it; a rating stamped exactly at the cutoff does not count; with a cutoff, a thumbs-down on a second airing after it does not cancel an earlier up (and without a cutoff it does).

Failures: none in the suite

Beyond the brief: none
Notes: the FAIL is only the README wording; the fix is to delete that one sentence and rewrap the bullet. Code behaviour matches the brief and decision 0002.

## Round 3 (fix round 2)

Status: PASS
Suite: scripts/test.sh, 1180 passed, 0 skipped, 0 failed (18 deselected, as before); Worker 15/15

Changes items:
- Fix round 1 items: still proven by the round 2 tests above (cutoff, exact-cutoff, replay via
  `load_days`), all passing; no code or test file changed since round 2 (same 1180 count).
- Fix round 2, README case-study bullet: met. README.md:59-62 now reads "...trust, corroboration
  and a bonus for follow-ups to stories the listener rated up. They are then picked ..."; the
  sentence "Without a profile similarity's share is spread ..." is gone. The diff touches only
  that bullet and the "No leakage" clause from round 1.
- All original "Done when" items still pass unchanged.

Tests added: none this round (README text only)

Failures: none

Beyond the brief: none
Notes: the rewrap is not fully even: README.md:62 "They are then picked with maximal marginal
relevance, so one" is 62 characters between lines of 70-80 (a greedy 80-column wrap would carry
"big story cannot" up). Cosmetic only; Markdown renders the bullet as one paragraph. Left to the
orchestrator whether it matters.

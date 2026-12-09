# EAR-42 implementation report

Status: DONE
Summary: Added the `follow_up` ranking term (weight 0.10). The candidate query flags a story whose
parent aired in this listener's earlier episode and whose latest-updated rating on it is a
thumbs-up (decision 0002). `Weights.follow_up` defaults to 0.0, so older ranking files score as before.

Files changed:
- src/earbrief/rank.py (changed): `Weights.follow_up`, `without_similarity` includes it, `Candidate.follow_up` (keyword-only so `Pick` can add required fields), `score` term, docstring
- src/earbrief/script.py (changed): `follow_up` column in `_CANDIDATE_COLUMNS`, scoped by `listener_id` and `episode_date < :date`; replay gets it via the same columns
- config/ranking.yaml (changed): `follow_up: 0.10`, comment replaced
- README.md (changed): score terms in the ranking bullet (the only place the terms are listed; it is in the case-study section)
- tests/test_rank.py (changed): new weight/score/old-file tests; two expected results rescaled
- tests/test_follow_up.py (new): candidate-query tests

Done when:
- ranking.yaml weight, load_config, old file loads at 0 and scores as before: test_the_shipped_config_is_section_7, test_a_ranking_file_without_follow_up_loads_with_weight_zero_and_scores_as_before
- follow-up scores exactly 0.10 above (profile present): test_the_follow_up_bonus_is_its_weight_with_a_profile
- no profile: weights sum preserved, bonus scaled: test_a_null_profile_redistributes_..., test_the_follow_up_bonus_is_scaled_like_the_other_terms_without_a_profile
- thumbed up / unrated / down / up-then-down / no parent: tests in test_follow_up.py (plus down-then-up)
- second listener (EI-4): test_the_other_listeners_thumbs_up_gives_no_bonus_either_way
- parent aired on or after the date: test_a_parent_aired_on_the_episode_date_or_later_does_not_count
- same date, same ratings, same scores (EI-6): test_the_same_date_with_the_same_ratings_scores_the_same
- existing tests pass; eval/replay.py: test_load_stories_carries_the_flag_for_replay and tests/test_replay.py pass
- README, scripts/test.sh: done / passing

Tests: scripts/test.sh, 1170 passed, 0 skipped, 0 failed
Migrations: none
Paid calls: none
Tests whose expected result changed:
- test_the_shipped_config_is_section_7: Weights now has a sixth field, 0.10
- test_a_null_profile_redistributes_the_similarity_weight_proportionally: no-profile weights are now x/0.70 (0.20/0.70 etc.) because follow_up shares similarity's weight
- test_the_null_profile_score_uses_the_redistributed_weights: same rescale; no assertion removed
Deviations from the brief:
- README: the only place the score terms are listed is the top case-study bullet, so I edited it. I tried `git checkout README.md` once to reconsider and the permission guard refused it; I did not retry. The edit stands.
Questions for the orchestrator: none

## Fix round 1
Status: DONE
- Blocker: `load_candidates` and `load_stories` take `rated_before: dt.datetime | None = None`; the follow_up subquery counts only ratings with `updated_at < rated_before` when given. The morning run passes None. `eval/replay.py` computes `cutoff = run_started(date)` once and passes it to both loads.
- Subquery alias renamed `r` to `sr`.
- README: case-study bullet shortened as the review asked; "No leakage" bullet gained the latest-press clause.
- New test: test_a_thumbs_up_after_the_cutoff_does_not_count_for_replay (both loaders, with and without cutoff).
- Tests: scripts/test.sh passes (all checks passed; format fix applied after first run). Paid calls: none. Migrations: none.
- Not done (orchestrator's call): decision 0002 line 26 wording is outside my files.

## Fix round 2
Status: DONE
- README only: deleted the sentence "Without a profile similarity's share is spread over the other terms, so those scores scale up by the same factor." from the ranking bullet and rewrapped it to read "...trust, corroboration and a bonus for follow-ups to stories the listener rated up. They are then picked ...". No other change.
- Tests: not run (README text only, no code or test touched). Paid calls: none. Migrations: none.

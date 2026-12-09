# EAR-39 review report

Verdict: PASS
Summary: Adds `candidate_outcomes` (0018) and `candidates.py`, which records one row per window story. The reasons come from `eligibility.partition` and `rank.select_with_reasons`, and `admin why` prints the rows. Selection is unchanged: the cap and topic-floor bookkeeping in the loop only reads state and never changes which story is picked, and the rank, bandit and script tests are untouched. All four items under "## Changes" are done, and each is tested.

## Round 2 (after fix round 1)

Earlier findings:
- Fixed: guard scope (Should fix). `_log_candidates` hands `candidates.write` a `build()` closure, and `write` runs the segments read, `entries()`, the delete and the insert inside one `begin_nested()` in a try. `test_a_failure_reading_or_building_the_log_is_logged_and_the_episode_stands` proves it.
- Fixed: the listener in the warning (Should fix). The message is "for listener %d on %s", and both failure tests assert on it.
- Resolved by the spec: `dropped_script` (CHECK, `OUTCOMES`, README, tested for both causes). Caps are now recorded at the moment of the skip, and a pick displaced by exploration is `not_selected`.

Findings:
- [Note] src/earbrief/script.py:287-288: `ScriptReport.grounding_failed` is not named in the brief, but it is a sound choice. It is the narrowest way to tell a grounding drop from a validation or omission drop without changing `_ground`'s return. The pipeline builds a fresh `ScriptReport` per listener run (worker/pipeline.py:349), so ids never leak between listeners. Nothing serialises the report (`runs.record` reads only the two counters), so a `set` field is safe. It fills even when the story later airs; `entries` checks `aired` first, so that is harmless.
- [Note] src/earbrief/rank.py:415-420: `capped` is checked before `passed_over`. So a story first passed over for the topic floor and later blocked by a cap while it outranked a pick is logged as the cap. The spec does not order selection reasons among themselves, so this is allowed; it affects the label only. If EAR-66 wants "first skip wins", skip the cap record when `story_id in passed_over`.
- [Note] tests/test_candidates.py:233: as the tester found, `test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap` cannot fail, because only 2 Formula 1 stories are picked against a cap of 3. The tester's test at :682 covers the case, so no action is needed. Deleting or fixing the weak test is a test change for Peter, not the loop.
- [Note] src/earbrief/rank.py:468: the local `candidates` in `_with_exploration` shadows the new module import. It is harmless today because that function does not use the module, but a rename (`options`) would stop a future surprise.
- [Note] When the judge regenerates, or grounding fails on one attempt and validation drops the retry, the story reads `dropped_grounding`. This affects the label only (the tester's second low).
- [Note] The TTS drop limitation is recorded in the spec and STATE.md for EAR-66; the README does not mention it. That is acceptable.

Invariants checked: EI-1 (no rule, threshold or pick changes; `select` wraps `select_with_reasons`), EI-3/EI-9 (no provider path), EI-4 (DELETE, INSERT and `for_day` all filter on `listener_id`; the guest-run isolation test passes), EI-5 (no web change), EI-6 (delete then insert; three re-script tests), EI-8 (no secrets in logs; rule text only in the owner's rows), EI-10 (new table only, CHECK edited while still uncommitted, downgrade tested over rows), EI-11 (the whole log is under the savepoint; no new settings). All hold.
For the orchestrator: 0018 was edited in place after the loop database had applied it, which is why `FRESH_DB=1` was needed. That is fine only because 0018 is not on `main`; make sure it is committed in this final form before any merge.

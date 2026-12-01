# State

Run started 2026-11-30. The orchestrator rewrites this file after every task. After a compaction or a restart,
this file and `PLAN.md` are the source of truth, not the conversation.

## Summary

(written when the run stops)

## Now

EAR-38: starting.

## Log

- 2026-11-30: run started. origin/main has nothing loop/public lacks. No PR yet. var/snapshots/ absent (EAR-44 will block).
- EAR-37 done: notes open with feedback + player links using the request's token. Fix round 1: README test command only (reviewer had passed). DESIGN §8 example puts the feedback link last; fix in EAR-45.
- EAR-39 done: candidate_outcomes table (0018), candidates.py, `admin why`. Fix round 1 folded in: whole log build under the savepoint, listener id in the warning, new outcome `dropped_script`, caps recorded when the loop skips (spec updated). Accepted label-only edges: topic_floor-then-cap logs the cap; grounding-fail-then-validation-drop logs dropped_grounding. TTS drops leave the row `picked`: decide in EAR-66's brief whether TTS updates rows. Migration 0018 was edited before commit; local loop DB needs FRESH_DB=1 once.

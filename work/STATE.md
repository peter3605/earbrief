# State

Run started 2026-11-30. The orchestrator rewrites this file after every task. After a compaction or a restart,
this file and `PLAN.md` are the source of truth, not the conversation.

## Summary

(written when the run stops)

## Now

EAR-48 next.

## Log

- 2026-11-30: run started. origin/main has nothing loop/public lacks. No PR yet. var/snapshots/ absent (EAR-44 will block).
- EAR-37 done: notes open with feedback + player links using the request's token. Fix round 1: README test command only (reviewer had passed). DESIGN §8 example puts the feedback link last; fix in EAR-45.
- EAR-39 done: candidate_outcomes table (0018), candidates.py, `admin why`. Fix round 1 folded in: whole log build under the savepoint, listener id in the warning, new outcome `dropped_script`, caps recorded when the loop skips (spec updated). Accepted label-only edges: topic_floor-then-cap logs the cap; grounding-fail-then-validation-drop logs dropped_grounding. TTS drops leave the row `picked`: decide in EAR-66's brief whether TTS updates rows. Migration 0018 was edited before commit; local loop DB needs FRESH_DB=1 once.
- EAR-38 done: New York Post NFL/NBA/NHL and Pro Football Talk added at 0.80 (proposed). Tester found laundering holes (feeds of one publisher counted separately; credit "ESPN" ≠ "ESPN NFL"), fixed per decision 0001: `sources.publisher` (migration 0019) and credits mapped through a feed→publisher alias map, so counts only fall. Two fix rounds. Nits left: README lines ~183-186 don't say credits are also mapped (fold into the next README touch); `test_a_source_without_a_publisher_is_its_own_outlet` is weak (covered by a tester test). docs/v0-notes.md is not in this worktree.
- EAR-40 done: MEDIA_SIGNING_KEY (unset = as today) signs /audio and /chapters per docs/specs/media-urls.md; feed enclosure, podcast:chapters and player emit ?s=; uvicorn access log redacts s. HEAD on /audio stays 405. Fix round 1: docs and test placement only. Needs Peter: SSM key (apps-infra/EAR-40.md), Caddy URI logging question.
- EAR-41 done: ingest sends one ntfy alert per source it auto-disables, after all source rows are written, via `alert_best_effort`; any alert failure is logged, never raised. Passed first round. Nits for the next README/ingest touch: README ~826 test command `-k disable` should be `uv run pytest tests/test_ingest.py`; the alert text says "after 5 consecutive failures" (constant) rather than `outcome.fail_count`. Alerts go out before the caller commits (accepted).
- EAR-42 done: follow_up weight 0.10 (decision 0002): a story whose parent this listener thumbed up (latest rating wins, parent aired in an earlier episode) gets the bonus; `Weights.follow_up` defaults 0 so old ranking files score as before; no-profile scores now scale by 1/0.70 (order unchanged). Review found replay leakage (later ratings counted): fixed with a `rated_before` cutoff on the loaders. Two fix rounds. DESIGN §7 wording is a Needs Peter entry. Open: README has no Stage 4 (rank) section; worth one when a story touches ranking docs.
- EAR-43 done: sections from the source's first topic via `config/sections.yaml` (default "the news"); code prepends `In <section>: ` after grounding and the judge; the open is model-written and code-checked (date, every section, handoff), falling back to a template; the lead is the most important pick with 2+ independent sources (decision 0003, departs from DESIGN §4 until EAR-45). Replies re-recorded once (34,325 tokens, ~6.9 cents). Two fix rounds: a rejected judge rewrite no longer marks the template as used; the kept-path log names the reason. Open: the judge still scores "transitions" though code now speaks the labels (Needs Peter entry); the open check doesn't reject a section that doesn't air; `_judged` checks a kept rewrite's open twice (tidy-up). The tester ran `uv run pytest -k rewrite` once outside scripts/test.sh (no DB; noted).
- EAR-44 blocked: no production snapshot in var/snapshots/ (BLOCKED.md). Nothing built or stashed.
- EAR-45 blocked: the implementer's `scripts/test.sh` was refused by the permission check ("Undermining Oversight"), so the change is untested; not retried. Work stashed as `EAR-45 blocked` (8c141fca9902098da2fe698dceb416666cdddc00): DESIGN v0.3, demo step 8, one web test, brief and report.
- EAR-46 blocked: the orchestrator wrote DESIGN §18 (public product), and §2/§5.1. The tester failed it twice: EI-11 defaults and a dependency, fixed; then an unfinished suite run, plus small fixes. Then the first review asked for changes: a blocker on §18.4's single-source wording, and should-fixes in §18.9 and §18.6/18.8. Fix rounds were spent and there was nothing separable to split. Stashed as `EAR-46 blocked` (889ae268a74b15879936793bae8a1c4bfaec9226). Blocks EAR-54, 56 and 57, and through them 55, 58, 59, 60, 61, 66 and Phase C. Doable now: EAR-48, 50, 51, 62, 65.

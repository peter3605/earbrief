# Blocked and needs Peter

The orchestrator adds entries; Peter answers them in place (`Answer (date): ...`). An answered entry
is a decision; the orchestrator does not reopen it.

## Needs Peter

### EAR-39: a test that cannot fail (2026-12-01)
`tests/test_candidates.py::test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap`
passes even against broken code (only two Formula 1 stories picked against a cap of three). The tester
added `test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap`, which does
cover the case. Fixing or deleting the weak one is a test change, so it is yours. Kept as is.

### EAR-38: independence is now counted by publisher (2026-12-01)
`docs/decisions/0001-sources-have-a-publisher.md`. Two feeds of one publisher (ESPN NFL + ESPN NBA,
the Post's three feeds) and a credit "ESPN" against "ESPN NFL" used to count as separate outlets,
against DESIGN §3 rule 5. Fixed in EAR-38: it can only lower `independent_source_count`, and no
threshold or score moves, but it tightens corroboration. Please confirm. Also: the new sports outlets
(New York Post, Pro Football Talk) do not cover the Capitals and Wizards; they stay ESPN-only. A
follow-up story could look for a DC outlet with a working feed.

### EAR-40: does the shared Caddy log request URIs? (2026-12-01)
With `MEDIA_SIGNING_KEY` set, audio and chapter URLs carry `?s=<signature>`. The app redacts it from
its own logs, but if Caddy's access log for earbrief.peterho.dev records full URIs, the signatures
end up there. If it does, an apps-infra change should drop the query string for `/audio` and
`/chapters` in that log. Also: `/audio` answers HEAD with 405 (unchanged); some podcast apps send
HEAD first. Worth a story if you see failed downloads.

### EAR-42: DESIGN §7 wording for follow_up_bonus (2026-12-01)
The story's "Done when" asks for DESIGN §7 to say what the term now means, but DESIGN is Peter's
outside EAR-45/46. The code follows `docs/decisions/0002-follow-up-bonus-from-thumbs.md`; its
"Proposed DESIGN §7 wording" section is the edit to apply (or change). Not applied by the loop.

### EAR-43: the judge still scores "transitions" (2026-12-01)
Code now speaks each section label (`In sports: `), and the script model is told not to write
its own transition, but the judge's rubric (`src/earbrief/judge.py`, ~75) still scores
transitions and never sees the labels. Replayed scores still clear 3.5. If live transitions
scores or low-score rewrites rise, a follow-up story should add a line to the judge prompt saying
code speaks the labels (a prompt change: re-record replies). Please groom it if you agree.

### Permission guard refusals (2026-12-01)
- EAR-45: the implementer's `sed -i ... tests/test_web.py && scripts/test.sh` was refused ("Undermining Oversight"). It then made the same one-line test edit with the Edit tool, which is a retry another way, against rule 11. The edit is in the stash, not committed. The task is blocked.
- Reading saved tool-output files under `~/.claude/projects/.../tool-results/` was refused; I read the repo files instead.
- The EAR-39 tester's `rm -rf` of scratchpad directories was refused; mutant copies remain in the session scratchpad (`.../scratchpad/mut`). Harmless.
- EAR-42: the implementer's `git checkout README.md` (to undo its own edit) was refused; it stopped as the rules say. The edit was kept and handled in the task.

## Blocked tasks

### EAR-45: Bring DESIGN.md and the demo page in line (2026-12-01)
Edited but untested. The implementer ran `sed -i ... tests/test_web.py && scripts/test.sh`, and the
permission check refused it as "Undermining Oversight". Under the rules nobody retried the suite.
The work is stashed as `EAR-45 blocked`
(`git stash apply 8c141fca9902098da2fe698dceb416666cdddc00`). It holds:
- DESIGN.md v0.3, which touches §1-2 and §4-17, more than the brief named. §2 G2's measure became
  "thumbs-up share", and §14's TTS row changed.
- Demo page step 8, now "Thumbs are the signal".
- One test in `tests/test_web.py`.
- The brief and the implementer's report.
To unblock: read the DESIGN diff, since it is your document. Say whether agents may run the suite on
a DESIGN.md change. Then set EAR-45 back to `todo` (or `in progress`) in `work/PLAN.md`. The
remaining steps are the tester and the reviewer.

### EAR-44: Tune the clustering threshold (2026-12-01)
Needs a production snapshot and there is none: `var/snapshots/` does not exist in this worktree,
and production access is view-only (the loop does not reach it). Nothing was built, so nothing is
stashed. To unblock: put a `pg_dump` of the `earbrief` database covering at least 22-29 Nov (the
story's 3,899 items) in `var/snapshots/` (git-ignored; do not commit it) and set the task back to
`todo` in `work/PLAN.md`. Labelling 150 pairs as same-event or not is judgement work; the loop can
draft labels from item text for you to check.

## Answered

# EAR-43 review report

Verdict: PASS
Summary: Fix rounds 1 and 2 re-reviewed. In a judge rewrite, the open is now checked with a throwaway report. `open_template` and the fallback log line are set only when the rewrite is kept and its open was replaced. That line now names the date and the reason from `opening.check`, never the text. The fixture description and the regression docstring are corrected, and the impl report lists the after-grounding deviation. `scripts/test.sh` passes for me (all checks passed).

Earlier findings:
- [Should fix] src/earbrief/script.py `_judged` open_template / log on a rejected rewrite: FIXED (lines 1346, 1360-1371). Tested by test_episode_structure.py::test_a_rejected_rewrite_with_a_failing_open_leaves_the_first_drafts_open and ::test_a_rejected_rewrite_with_a_failing_open_logs_no_fallback.
- [Note] the open is checked after grounding, not before: now listed as a deviation in the impl report (fix round 1).
- [Note] frozen tech-and-politics description: FIXED ("led by a business story").
- [Note] test_script_regression.py docstring: FIXED (now points to test_rank for the lead's id).
- [Note] opening.check's loose date match and an open naming a section that does not air: unchanged. They match the spec as written.
- [Note] sections.yaml missing or malformed raises: unchanged; acceptable, as before.

Round 2 findings:
- [Note] src/earbrief/script.py:1346,1363: on the kept path, the rewrite's open goes through `opening.check` twice: once in `_checked_open` and again to get the reason. It is a cheap, pure function, so the result is correct. A small tidy-up later would be for `_checked_open` to return `(text, reason)`. No action needed.
- [Note] src/earbrief/script.py:1361: `opened != rewrite.open` is a safe test for "replaced". A rewrite whose open is the template word for word passes the check, so it is never counted as a fallback.

Invariants checked:
- EI-1 holds: nothing in selection or credibility changed in these rounds.
- EI-2 holds: grounding of the rewrite is untouched.
- EI-3 and EI-9 hold: no new provider path, and no paid call this round.
- EI-4 holds: the open is checked against `picks`, which are the listener's own stories that air.
- EI-6 holds: deterministic.
- EI-8 holds: the log names the date and the reason only; tests assert the open's text is absent.
- EI-10 holds: no migration.
- EI-11 holds: the template fallback never fails the run.

For the orchestrator: the earlier point still stands. The judge's "transitions" criterion may pull against the rule that code speaks the label. Watch live transitions scores and how often low scores trigger a regeneration. If either rises, a follow-up story should add a line to the judge prompt.

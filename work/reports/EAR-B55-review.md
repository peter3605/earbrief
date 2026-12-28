# EAR-B55 review report

Verdict: PASS (round 2, after fix round 2). Round 1 was CHANGES.
Summary: Topic changes are recorded, nudge the mix and fail to the old mix as the spec says. A save no longer waits for
a script being written, and both earlier findings are fixed. No blockers and nothing that should hold the commit.

## Round 1 (condensed)
- [Blocker] `save_topics` locked the listener's row `FOR UPDATE`, so it waited for the worker's open `episodes` insert.
- [Should fix] docstrings in worker/pipeline.py and topics.py said the catalog does not feed the episode.
- Two notes: the sign-up sentence was said twice; the vectors call is skipped when the day's cap is nearly spent.

## Round 2
Earlier findings:
- Blocker: fixed. onboarding.py:149 uses `FOR NO KEY UPDATE` and the docstring says why. It still conflicts with itself
  and with deletion's `FOR UPDATE`. test_a_save_does_not_wait_for_a_script_being_written covers it; the implementer and
  the tester each report that it fails with `FOR UPDATE`. No other code in `src/` relied on the stronger lock.
- Docstrings: fixed in both files, and pipeline.py keeps the EI-11 reason.
- Sentence said twice: fixed, matches the spec, and asserted in test_onboarding_probes.py. The cap note stands.
- Fix round 1 (`prev_` columns): `record` and migration 0034 match the spec, with tests for flip, undo and flip again.

Findings:
- [Note] src/earbrief/onboarding.py:8: "The ranking does not read the table yet." The brief asked for this update; its
  last "Changes" entry moves it to EAR-B57, so it is not counted here. The sentence is true except for "yet".
- [Note] src/earbrief/onboarding.py:179: a save that waited behind an account deletion ends in a foreign-key error with
  nothing stored. The old save's inserts had the same foreign key, so this is not new. No action.

Invariants checked: EI-1 to EI-11 all hold.
For the orchestrator:
- The EAR-B57 deferral is written only in this brief. work/stories.md (EAR-B57) does not mention the docstring, and its
  notes still call the lock `SELECT ... FOR UPDATE`. Put both in the EAR-B57 brief: fix onboarding.py:8 to point to
  `topic_mix.py`, and keep `FOR NO KEY UPDATE`.
- The implementer's and tester's reports say the onboarding screenshots are stale. The 1280 light one shows the new
  sentence in its new place, and all eight files are dated after the implementer's report. I opened only that one.
- I read the code and tests and did not run the suite; the tester's round 3 runs stand (670 passed, narrowed). The full
  suite is still owed by CI on the pushed commit. The after-merge entry is present.

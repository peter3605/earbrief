# EAR-B33 implementation report

Status: DONE
Summary: The judge now gets each segment's spoken section label (from `sections.spoken`) and its
rubric says labels are the transitions (first round, kept). Added `--missing-only` recording
(`MissingOnlyLLMClient`), then ran it once; only the three judge replies were re-recorded.

Files changed:
- src/earbrief/judge.py, sections.py, script.py (changed): label in judge input, rubric text (round 1)
- tests/test_judge.py (changed): prompt-sentence and label-in-input tests (round 1)
- tests/test_script_regression.py (changed): MissingOnlyLLMClient, load_base_calls, recorder_for, `_live_run` uses it, docstring
- tests/test_record_missing_only.py (new): tests for the mode with a counting fake inner client
- scripts/record-replies.sh (changed): `--missing-only` sets EARBRIEF_RECORD_REPLIES=missing
- tests/fixtures/README.md, README.md (changed): recording docs; judge bullet (round 1)
- tests/fixtures/frozen/replies/*.json (changed, 3): judge reply re-recorded, script replies unchanged

Done when:
- Judge prompt says labels are spoken by code / not marked down: tests/test_judge.py
- Judge input carries each segment's label: tests/test_judge.py
- Replies re-recorded, replay passes: record-replies.sh --missing-only, then the narrowed run
- README updated: judge bullet and "Script regression (EAR-B5)"
- Match answered from recording, inner never called: test_a_matching_call_is_answered_from_the_recording
- Differing prompt/model/task and past-end go live: test_a_call_that_differs_goes_live, test_a_call_past_the_end_goes_live
- Saved recording is calls made, replays with check_used_up: test_the_saved_recording_is_the_calls_made_and_replays
- Missing base: test_a_missing_base_file_sends_every_call_live
- Env value picks the client: test_the_env_value_picks_the_recorder
- shellcheck: scripts/test.sh

Tests: scripts/test.sh tests/test_judge.py tests/test_script_regression.py tests/test_script.py
tests/test_record_missing_only.py, 122 passed, 0 skipped, 0 failed (27 deselected live).
Last line: `== all checks passed`
Migrations: none
Paid calls: scripts/record-replies.sh --missing-only, once. Token counts are from the lines I saw
(the first payload's `missing-only` line scrolled off the output I kept; the file diff shows its
call mix): science-and-sport 2 replayed, 1 live (9939 tokens); tech-and-politics 3 replayed, 1 live
(14203); thin-day 3 replayed, 1 live (10570). Session total 34712 tokens, ~6.9 of 33 cents. Only
the judge calls went live; no script call did (verified by diffing the files against HEAD).
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none

## Fix round 1

Status: DONE
- tests/test_record_missing_only.py: test_record_replies_script_passes_shellcheck now calls
  pytest.fail when CI is set and shellcheck is missing (as tests/test_tts.py), and still skips
  locally. Its imports (os, shutil, subprocess) moved to the top of the module. The module
  docstring now lists what it covers.
- scripts/record-replies.sh not run. No paid calls.
- Tests: scripts/test.sh tests/test_record_missing_only.py tests/test_script_regression.py
  tests/test_judge.py tests/test_script.py: 130 passed, 27 deselected, 0 failed.
  Last line: `== all checks passed`

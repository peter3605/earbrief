# EAR-B33 test report

Status: PASS
Suite: scripts/test.sh tests/test_judge.py tests/test_script_regression.py tests/test_script.py tests/test_record_missing_only.py, 130 passed, 0 skipped, 0 failed (27 live deselected). Last line: `== all checks passed`

Done when:
- Judge prompt says labels are spoken by code and are the transitions, no mark-down for missing bridges: proven by test_the_rubric_says_code_speaks_the_labels_and_they_are_the_transitions and test_the_judge_is_sent_each_segments_spoken_section_label (checks the system prompt actually sent)
- Judge input carries each segment's label, equal to what voicing speaks: proven by test_the_judge_is_sent_each_segments_spoken_section_label (stored script_text == section + ": " + text) and test_a_segment_with_no_pick_gets_the_fallback_label_the_voicing_path_uses (labelled + unlabelled; both go through sections.spoken)
- Replies re-recorded, replay passes: proven by the replay tests in tests/test_script_regression.py. I diffed the three reply files against HEAD: only the judge entry changed in each (new prompt_sha256, tokens, text); every script entry is byte-identical. I did not run record-replies.sh.
- README updated: judge bullet and "Script regression (EAR-B5)", plus tests/fixtures/README.md and the module docstring (read)
- Matching call answered from recording, inner never called: test_a_matching_call_is_answered_from_the_recording
- Differing prompt, model, task and past-the-end calls go live: test_a_call_that_differs_goes_live[prompt|model|task], test_a_call_past_the_end_goes_live, test_a_call_never_matches_an_entry_elsewhere
- Saved recording is the calls made, unused dropped, replayed verbatim, ReplayLLMClient + check_used_up for replayed/live/replayed: test_the_saved_recording_is_the_calls_made_and_replays
- Missing base: every call live: test_a_missing_base_file_sends_every_call_live
- Value 1 uses RecordingLLMClient (all live), unset means no recorder, missing uses the new client: test_the_env_value_picks_the_recorder, plus my test_any_other_value_means_no_recorder
- record-replies.sh passes shellcheck: proven by my test_record_replies_script_passes_shellcheck. The brief says scripts/test.sh runs shellcheck, but it does not (only image.yml runs it, on box/deploy-box.sh). Without the new test this item was unproven.

Tests added:
- tests/test_record_missing_only.py: other env values ("0", "yes", "MISSING", ...) give no recorder; `missing` mode reads the payload's own file under REPLIES as its base and prints the `1 replayed, 1 live` summary; a replayed entry is a copy, not an alias of the base; shellcheck on scripts/record-replies.sh (skipped if shellcheck is absent, which CI=1 turns into a failure; ubuntu-latest ships it)

Failures: none

Beyond the brief:
- Low: `--missing-only` is only recognised as the first argument (`record-replies.sh -k x --missing-only` records everything live). The spec's usage puts it first, so this matches the spec. A misordered call would cost more, but it would not be wrong.
- Info: the brief's note "scripts/test.sh runs it [shellcheck]" is wrong. The orchestrator may want to correct this in conventions, or add shellcheck to CI for scripts/*.sh.
Notes: The implementer's report gives per-payload missing-only lines from memory (one scrolled off). The fixture diff agrees that only the judge calls went live.

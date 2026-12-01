# EAR-43 implementation report

Status: DONE
Summary: Stories get a code-chosen section (source's first topic, `config/sections.yaml`). Code speaks `In <section>: ` after grounding and the judge. The open is code-checked (date, all sections, handoff in the last sentence) with a template fallback, also on reframe and judge rewrite. `rank.lead_first` puts the top corroborated pick first. The prompt, RULES and voice.md were updated and the replies re-recorded.

Files changed:
- config/sections.yaml, src/earbrief/sections.py (new): the map, its loader, default "the news"
- src/earbrief/opening.py (new): check, template, spoken date
- src/earbrief/rank.py (changed): `lead_first`, applied in `select_with_reasons` (not on a backfill's `keep`)
- src/earbrief/script.py (changed): payload fields, RULES, section query, label in `_write`, `_checked_open`, `FALLBACK_OPEN` = template, offline open
- prompts/voice.md, README.md (changed): voice guide; "Stage 5: script" and "Script regression"
- tests/test_sections.py, tests/test_opening.py (new); tests/test_rank.py, test_script.py, test_judge.py, test_eligibility.py, test_script_regression.py (changed)
- tests/fixtures/frozen/*.json (changed): `section` per story; tech-and-politics reordered so its 2-source story leads, as the lead rule would. replies/*.json re-recorded.

Done when: all items met.
- Topic map, default: test_sections.py. Labels on story rows only, with open, local and sign-off unlabelled: test_script.py::test_every_story_segment_starts_with_its_sections_label_and_nothing_else_does
- Grounding never sees the label: ::test_grounding_never_sees_the_label (and no length counted: ::test_the_label_counts_toward_no_length)
- Open check, template, reframe: test_opening.py; test_script.py ::test_each_failing_open_is_replaced_by_the_template_and_never_retried, ::test_a_reframed_open_is_checked_against_the_stories_that_air, ::test_the_fallback_is_logged_with_the_date_and_reason_only
- Lead: test_rank.py "The lead" tests. Log positions: ::test_the_lead_airs_first_and_the_candidate_log_matches_the_segments
- Second listener (EI-4), re-script (EI-6): ::test_a_second_listeners_labels_and_lead_come_from_their_own_picks, ::test_rescripting_the_same_date_gives_the_same_labels_open_and_order
- Payload, RULES, voice.md: ::test_the_prompt_carries_the_date_the_sections_and_each_stories_section, ::test_the_rules_and_the_voice_guide_state_the_three_requirements
- Regression checks (open without fallback; no own label; lead has a why-it-matters sentence): test_script_regression.py, pass live and on replay. The lead check is a simple marker regex, not the judge.

Tests: scripts/test.sh, 1240 passed, 0 skipped, 0 failed (27 live deselected)
Migrations: none
Paid calls: scripts/record-replies.sh, 34325 tokens (about 6.9 cents), 27 live checks passed
Tests whose expected result changed:
- test_script: prompt story key set gains `section`; offline open asserts "November 8" (open now says the date as spoken); fallback expectations use the template (`FALLBACK_OPEN.format(date_spoken=...)`); test helper opens (`answer`, `reframed`) now meet the open check.
- test_judge: `story_texts` strips the label; custom opens carry the date and section; the yesterday test compares stored (labelled) text.
- test_rank no_source_fills_more_than_three_slots: the multi-source story now leads, the three Formula 1 stories follow.
- test_eligibility single-source flag test: flags [False, True] (corroborated story leads).
No assertion removed.
Deviations from the brief: the lead rule follows the spec literally (highest importance among corroborated non-exploration picks, even if pick 1 is corroborated), and is skipped on a backfill so `keep` order holds.
Questions for the orchestrator: none

## Fix round 1

Status: DONE
- `_judged` (src/earbrief/script.py): the rewrite's open is checked with a throwaway `ScriptReport()` and no log line. `report.open_template` and the fallback log line are set only when the rewrite is kept and its open was replaced by the template.
- New test `test_a_rejected_rewrite_with_a_failing_open_leaves_the_first_drafts_open` (tests/test_episode_structure.py): `open_template` False, first draft's open stored. The kept-rewrite test still passes.
- tests/fixtures/frozen/2026-11-15-tech-and-politics.json: description now says "led by a business story".
- tests/test_script_regression.py: docstring corrected (the lead's story id is checked in test_rank, not here).
- Deviation to note: the open is checked against the stories that air, after grounding, not before grounding as the spec says. Identical when nothing drops.
- Prompt and payload unchanged; `scripts/record-replies.sh` not run. Tests: scripts/test.sh, all checks passed. No test expectation changed.

## Fix round 2

Status: DONE
- `_judged` (src/earbrief/script.py): the kept-rewrite fallback log line now names the reason as well as the date ("failed its check in the judge's rewrite (no date); using the template"). The reason comes from `opening.check` on the rewrite's open against the airing sections; the text is not logged.
- Rejected-rewrite behaviour unchanged (no log, `open_template` False).
- Prompt and payload unchanged; no paid call. No test changed; `test_a_kept_rewrite_with_a_failing_open_logs_the_date_and_reason_only` passes unchanged.
- Tests: scripts/test.sh, 1248 passed, 0 skipped, 0 failed (27 live deselected); all checks passed.

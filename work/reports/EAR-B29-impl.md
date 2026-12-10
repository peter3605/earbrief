# EAR-B29 implementation report

Status: DONE
Summary: `signals.py` holds the one signal SQL (thumb, else latest app complete/skip). The profile
update, arm counts, seed fade and the `follow_up` column all read it. `/admin/metrics` has an
"App listening (last 30 days)" section.

Files changed:
- src/earbrief/signals.py (new): `SIGNALS_CTE`, taking `:listener` and `:rated_before`
- src/earbrief/profile.py (changed): `_RATINGS`, `rated_segments` read signals; `Rating.from_app`; `UpdateResult.from_app`; log line gains "(N from app)"
- src/earbrief/script.py (changed): `_CANDIDATE_COLUMNS` prepends the CTE; `follow_up` reads `signals`
- src/earbrief/metrics.py, src/earbrief/web/templates/metrics.html (changed): `_APP_LISTENING`, `AppListening`, new section with caption, th scope, total row, empty sentence
- README.md (changed): profile update, follow_up_bonus, listen-events and metrics notes
- tests/test_signals.py (new); tests/test_follow_up.py, tests/test_metrics.py (changed, tests appended only)

Done when:
- Signals: test_signals.py (thumb wins both ways, latest wins, start/stop nothing, non-story and other listener ignored, cutoff on received_at)
- Profile: test_a_completed_or_skipped_segment_acts_as_a_thumb, test_thumbs_and_events_mix_in_one_update, update log test, seed fade test
- Bandit: test_exploration_rewards_come_from_completes_and_skips, thumbs-down-beats-completion, normal-slot tests
- follow_up: five new tests in test_follow_up.py
- Metrics: four new tests in test_metrics.py (two listeners, latest wins, start-only, total, empty, token, 404)
- EI-11: existing tests unchanged and passing; test_another_listeners_events_change_nothing_for_the_first
- EI-8: log test asserts no event contents; no ids logged
- README updated
- Narrowed run passed

Tests: scripts/test.sh (narrowed: signals, profile, bandit, follow_up, metrics, rank, listen_events), 200 passed, 0 skipped, 0 failed
Last line: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none. Metrics' "seed versus learned" chart still counts thumbs only (existing tests pin it); the spec did not ask to change it.
Questions for the orchestrator: none

Review follow-up: docstring. Module docstring in profile.py reworded (no code or test change). scripts/test.sh tests/test_profile.py ended: `== all checks passed`

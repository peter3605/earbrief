# EAR-B32-ci test report

Status: PASS
Suite: scripts/test.sh, 2026 passed, 0 skipped (27 deselected), 0 failed. Last line: `== all checks passed`

Done when:
- The test passes whatever the real date is: proven by the fixed seed. test_a_single_primary_is_reported_in_todays_short_form now sets the primary's started_at to STARTED (2026-01-01) before check(at("2026-12-03T11:30")). The only code that compares started_at with the injected now is delivery.missed_listeners (`started.started_at >= five`), so pinning started_at removes the only real-clock input. Cause confirmed: migration 0023 adds started_at with DEFAULT now(), so a fresh CI database gives the primary the real time.
- scripts/test.sh passes: yes, quoted above.

Checks asked for:
- Test-only: `git status` shows only tests/test_delivery_tick.py modified (plus the brief and report in work/). src/ is untouched.
- Not weakened: the diff adds the 4-line UPDATE only. The exact-string assertion `== "No episode published for 2026-12-03 (status: no episode)."` and the single-push unpack are unchanged.
- Other tests mixing a fixed at(...) with real-clock seeding: none.
  - Other check_tick tests (LA, multi-zone, failed, started-after-05:00) run at 13:30 to 16:30 UTC. In December that is 08:30 to 11:30 ET, outside the primary's 06:00 to 07:00 window, so the primary's started_at is never read. Their own listeners are seeded through zoned(started=STARTED) or an explicit at(...).
  - due()/tick tests: due_listeners only filters `started_at IS NOT NULL`, which does not depend on the date.
  - Probes check_published tests (flag off) use dt.datetime.now(UTC).date() on both sides. guards._JOINED_AFTER_RUN compares started_at with a morning_runs row for that same real date, so they are consistent.
  - Probes tick tests use fixed at(...) and fixed episode dates, and none read started_at against now.
- Code question from the brief: migration 0023's ADD COLUMN ... DEFAULT now() fills existing rows with the migration time, so production's primary has an old, non-NULL started_at. No code change is needed. I agree with the implementer.

Tests added:
- none (nothing else to fix)

Failures:
- none

Beyond the brief: none
Notes: I did not shift the real clock. The proof rests on the pinned seed and on missed_listeners being the only started_at-vs-now comparison. The suite took 22m47s.

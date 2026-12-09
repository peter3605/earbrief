# EAR-B32-ci: CI fails on a delivery-tick test that depends on the real clock

Story: https://www.notion.so/429074d920fe8131a051fdf7aa3649c4 (EAR-B32; fix round for CI)
Brief this fixes: `work/tasks/EAR-B32b.md` (commit fb2fe7d)

## What failed
CI run 47289583105 (commit 6e7d7e1, at 2026-12-04 07:54 UTC) failed on one test:

    FAILED tests/test_delivery_tick.py::test_a_single_primary_is_reported_in_todays_short_form
    ValueError: not enough values to unpack (expected 1, got 0)   (tests/test_delivery_tick.py:725)

`check(conn, at("2026-12-03T11:30"))` sent no push. The same test passed locally on 2026-12-04, earlier
in the day.

## Likely cause (confirm it; don't assume)
The check runs at a fixed time, but the primary's `started_at` (or a similar column, such as its
seeded `created_at`, or `episode_date` from `dt.date.today()`) probably comes from the real clock.
After the 3rd that makes the primary look like "a listener who started after 05:00 local today", so
the check leaves them out. Find what the result actually depends on.

## What to do
- If only the test depends on the clock: make it deterministic. Seed the timestamp it depends on
  explicitly, relative to the injected `now`, as the other tests in this file do (`started=`). Do not
  weaken what it asserts: it must still prove that a single missed primary gets today's short form.
- If the code depends on the real clock where it should use the injected `now`, or if it would leave
  out a real primary in production (for example, a primary row whose `started_at` is NULL or set
  after the fact), fix the code in `src/earbrief/guards.py` or `delivery.py`. Say which in the report.
- Look for other tests in `tests/test_delivery_tick.py` and `tests/test_delivery_tick_probes.py`
  that mix a fixed `at(...)` with real-clock seeding, and fix them the same way. List them.
- Don't change any other behaviour.

## Done when
- [ ] The test passes whatever the real date is. Prove it in the report, e.g. by running the two
  files with the clock-dependent default shifted (a fixture or freezegun is not available; don't add
  dependencies), or by showing the seeded value is now fixed.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## Report
`work/reports/EAR-B32-ci-impl.md`, under 40 lines.

## Running the suite
- Run `scripts/test.sh` once, with run_in_background on the Bash call, then end your turn and wait
  for its notification. It takes about 30 minutes.
- No wait loops of any kind (until, sleep, pgrep, Monitor polling).
- Never more than one suite at a time. Running the two delivery-tick files first is fine, the same
  way.

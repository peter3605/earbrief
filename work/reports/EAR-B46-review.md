# EAR-B46 review report

Verdict: PASS (round 2, at the end). Round 1 was CHANGES; its findings are condensed below.
Summary: The page, routes, guards, escaping and copy match the spec, the routes stay thin and the tests are
strong. Reviewed by reading; I ran no tests in either round.

Findings (round 1):
- [Blocker, FIXED] src/earbrief/onboarding.py, `import_shows`: `save_seed` always set `seeded_at = now()`, so each
  import that added a show restarted the exploration schedule (3 slots a day, then 2, instead of 1; DESIGN 9.0 point 6).
- [Note] src/earbrief/onboarding.py, `import_shows`: interests are read before the embedding call and written after it
  with no lock, so two different files sent at once can lose one file's shows. Rare, and importing again repairs it. Do
  not hold a `FOR UPDATE` lock on the listener across the model call: it would block that listener's episode inserts.
- [Note] src/earbrief/opml.py:72: the DOCTYPE check reads raw bytes, so by reading, a UTF-16 file with a DOCTYPE gets
  past it and only expat's own expansion limit applies. Older than this change (`/setup` and the API share it).
- [Note] src/earbrief/opml.py:76-79: catching LookupError and ValueError also repairs `/setup` and the API sign-up.

Invariants checked: EI-3, EI-4, EI-8, EI-9, EI-10, EI-11 all hold.

## Round 2

Verdict: PASS
- Fixed: `save_seed` has `keep_seeded_at`, off by default; the upsert then keeps an existing date and sets a NULL one.
  Only `import_shows` passes it, so `/setup`, sign-up and add-listener still set the date. The value is a bound
  parameter, and there is no migration.
- Tests: the kept date, the NULL date, `/setup` and sign-up are each covered, and one test uploads twice through the
  route and compares the exploration slots. `snapshot()` and `stored()` now include `seeded_at`. The tester reports that
  three tests fail without the fix, and 340 passed over 12 files with it.
- By file times, the only source files changed since round 1 are profile.py and onboarding.py.
- Specs: `your-mix.md` states the rule and matches the code. The addresses in `onboarding.md`, `today-page.md` and
  `time-zone-delivery.md` are right. `account-pages.md` keeps the old sections under a pointer to `your-mix.md`, which
  is clear enough.
- New findings: none.

For the orchestrator: the UTF-16 DOCTYPE gap could be its own small story. Still yours: the after-merge item (import a
real export from a phone), and a green CI run on the pushed commit, since the full suite was not run (rule 14).

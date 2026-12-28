# EAR-B57: Close two gaps in the podcast import

Story: https://app.notion.com/p/444074d920fe811bb9c6d85a4573b61c
Depends on: EAR-B55

## Goal
A DOCTYPE is refused in every encoding, and two files imported at the same moment both keep their shows.

## Context to read
- `docs/specs/your-mix.md`, "Importing shows after sign-up" (the contract), `docs/decisions/0037-import-transactions.md`
- `src/earbrief/opml.py`, `src/earbrief/onboarding.py` (`import_shows`, `lock_listener`), `src/earbrief/profile.py`
  (`build_seed`, `save_seed`, `Seed`), `src/earbrief/web/app.py` (`account_mix_shows`, `get_tx`, `_session_user`, `mix_page`)
- `tests/test_opml.py`, `tests/test_your_mix.py`, `tests/test_your_mix_probes.py`, `tests/test_topic_mix.py` (two-connection
  tests with cleanup), `tests/test_onboarding.py` (`OSite` overrides)

## What to build
Write the two failing tests FIRST, run them against the current code, and quote each failure in your report. I have already seen
a UTF-16 file (with a byte-order mark) carrying a DOCTYPE and an entity get through `ET.fromstring`; the second gap is not proven. If it turns out
not to exist, keep the test and say so.

- `opml.py`: refuse a DOCTYPE through the parser, for example a `TreeBuilder` subclass with a `doctype` method that raises. Trap:
  `OPMLError` is a `ValueError`, and the existing `except` would rewrap it as "not XML: ..."; the message must stay
  "a DOCTYPE is not allowed". Remove the byte search. `/setup` and the API use the same function.
- `onboarding.import_shows` in three steps as the spec says. `Seed` may carry the statement vectors (default empty).
- The route takes a small dependency that returns the transaction opener (`app.state.engine.begin`), and not `Tx` or `CurrentUser`,
  which hold a transaction until it returns. Tests with a shared connection override it to hand that connection back without
  committing. The `conn` fixture's work must never be committed: it has truncated the dev database.
- The renewed session cookie, CSRF guard, limit, statuses and messages stay as they are.
- `onboarding.py` module docstring: "The ranking does not read the table yet" is out of date; point to `topic_mix.py`.
- README if it describes the import's behaviour. `docs/` is the orchestrator's.

If the new code fails, an import saves nothing and says so; the morning run is not involved.

## Out of scope
- Typed words, sign-up and `/setup` calling a model inside their transaction. `lock_listener` stays `FOR NO KEY UPDATE` (EAR-B55),
  though the story's note says `FOR UPDATE`. No migration, dependency, setting or wording change.

## Done when
- [ ] A UTF-16 file with a DOCTYPE failed the new test before the fix. After: refused with "a DOCTYPE is not allowed" in UTF-8,
      UTF-8 with a byte-order mark, UTF-16 little and big endian with a mark, and Latin-1, with and without an internal subset; other
      encodings are refused too, whatever the message. A normal UTF-16 export without a DOCTYPE imports with its accented names intact.
- [ ] Two real connections import two different files for one listener with both model calls in flight at once: both files' shows are kept,
      typed interests first and in order, each call made one embedding request. Also: the same file twice adds each show once; the 300
      cap holds after the merge; the merged vector matches the spec's formula, and with no conflict it is the exact mean as today.
- [ ] While the model call runs, the import has no open transaction: tested through the real route with a real engine, for example
      by reading `pg_stat_activity` / `pg_locks`, or by saving topics and taking the listener's lock from another connection
      inside the fake model. The rate-limit event is already committed.
- [ ] Typed interests, topics, ratings, rules, arms, the learned vector and `seeded_at` are unchanged by an import, conflict or
      not; no import makes more than one budgeted model call; a failed call stores nothing.
- [ ] An account deleted during the call: nothing stored, the 404 notice, no 500.
- [ ] The log still holds counts only. Existing import tests keep their strength; README checked; narrowed suite passes.

## Running the checks
`caffeinate -i scripts/test.sh <one to three files>`, foreground, timeout 600000 ms, one run at a time. `FRESH_DB=1` in front clears
rows left by a killed run. Cover opml, your mix (and probes), topic mix, onboarding (and probes), API onboarding (and probes),
account pages and the profile tests. Add each new test file's measured time to `tests/durations.json`, then run `tests/test_shards.py`.

## After merge (Peter)
Nothing.

## Paid calls
None.

## Invariants
EI-4 (only the session user's own listener), EI-8 (no titles or file contents in logs), EI-11 (no client means "unavailable").

## Changes

Fix round 1, 2026-12-28, from the "Should fix" in `work/reports/EAR-B57-review.md`. Only `src/earbrief/opml.py` and its tests.

- Problem: raising in `doctype` may not stop expat until the current `feed` call ends, so entities after the DOCTYPE could still be
  declared and expanded. The old byte search refused such a file before parsing it.
- Measure first: a file under 2 KB with nested entities used in the body (UTF-8). Record in the report the time or peak memory of
  `opml.parse` before and after the change. Keep the nesting modest (expat's own limit is on); do not try to exhaust the machine.
- Fix: feed `XMLParser` in slices inside the existing `try`, then `close()`. The reviewer's 64 KB is too big: a whole nested-entity
  file fits in the first slice. Use slices small enough that no useful expansion fits beside the DOCTYPE (64 bytes to start with), and
  check that a 1 MB export (`MAX_OPML_BYTES`) still parses quickly; record that time too. Expat may hold back part of a small feed, so
  confirm by measurement that the event comes early.
- Test: such a file is refused with "a DOCTYPE is not allowed", and parsing stops there. Prefer a check that does not depend on
  timing, such as the bytes fed before the refusal. It must fail on the code as it is now.
- If measurement shows there was no cost, keep the code as it was, say so in the report, and give the reason in a comment.
- All existing encoding tests stay and pass unchanged.

Fix round 2, 2026-12-28. "Remove the byte search" above was my mistake: slicing still lets a comment-padded file expand 50 MB, which
the search refused unparsed. Only `src/earbrief/opml.py`, `tests/test_opml.py` and, if it needs it, the README sentence.

- Put the byte search back in front of the parser: `<!DOCTYPE`, any case, as ASCII bytes and as UTF-16 little and big endian.
- Keep `_NoDoctype` as the second check. Remove the 64-byte slicing and its comment; go back to one `ET.fromstring` call.
- Replace `test_parsing_stops_at_the_doctype` (new in round 1, never committed) with one that proves the parser is never given such a
  file, in UTF-8 and both UTF-16 orders, including one padded with a long comment before the DOCTYPE. It must fail without the search.
- Add a test that the event still refuses a DOCTYPE when the search finds nothing (switch the search off in the test).
- Measure the 600 KB comment-padded file again and record it. All other tests stay and pass unchanged.

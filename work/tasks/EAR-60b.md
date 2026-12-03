# EAR-60b: Delete an account: every listener row, its audio, and retired spend

Story: https://www.notion.so/429074d920fe81038ac7e0358cba4120 (EAR-60's deletion part, split by
decision 0012)
Depends on: EAR-60, EAR-59 (done)

## Goal
A signed-in listener can delete their account from `/account/delete`. Every row keyed by their
listener or user goes in one transaction, their audio leaves the box through a queue the worker
drains, and the day's global spend never drops because of a deletion (DESIGN §18.9).

## Context to read
- `docs/specs/account-deletion.md`: **the contract**. Build exactly this, and report any part you
  cannot.
- `docs/decisions/0013-account-deletion.md`: why audio goes through a queue, why deletion refuses
  during a build, why the admin cannot delete.
- `docs/DESIGN.md` §18.9 (deletion and retired spend) and §18.11 (logic in service modules).
- `docs/specs/account-pages.md`: access rules, the same-origin check, and the page patterns this
  extends.
- `docs/specs/run-concurrency.md` (the global cap) and `src/earbrief/guards.py`
  (`global_spent_cents`, `SpendConfig`).
- `docs/specs/first-episode-jobs.md` and `src/earbrief/jobs.py` (`run_next`, `EPISODE_BUILD_LOCK`,
  the quiet-window check).
- `docs/specs/audio-cleanup.md`, `src/earbrief/audio_cleanup.py` and `src/earbrief/run.py`
  (`audio_cleanup_best_effort`: the best-effort pattern the morning step follows).
- `src/earbrief/account.py` and the account routes and templates in `src/earbrief/web/app.py`
  (EAR-60), `src/earbrief/listeners.py` (`PRIMARY`), `src/earbrief/accounts.py`.
- The latest migrations in `migrations/` (0026 is the last) and an existing migration test, for the
  up/down-with-rows pattern.
- `box/docker-compose.box.yml`: confirm the `jobs` and `worker` services mount the audio read-write
  (web mounts it read-only). Report it if one does not; do not change mounts.
- `README.md`: the account pages section (EAR-60) and the audio/cleanup section, which this task
  updates.

## What to build
Everything in `docs/specs/account-deletion.md`:
- Migration `0027_account_deletion.py`: `retired_spend` and `audio_deletions`, additive, with a
  downgrade.
- `global_spent_cents` (and any other sum of the day's spend across listeners you find) adds that
  date's `retired_spend`, priced as `daily_spend` is.
- `account.delete_account(conn, user_id, *, now)` and `CannotDelete`, in one transaction, with the
  refusals, retired spend, the audio queue, the deletes (children first), the user row kept as
  `deleted`, and one log line. Carry-overs from earlier tasks: delete `listener_topics` and `jobs`
  rows before the listener, and `users.listener_id` must be NULL afterwards.
- One function that drains `audio_deletions` (best effort, never raises, touches only
  `episodes/<id>.mp3` and `segments/<id>/` for queued ids). It is called at the start of each
  `jobs run-next` tick, before the quiet-window check, and as its own best-effort step at the end of
  every morning run, **independent of `AUDIO_CLEANUP`**.
- `GET /account/delete` and `POST /account/delete`, with the page text, the typed "delete"
  confirmation, the 400, 409 and 404 cases and the same-origin check; the success page clears the
  session cookie and is `no-store`. A "Delete account" link at the bottom of `/account`, not shown
  to the admin.
- Tests as the spec lists them, and the README.

**Who may see what:** the delete pages follow the account-pages rules (no session or sign-in off →
404; unstarted → 303 to onboarding). The admin or the primary listener's user: 404 on both, and
`delete_account` refuses. After deletion, the old session, the old feed token, `/listen/<old id>`,
`/feedback` and `/audio/<old id>.mp3` give 404 (EI-4).

**The morning run:** the only change is the drain step at the end. If it fails, it logs one line and
the run's exit status and the primary listener's episode are unchanged. With an empty queue it does
nothing.

## Out of scope
- Deleting from S3 (the apps-infra change is Peter's: `docs/checklists/apps-infra/EAR-60b.md`).
- Sending any email. An admin page for deleting other users. Undo or a grace period.
- Changing metrics or `/admin` (EAR-66 counts `retired_spend` in all-listener totals).
- Any change to `raw_items`, its rows or its constraints (EI-7).
- A new dependency. Changing compose mounts or timers.

## Done when
- [ ] **Completeness:** a test finds every table with a `listener_id` or `user_id` column from
  `information_schema.columns`, gives the listener rows in each (plus segments, segment ratings and
  listen events), deletes, and finds none left except in `raw_items`. The `users` row is `deleted`,
  with a placeholder email, `listener_id` NULL and `requested_topics` empty. A second listener's
  rows are untouched.
- [ ] **Spend:** the day's `global_spent_cents` is the same before and after; `retired_spend` holds
  the usage; `pipeline_runs` is not counted twice. Checked by a test.
- [ ] **Refusals:** admin or primary → `CannotDelete("admin")`, nothing deleted, 404 on the pages;
  the build lock held by another connection → `CannotDelete("busy")`, 409 on the page, nothing
  deleted; the lock is released after a success and after a failure. Checked by tests.
- [ ] **Pages:** missing or wrong `confirm` → 400 and nothing deleted; `" Delete "` works; success
  clears the cookie, is `no-store` and shows no listener data; afterwards the old session, feed
  token, `/listen/<old id>` and `/audio/<old id>.mp3` → 404; a foreign `Origin` → 403 and nothing
  deleted; the admin sees no delete link on `/account`. Checked by tests.
- [ ] **Audio:** after deletion, one `run-next` tick removes the files and empties the queue, and
  separately so does the morning run's step with `AUDIO_CLEANUP` unset. A path that cannot be removed
  stays queued, and the tick or run still succeeds. Another listener's files and `cache/` are
  untouched. Checked by tests.
- [ ] **Migration 0027** upgrades and downgrades on a database with rows. Checked by a test.
- [ ] **EI-8:** the deletion log line has no email or token. Checked by a test.
- [ ] Every new page passes the EAR-57 structure test.
- [ ] README updated: account deletion, the audio deletion queue, and that S3 follows once Peter
  applies the apps-infra change.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`: apply `docs/checklists/apps-infra/EAR-60b.md`; then sign
up a test account, let it get an episode, delete it, and check that its files leave the box and S3,
and that the day's spend on `/admin` did not drop.

## Paid calls
none.

## Invariants
- **EI-4:** deletion touches only the session user's listener; afterwards nothing of theirs is
  served.
- **EI-6:** untouched; no episode is created or rebuilt.
- **EI-7:** `raw_items` is never deleted from or changed.
- **EI-8:** no email, token or feed URL in the log line or anywhere else logged.
- **EI-10:** migration 0027 only adds tables.
- **EI-11:** with an empty queue the jobs tick and the morning run behave as today; nothing new needs
  a setting.

## Changes

- After review round 1 (2026-12-03, PASS with one should-fix; see `work/reports/EAR-60b-review.md`
  and the tester's "beyond the brief" point), the spec's step 1 now uses a transaction-scoped lock.
  Fix round 1 does exactly these:
  1. `account.delete_account`: take `pg_try_advisory_xact_lock(jobs.EPISODE_BUILD_LOCK)` instead of
     the session lock; remove the `try/finally` unlock and the `begin_nested` savepoint that existed
     only for it. The lock ends with the transaction.
  2. `_delete_rows` (after `FOR UPDATE`): raise `CannotDelete("admin")` when the user's `listener_id`
     is NULL or is the primary listener.
  3. The docstring says the caller's connection must be in a transaction, not AUTOCOMMIT.
  4. Tests: `test_the_lock_is_released_after_a_success_and_after_a_failure` checks from a second
     connection that the lock is **held** while the deleting transaction is open, and free after its
     commit and after its rollback. Add a test that a second delete of an already-deleted user (no
     listener) raises `CannotDelete` and changes nothing. No other test's expected result changes.
  Also, from the review's notes: drop the no-op lazy import guard for `audio_deletions` in `run.py`
  if `jobs.py` already imports it at top level.

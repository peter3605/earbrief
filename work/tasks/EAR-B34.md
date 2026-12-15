# EAR-B34: Robustness follow-ups: concurrent first Apple sign-in, Apple key-fetch logging, the job timeout branch

Story: https://www.notion.so/42e074d920fe81f1818cd29929719e92
Depends on: EAR-B26c (done), EAR-59b (done)

## Goal
Three small fixes from the EAR-B26a and EAR-59b reviews, which Peter approved on 2026-12-06:
- two first Apple sign-ins for the same person at the same moment both succeed;
- a failure to fetch Apple's keys leaves a warning in the log;
- a first-episode job that times out is settled `failed` at once, even when writing the run row
  fails.

## Context to read
- `docs/specs/api.md`, "Account linking `accounts.py` (B26a)": step 4 is new for this task and is
  the contract.
- `src/earbrief/accounts.py`, `apple_signin`, and `src/earbrief/apple.py`, `AppleKeys._load`.
- `src/earbrief/jobs.py`, `_run_job`: compare the `except (JobTimeout, TimeoutError)` branch with
  the `except Exception` branch below it, which EAR-59b guarded.
- `docs/specs/first-episode-jobs.md`: the stale-job sweep (20 minutes) that is today's only
  rescue.
- Tests: `tests/test_apple.py` (or wherever `apple_signin` and `AppleKeys` are tested) and
  `tests/test_jobs*.py`. Find the EAR-59b test for the error branch and mirror it.
- `work/BLOCKED.md`, the entries answered "EAR-B34": Peter's answers.

## What to build
1. **Concurrent first Apple sign-in** (`accounts.apple_signin`), as the spec's step 4 says.
   - **The lock-wait path.** This is the likely real failure. Two requests by email for the same
     invited or active user both pass step 1, because neither has committed yet. The second then
     waits on `FOR UPDATE`. When it wakes, it sees `apple_sub` already equal to its own `sub`, and
     today's "held by someone" check raises `NotInvited` (403). It must instead sign in as that
     user. Skip the "held by someone" check and the UPDATE when the row already holds this `sub`.
   - **The unique-violation path.** The UPDATE can still fail with a unique violation, when another
     row took that `sub` between the checks and the write. Catch it in a savepoint (`conn.begin_nested()`)
     so the outer transaction survives, then repeat step 1's lookup. If that lookup finds a user who
     can sign in, return it. Otherwise raise `NotInvited`.
   - Catch only the unique violation on `apple_sub`, never every `IntegrityError` blindly.
   - Nothing changes for one request at a time. `AppleConflict` stays as it is.
2. **Apple key-fetch logging** (`apple.AppleKeys._load`). When the fetch or parse fails, log one
   warning on the module logger before raising `InvalidAppleToken("keys")` as today. The warning
   gives the cause: the exception type, plus the HTTP status for a status error. Never log the
   identity token, a nonce or a key. One line per failed fetch; the existing at-most-once-a-minute
   refetch limit already keeps it from flooding.
3. **The job timeout branch** (`jobs._run_job`). Wrap `_account_for_failed_run` in the timeout
   branch in try/except, as the error branch does: log a warning with the exception type, then
   `_finish(engine, job_id, "failed", "timeout")` all the same. The job is settled `failed` with
   reason `timeout` at once, not left `running` for the 20-minute sweep. Return as today.

## Out of scope
- The other B26a notes Peter skipped: users without a listener, the `_run` rename, OPML upload.
- The iOS token-clear race noted in EAR-B26d's review.
- Any change to the stale-job sweep, the job states or the API's error codes.

## Done when
- [ ] Two first Apple sign-ins for the same invited user, by email, on two real database
  connections with the second blocked on the row lock until the first commits, both return that
  user's id. The user ends `active` with the `sub` set once. Test in the `apple_signin` test file,
  using threads or two connections. It must be deterministic: no sleeps used as a race.
- [ ] The unique-violation path is covered, for example:
  - connection X sets `apple_sub = sub` on a second active user and holds its transaction open;
  - connection B runs `apple_signin` by email for the first user and blocks on the unique index;
  - X commits, and B returns the second user's id with no exception and its transaction still
    usable.

  If you find a simpler deterministic way to hit the path, use it and say so in the report.
- [ ] A one-request sign-in, `AppleConflict`, and a lapsed-invite holder giving `NotInvited` all
  behave as before. The existing tests pass unchanged.
- [ ] A failing key fetch (a fetch that raises, and a non-JSON or missing-`keys` document) logs one
  WARNING naming the cause and still raises `InvalidAppleToken`. Checked with `caplog`. The log
  has no token text.
- [ ] In `_run_job`'s timeout branch, if `_account_for_failed_run` raises, the job row is
  `failed` / `timeout` right after the call, a warning is logged, and the return value is as
  today. Test in `tests/test_jobs*.py`, mirroring the EAR-59b error-branch test.
- [ ] `scripts/test.sh --shard 1/5` ... `5/5` each end `== all checks passed`.

## After merge (Peter)
none

## Paid calls
none

## Invariants
- EI-4: the sign-in still returns only the user the `sub` or the verified email belongs to.
- EI-8: no token, nonce, key or email in any new log line.
- EI-9: the timeout branch still tries to record the spend. Only its failure is now survivable.
- EI-11: no new setting. A failure in this code never affects the morning run, which does not use
  jobs.

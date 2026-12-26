# Spec: account deletion

For EAR-60b (split from EAR-60, decision 0012). Builds DESIGN §18.9 on the account pages
(`docs/specs/account-pages.md`), the global cap (`docs/specs/run-concurrency.md`), the jobs runner
(`docs/specs/first-episode-jobs.md`) and audio cleanup (`docs/specs/audio-cleanup.md`). Decision
`docs/decisions/0013-account-deletion.md` records the choices. The design wins where this file
differs.

## Storage

Migration `0027_account_deletion.py` (additive, EI-10):

```sql
CREATE TABLE retired_spend (
    episode_date    date PRIMARY KEY,
    tokens          bigint NOT NULL DEFAULT 0,
    tts_characters  bigint NOT NULL DEFAULT 0
);

CREATE TABLE audio_deletions (       -- files the worker must remove; web's audio mount is read-only
    episode_id   bigint PRIMARY KEY,  -- no FK: the episode row is already gone
    queued_at    timestamptz NOT NULL DEFAULT now()
);
```

Neither table has a listener or user column.

## The global cap counts retired spend

`guards.global_spent_cents` (and anything else that sums the day's spend across listeners) adds that
date's `retired_spend` row, priced exactly as `daily_spend` is (`SpendConfig.cents` on tokens and
characters). Deleting an account never lowers the day's global total. The metrics page's cost
history is the primary listener's only and is unchanged; EAR-66 counts `retired_spend` in any
all-listener total.

## The service function

`account.delete_account(conn, user_id, *, now) -> None` in `src/earbrief/account.py`, one
transaction:

1. **Refusals** (raise, change nothing):
   - `CannotDelete("admin")` for a user with `is_admin`, or whose listener is `listeners.PRIMARY`.
   - `CannotDelete("busy")` if `pg_try_advisory_xact_lock(jobs.EPISODE_BUILD_LOCK)` fails (the
     morning run or a job is building episodes). The lock is transaction-scoped: it is held until the
     deleting transaction commits or rolls back, so no build can start between the deletes and the
     commit. The caller's connection must be in a transaction (not AUTOCOMMIT).
   - `CannotDelete("admin")` also when, after the row lock in step 2, the user has no listener (a
     second request that waited behind a first deletion).
2. Lock the user row and the listener row `FOR UPDATE`.
3. **Retire spend:** add the listener's `daily_spend` rows, per date, into `retired_spend` (upsert,
   adding). `pipeline_runs` is not added (it records the same usage).
4. **Queue audio:** insert every one of the listener's episode ids into `audio_deletions`
   (`ON CONFLICT DO NOTHING`).
5. **Delete** every row keyed by the listener or the user, children first: `segment_ratings`,
   `listen_events` and `segments` (through the listener's episodes, or by cascade), `preferences`,
   `episodes`, `profile`, `bandit_arms`, `candidate_outcomes`, `daily_spend`, `pipeline_runs`,
   `feed_tokens`, `listener_topics`, `jobs`, `signin_links`, `sessions`; then the `listeners` row.
   Any other table with a `listener_id` or `user_id` column found by the implementer is included.
   `raw_items` is the one exception (append-only, EI-7; its `listener_id` is only ever the admin's).
6. **The user row stays:** `status = 'deleted'`, `email = 'deleted-<32 random hex>@deleted.invalid'`,
   `listener_id = NULL`, `requested_topics = '{}'`. The address can sign up again.
7. Log one line: `account deleted: user <id>, listener-<id>, <n> episodes` (no email, no token: EI-8).

The deleted listener's feed token, sessions and links are gone, so its feed, pages and audio URLs
are 404 from the next request (EI-4).

## Audio files

Web cannot remove files. The worker removes, for each `audio_deletions` row, `episodes/<id>.mp3` and
`segments/<id>/` under `AUDIO_DIR`, then deletes the row. A missing file counts as removed. The
removal runs:
- at the start of each `jobs run-next` tick, before the quiet-window check (the jobs timer runs
  every minute once Peter installs it), and
- at the end of every morning run, beside the audio cleanup step but **whether or not
  `AUDIO_CLEANUP` is set** (its own best-effort step in `run.py`), so it happens at least daily even
  without the jobs timer. An empty queue changes nothing, so the run behaves as today until someone
  deletes an account (EI-11).

One function, best effort: a path that cannot be removed stays queued and is retried next time; any
error is logged as one line and never fails the job tick or the morning run. Only names that are an
id from `audio_deletions` are touched, never anything outside `episodes/` and `segments/`; `cache/`
has its own rules, below. This is the only exception to audio cleanup's "an episode id with a row in `episodes`"
rule.

### The voice cache (EAR-B40, decision 0029)
The cache holds the listener's voiced texts under a hash of the text, so the keys must be worked out
before the segments go.

- **Table** `cache_deletions (cache_key text PRIMARY KEY, queued_at timestamptz NOT NULL DEFAULT
  now())`, migration 0033, additive (EI-10). It holds hashes only, and no listener or user column.
- **Queue:** `_delete_rows`, before it deletes `segments`, works out `segment_cache_key` for every
  segment of the listener's episodes and inserts the keys (`ON CONFLICT DO NOTHING`). Web and worker
  share the voice settings in `box/docker-compose.box.yml`, so the keys match. If they cannot be
  worked out (a bad `TTS_SETTINGS`), log one line (exception type only), queue none and delete the
  account all the same: the 7-day cleanup removes the files.
- **Drain:** in `audio_deletions.drain`, after the episode files and in a transaction of its own, so
  neither part can stop the other. For each queued key: if any remaining segment has that key,
  keep the file and drop the row; otherwise remove `cache/<key>.mp3`, a missing one counting as
  removed, and drop the row. A file that cannot be removed keeps its row. A key that is not 64
  lowercase hex characters is never turned into a path. With an empty queue, `segments` is not read.
- It runs whether or not `AUDIO_CLEANUP` is set, as the rest of the drain does.
- Texts no segment holds any more (a script written twice, a story dropped at voicing) cannot be
  queued. The 7-day cleanup removes them.

**S3:** the host's audio sync copies with no `--delete`. `docs/checklists/apps-infra/EAR-60b.md`
adds `--delete`, so an object goes from S3 within an hour of its file leaving the box. Until Peter
applies it, S3 copies go when the EAR-65 lifecycle rule expires them.

## Pages

- **`/account`** gets a "Delete account" link (not a button) at the bottom, except for the admin.
- **`GET /account/delete`** (signed-in and started, as the other account pages; the admin gets 404):
  - says plainly what is removed (episodes and their audio, ratings, rules, topics, profile, feed
    link, sign-ins), that it cannot be undone, and that backups holding it expire on their own
    schedule (link to `/privacy`);
  - a form `POST /account/delete` with a text input labelled "Type delete to confirm"
    (`name="confirm"`) and a `.button--danger` "Delete my account".
- **`POST /account/delete`** (same-origin check, as other session POSTs):
  - `confirm` not equal to `delete` (case-insensitive, trimmed): 400, the page re-rendered with a
    `role="alert"` notice, nothing deleted.
  - `CannotDelete("busy")`: 409, the page with a `role="alert"` "We're making episodes right now.
    Try again in an hour.", nothing deleted.
  - Admin: 404.
  - Success: the session cookie is cleared, and a page "Your account is deleted." (200, no listener
    data, `Cache-Control: no-store`) with a link to `/`.

## What stays as it is
- The morning run and jobs change only by the audio-deletion step.
- `/admin`'s and metrics' views of the primary listener are unchanged.
- No email is sent on deletion.

## Tests
- **Completeness:** set up a listener with rows in every table that has a `listener_id` or
  `user_id` column (found from `information_schema.columns`, so a table added later fails this
  test until it is handled), plus segments, segment ratings and listen events. Delete. Every such
  table has no row for that listener or user, except `raw_items`, and the `users` row is `deleted`
  with a placeholder email, `listener_id` NULL and no requested topics. Another listener's rows
  are untouched.
- **Spend:** the day's `global_spent_cents` is the same before and after; `retired_spend` holds the
  usage; `pipeline_runs` usage is not added twice.
- **Refusals:** admin → nothing deleted and 404 on the page; the build lock held elsewhere → 409,
  nothing deleted.
- **Pages:** wrong or missing `confirm` → 400; success clears the cookie; afterwards the old
  session, the old feed token, `/listen/<old id>` and `/audio/<old id>.mp3` give 404; a foreign
  `Origin` → 403.
- **Audio:** after deletion and one `run-next` tick (and separately, the morning run's step, with
  `AUDIO_CLEANUP` unset), the
  files are gone and `audio_deletions` is empty; a file that cannot be removed stays queued; another
  listener's files, and cache files no queued key names, are untouched.
- **Migration 0027** upgrades and downgrades with rows.
- **EI-8:** the log line has no email or token.

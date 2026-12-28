# Spec: delivery by time zone

For EAR-B32 (tasks EAR-B32a and EAR-B32b). Decision: `docs/decisions/0015-time-zone-delivery.md`.
The design wins where this file differs; DESIGN §18.6–18.8 describe the behaviour with the flag off.

## Part A (EAR-B32a): the listener's time zone

### Schema
Migration `0028_listener_time_zone.py`: `listeners.time_zone text NOT NULL DEFAULT
'America/New_York'`. Additive (EI-10): existing rows, the primary included, get ET.

### Module
In `src/earbrief/listeners.py` (or a small `time_zones.py` beside it):
- `TIME_ZONES: tuple[str, ...]`: the sorted names from `zoneinfo.available_timezones()`, without
  the legacy aliases that are not `Area/City` (keep `UTC`). If the set is empty in the image, the
  implementer stops and reports (a `tzdata` dependency would be Peter's call).
- `valid_time_zone(name: str) -> bool`: `name in TIME_ZONES`.
- `set_time_zone(conn, listener_id, name) -> None`: raises `ValueError` on an invalid name; scoped
  by `listener_id` (EI-4).
- `listener_time_zone(conn, listener_id) -> ZoneInfo`.

### Onboarding (step 1, `/onboarding/topics`, since EAR-B44)
- A labelled `<select name="time_zone">` ("Your time zone", with a hint from `docs/specs/delivery-words.md`)
  listing `TIME_ZONES`, with `America/New_York` selected in the HTML.
- A small inline script (same style as the page's existing one) selects the browser's zone
  (`Intl.DateTimeFormat().resolvedOptions().timeZone`) when it is in the list. No script: ET stays
  selected.
- On POST, the zone is validated and saved before `onboarding.complete`. A missing field means
  ET; an invalid one re-renders the step with an error and saves nothing (the form's other
  fields keep their values, as the page does for its other errors).

### Account (`/account/mix`)
- A separate small form on that page, `POST /account/time-zone`, with the same select (current zone
  selected) and the same CSRF and session checks as the page's topics form. Success redirects back
  with a "Saved" notice as the topics form does; invalid re-renders with an error.
- Signed out or deleted: as every `/account` route today.

### What does not change in part A
No schedule, date or check reads the time zone yet. The flag below does not exist yet.

## Part B (EAR-B32b): the hourly tick

### Settings
- `DELIVERY_BY_TIME_ZONE`: `1`/`true` turns it on. Unset or anything else: off, and every command
  behaves exactly as today (EI-11).
- `SHARED_REFRESH_MINUTES`: integer, default 180, clamped to 30–1440. Only read when on.
Neither is set in `box/docker-compose.box.yml` by this task.

### Commands
| Command | Flag off | Flag on |
|---|---|---|
| `worker` | today's run (UTC date, every started listener) | a tick |
| `worker --tick` | logs one line "delivery by time zone is off" and exits 0, building nothing | a tick |
| `check-published` | today's check | a tick check |
| `check-published --tick` | exits 0, checking nothing, sending nothing | a tick check |
| `jobs run-next` | today | as today, but the episode date as below |

### A tick (at instant `now`, UTC; `now` is injectable for tests)
1. For each started listener (`started_at IS NOT NULL`), `local = now` in its zone, `D =
   local.date()`. It is **due** when `05:00 <= local.time() < 06:00` and it has no published
   episode for `(listener, D)`.
2. No listener due: record nothing, exit 0.
3. Shared stages run first when the primary listener is due, or when the last finished shared
   stages are older than `SHARED_REFRESH_MINUTES` (record when they finish, e.g. on `morning_runs`
   or a small additive table; the implementer chooses and reports). Otherwise the tick reuses the
   stories already built.
4. Due listeners are built as today's run builds them (primary first if due, the advisory lock,
   `LISTENER_CONCURRENCY`, the per-listener and global caps), each with `episode_date = D` for
   **its own** zone. A rerun of the same tick changes nothing for a published `(listener, D)` and
   resumes a failed one (EI-6).
5. The stories a listener's episode may use end at `now`, and the lookback is as long as today's.
   No story published after the tick may be used. The implementer reports where the story window is
   computed and how it now follows the listener's date.
6. `morning_runs`, `global_cap_alerts` and `daily_spend` stay keyed by `episode_date`; with the flag
   on, that is a local date. `jobs`' "latest built date" logic keeps working (report how).

### The tick check
Each started listener whose local time is in `[06:00, 07:00)` and whose `started_at` is before
05:00 local on `D`: if `(listener, D)` is not published, it is named in one ntfy push per check
run, in the same format as today. Database unreachable: alert as today.

### First-episode jobs (flag on)
The job's episode date is the listener's local date if their local time is 05:00 or later,
otherwise the day before. Everything else about jobs is unchanged.

### What happens to the primary listener if the new code fails
Flag off: nothing new runs. Flag on: the primary (ET) is due in the tick that starts at 05:00 ET and
is built first, as today; an error choosing or building another listener never stops his.

### Tests (both parts with TestClient / the test database)
- Part A: the migration on a database with rows (the primary gets ET); onboarding saves the zone,
  rejects an invalid one, defaults to ET without the field; `/account/time-zone` saves, rejects,
  404s/redirects for signed-out like its siblings; another listener's zone never changes (EI-4).
- Part B, with an injected `now`, in December and in July (DST):
  - a Los Angeles listener is due at 13:00 UTC in December (05:00 PST), not at 05:00 UTC;
  - a London listener is due at 05:00 UTC in December and at 04:00 UTC in July;
  - an `Pacific/Auckland` listener's `episode_date` is a day ahead of the UTC date;
  - flag off: `worker` behaves as today (UTC date, everyone), `--tick` builds nothing;
  - the shared stages run when the primary is due, are reused within `SHARED_REFRESH_MINUTES`
    otherwise, and run again after it;
  - the tick check names an LA listener at 14:30 UTC in December with nothing published, and not at
    13:30 UTC; it sends nothing with the flag off and `--tick`;
  - a job before and after 05:00 local gets yesterday's and today's local date.

## Apps-infra (Peter)
`docs/checklists/apps-infra/EAR-B32.md`: two hourly timers on the box (`earbrief-tick`, `worker
--tick` at minute 0; `earbrief-check-tick`, `check-published --tick` at minute 0), then
`DELIVERY_BY_TIME_ZONE=1` in the box compose or `/earbrief/DELIVERY_BY_TIME_ZONE`, then removing the
05:00 and 06:00 ET timers and moving the `earbrief-run-silent` alarm to `Job=tick`. The timers can
go in at any time; the flag and the removal go together, on one day outside 04:45–07:00 ET.

## As built (EAR-B32b)
- Shared-stage freshness is in a new table, `shared_stage_runs` (migration 0029). `morning_runs`
  is written only by ticks that include the primary, so it still means "the primary's run" for the
  jobs quiet window and `latest_built_date`.
- A real tick's story window ends at `now + 30 minutes` (`WINDOW_SLACK`). The reason: items
  without `published_at` are dated by `fetched_at`, which is after the tick starts. An item
  published later than that is never used. Tests with an injected `now` use no slack.
- `worker --date D` stays the dated classic run (every started listener), with the flag on or off.
  `--tick` together with `--date` is rejected.
- A failure of a listener other than the primary is logged by id and skipped. The tick then exits 1,
  so the box's JobFailed alert fires.

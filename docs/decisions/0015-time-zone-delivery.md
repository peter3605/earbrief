# 0015: Delivery by time zone

Date: 2026-12-03. Story: EAR-B32. Spec: `docs/specs/time-zone-delivery.md`.

## Decision

- **Each listener has an IANA time zone** (`listeners.time_zone`, default `America/New_York`, so
  every existing listener, the primary included, keeps today's schedule). It is asked on the last
  onboarding step, preselected from the browser by a small inline script, and can be changed on
  `/account/topics`. Any `Area/City` name in the image's time zone database, or `UTC`, is accepted; legacy aliases (`US/*`, `Etc/*`) and anything else are not.
- **The scheduler is an hourly tick, behind a flag.** `DELIVERY_BY_TIME_ZONE` is off by default:
  the morning run, the check and the first-episode jobs behave exactly as today (EI-11). When on,
  each tick builds the listeners whose local time is in `[05:00, 06:00)` and who have no published
  episode for their local date. With whole-hour offsets exactly one hourly tick falls in that
  window, so each listener gets one attempt a day, as today, and resumes are unchanged (EI-6). A
  missed tick is not caught up automatically: the check alerts, and Peter reruns. We chose this
  over a catch-up window because retries every hour would multiply the spend of a failing run.
  Zones offset by :30 or :45 start at 05:30 or 05:45 local; that is accepted and documented.
- **Two new commands that do nothing while the flag is off** (`worker --tick`,
  `check-published --tick`), so Peter can install the hourly timers before anything changes. Setting the flag and removing the
  old 05:00 and 06:00 ET timers go together, on one day outside 04:45–07:00 ET: the flag on with an
  ET timer left would start two runs at 05:00 ET, and the ET timers gone with the flag off would build
  nothing. With the flag on, the plain commands behave as a tick too.
- **`episode_date` is the listener's local date** when the flag is on. With it off it stays the UTC
  date, as today. For an ET listener at 05:00 the two are the same date.
- **The shared stages run in a tick that includes the primary listener**, so his stories are as
  fresh as today. In any other tick they run only when the last shared stages finished more than
  `SHARED_REFRESH_MINUTES` (default 180) ago. Ingest only adds new items, so the extra normalize
  cost is bounded by how many new items arrive. EAR-47's measurements should revisit the default.
- **The missed-publish check is per listener and local.** Hourly, it checks each started listener
  whose local time is in `[06:00, 07:00)`. Exactly one hourly check falls there, so each listener
  is alerted at most once a day without a new table.
- **A first-episode job dates the episode by the listener's local date** when the flag is on:
  before 05:00 local it is yesterday's (the tick builds today's, as §18.6 does at 05:00 ET), from
  05:00 local it is today's.
- **The split.** EAR-B32a stores and asks for the time zone and changes no schedule. EAR-B32b adds
  the tick. Both commit under EAR-B32.

## What it does not change

- The global spend cap stays keyed by `episode_date`, which with the flag on is a local date: one
  "day" of the cap then spans listeners in different zones. Accepted until there are listeners
  outside the Americas and Europe.
- `/admin/metrics` on-time stays "by 06:00 ET" for the primary listener (it only reports him).
- The first-episode quiet window (04:45 ET until the run has finished) stays; it protects the
  primary's run.
- DESIGN §18.1 and §18.8 describe one 05:00 ET run. Updating them is Peter's (Needs Peter).

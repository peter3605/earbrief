# EAR-B32a: Deliver by time zone, part 1: each listener's time zone

Story: https://www.notion.so/429074d920fe8131a051fdf7aa3649c4 (EAR-B32; this is the first of two tasks)
Depends on: EAR-56 (done)

## Goal
Every listener has a time zone: stored on `listeners`, asked on the last onboarding step
(preselected from the browser), and editable on `/account/topics`. Nothing reads it for scheduling
yet; EAR-B32b does.

## Context to read
- `docs/specs/time-zone-delivery.md`, **Part A**: the contract. Build exactly this; report anything
  you cannot.
- `docs/decisions/0015-time-zone-delivery.md`: why, and why part A changes no schedule.
- `docs/specs/onboarding.md` and `src/earbrief/web/app.py` `/onboarding/about` (~1420–1490): the
  step, its error re-rendering and `onboarding.complete`.
- `docs/specs/account-pages.md` and `app.py` `/account/topics` (~1551–1600): the form pattern (CSRF,
  session, "Saved" notice) to copy for `POST /account/time-zone`.
- Templates `onboarding_about.html` (its existing inline script), `account_topics.html`,
  `_account_nav.html`.
- `src/earbrief/listeners.py`; the latest migration `migrations/versions/0027_account_deletion.py`
  for naming and style.
- `tests/test_web_layout.py` and `tests/test_web_layout_probes.py`: the structure, contrast and
  width tests every page passes.
- `README.md`: the onboarding and account sections.

## What to build
- Migration `0028_listener_time_zone.py` (additive, default `America/New_York`).
- `TIME_ZONES`, `valid_time_zone`, `set_time_zone`, `listener_time_zone` as the spec says, scoped
  by `listener_id`.
- The onboarding select and its inline script; validation and saving before `onboarding.complete`.
- `POST /account/time-zone` and its form on `/account/topics`.
- Tests listed in the spec's "Part A" bullet. README: onboarding asks for a time zone, it is
  changed on `/account/topics`, and nothing schedules by it until EAR-B32b.

**Who may see what:** onboarding and `/account/*` need a signed-in session as today; signed out or
deleted gets what those routes give today. A listener can change only their own zone (EI-4).
No new setting.

**Edge cases:** a form posted with no `time_zone` (old cached page) means ET; an invalid or
hostile value (`../../etc`, `<script>`, an empty string, a legacy alias like `US/Pacific` if you
leave aliases out) is rejected and never reaches a template unescaped; the migration on a
database that already has listeners.

## Out of scope
- Any change to the run, the check, jobs, `episode_date`, metrics or the feed (EAR-B32b).
- Showing the zone anywhere else; a search box or grouping for the select; new dependencies (if
  `zoneinfo.available_timezones()` is empty in the test image, stop and report).

## Done when
- [ ] Migration 0028 adds `listeners.time_zone`, default ET; existing rows get ET. Checked by a test.
- [ ] Onboarding's last step has a labelled time zone select with ET preselected in the HTML and a
  script that selects the browser's zone; posting saves the zone, a missing field saves ET, an
  invalid one re-renders with an error and saves nothing. Checked by tests.
- [ ] `/account/topics` shows the current zone; `POST /account/time-zone` saves a valid zone,
  rejects an invalid one, and behaves as its sibling routes for a missing session or CSRF token.
  Checked by tests.
- [ ] One listener's change never touches another's zone (EI-4). Checked by a test.
- [ ] The pages pass the EAR-57 structure, contrast and width tests.
- [ ] README updated.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
none for this part (the apps-infra change comes with EAR-B32b).

## Paid calls
none.

## Invariants
- **EI-4:** the zone is set and read by `listener_id` only.
- **EI-10:** migration 0028 only adds a column with a default.
- **EI-11:** nothing schedules by the zone yet; the run, the feed and the check are unchanged.

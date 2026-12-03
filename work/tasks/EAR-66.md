# EAR-66: Add an admin view of listeners: status, cost, ratings and last episode

Story: https://www.notion.so/429074d920fe81a6aae0e9d73e911e05
Depends on: EAR-54 (done); also uses EAR-60 (`account.latest_episode`) and EAR-60b (`retired_spend`), both done.

## Goal
`/admin/listeners` lets Peter spot one listener costing far more than the rest, or one whose
episodes keep failing: every listener with status, sign-up date, topics, last episode, cost, rating
rate and failed runs, sortable by cost.

## Context to read
- `docs/specs/admin-listeners.md`: **the contract**. Build exactly this, and report any part you
  cannot.
- `docs/DESIGN.md` §18.9 (retired spend) and §18.11 (logic in service modules).
- `src/earbrief/web/app.py`: `require_admin_token`, `admin`, `admin_context`, `admin_metrics` and
  how `/admin` links to metrics with the token; `PRIVATE_HEADERS`.
- `src/earbrief/metrics.py`: the query style, `share()`, the rating-rate SQL (`_STORY_SEGMENTS`,
  `_RATINGS_BY_DAY`), and how `/admin/metrics` picks "today".
- `src/earbrief/guards.py` (`SpendConfig`, `global_spent_cents`), `src/earbrief/runs.py`
  (`PUBLISHED`, outcomes), `src/earbrief/account.py` (`latest_episode`), `src/earbrief/accounts.py`
  (`topic_names`), `src/earbrief/listeners.py` (`PRIMARY`).
- Migrations 0016 (`pipeline_runs`), 0017/0023 (`listeners`), 0022 (`users`), 0025
  (`listener_topics`), 0027 (`retired_spend`), 0008 (`segment_ratings`).
- Templates `admin.html`, `metrics.html`. Tests `tests/test_admin_auth.py` (helpers, 404 tests),
  `tests/test_metrics.py` (fixtures, route tests).
- `README.md`: the admin pages section, which this task updates.

## What to build
- `src/earbrief/listener_report.py` with `listener_rows` and `totals` as the spec says.
- `GET /admin/listeners` and `admin_listeners.html`; a link to it on `/admin`.
- Tests and the README.

**Who may see what:** admin token only. No token, a wrong token, or `ADMIN_TOKEN` unset → 404
before any database connection opens. A signed-in listener's session (even the admin user's)
without the token → 404. No email, feed token or feed URL on the page.

**The morning run is not touched.**

## Out of scope
- Changing `/admin/metrics` or `metrics.py` (it stays listener 1).
- Any migration, new tracking, new setting, new dependency, JavaScript sorting, pagination, CSV.
- Actions on listeners (pause, delete, invite) from this page.

## Done when
- [ ] **Access:** no token, wrong token, `ADMIN_TOKEN` unset, and a valid listener session without
  the token each give 404, with the database refusing (no connection opened). Checked by tests.
- [ ] **Rows:** with three listeners (primary with no user; an active user with topics and episodes;
  a started-less "onboarding" user's listener) every listener is listed with the spec's status,
  sign-up date, alphabetical topic names, last published episode (a newer failed or unpublished
  episode is not shown), 7- and 30-day cost from `pipeline_runs` (a run 8 days ago counts only in
  30 days; one 30 days ago counts in neither), rating rate (None case → "—"), and failed runs.
  Checked by tests on `listener_rows` and on the page.
- [ ] **Isolation:** one listener's runs, ratings and episodes never appear in another's row (EI-4).
  Checked by a test.
- [ ] **Sort:** default and `sort=cost_30d` order by 30-day cost descending, `sort=cost_7d` by 7-day
  cost, ties by id; an unknown `sort` gives the default order with 200. Checked by tests.
- [ ] **Totals:** "Deleted accounts" shows `retired_spend` priced with `SpendConfig`, and the "All
  listeners" total equals the listed rows plus it. Checked by a test.
- [ ] **Queries:** the number of SQL statements for the page does not grow with the number of
  listeners (count statements with 2 and with 5 listeners). Checked by a test.
- [ ] **Escaping:** a listener name and an episode title containing `<script>` render escaped.
  Checked by a test.
- [ ] `/admin` links to `/admin/listeners` with the token; the page passes the EAR-57 structure
  test; `PRIVATE_HEADERS` on the response.
- [ ] README updated: `/admin/listeners`, what each column means and its source.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`: open `/admin/listeners` in production and check the
30-day cost column against `/admin/metrics` for the primary listener.

## Paid calls
none.

## Invariants
- **EI-4:** each row reads only its own listener's rows; the page is admin-only.
- **EI-8:** nothing new is logged; no email or token on the page.
- **EI-11:** `ADMIN_TOKEN` unset → 404 as for every admin page; no new setting.

## Changes

- Answer to a wrong premise in the brief (2026-12-03, before testing; not a fix round). `/admin`
  never linked to metrics with the token; it names `/admin/metrics` as text, and
  `test_with_the_token_it_renders_the_page_and_the_sources` asserts the token never appears on the
  page. That test is **not** changed (weakening it is Peter's decision). The spec now says:
  1. `/admin` names `/admin/listeners` as text, as it does `/admin/metrics`, with no link carrying
     the token. Restore `tests/test_admin_auth.py` to its original assertion; the template need not
     always get `token` again.
  2. The sort links on `/admin/listeners` carry no token (relative `?sort=...`). Add a test that the
     admin token appears nowhere in the `/admin/listeners` body.
  The "Done when" item "`/admin` links to `/admin/listeners` with the token" becomes "`/admin` names
  `/admin/listeners`; the token appears in neither page's body".

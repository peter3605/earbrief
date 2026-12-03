# EAR-66 review report

Verdict: PASS
Summary: Adds `GET /admin/listeners` (route-level `require_admin_token`, `PRIVATE_HEADERS`), a new
service module `listener_report.py` (4 fixed queries: topic names, listener topics, one rows query
with per-listener CTEs, retired spend), a table template, and a text-only mention on `/admin`. It
matches the spec, including the brief's `## Changes` block: no token in any page body, and the sort
links are relative. The SQL is small and readable, the route holds no SQL, and the tests would fail
if the behaviour were wrong.

Findings:
- [Note] src/earbrief/web/app.py:1902: the `t: str | None = None` parameter of `admin_listeners` is
  never used, because the dependency already reads it. `/admin` does the same. It does no harm and can stay.
- [Note] src/earbrief/listener_report.py:77,36-59: `_TOPICS` and the CTEs read every listener's rows
  without a `listener_id = :l` condition. That is what an all-listeners admin report has to do. Each
  value is grouped by and joined on `listener_id`, and `segment_ratings` has `segment_id` as its
  primary key, so the LEFT JOIN cannot double-count. EI-4 holds; the isolation tests prove it both ways.
- [Note] src/earbrief/listener_report.py:55-58: the last episode comes from a `DISTINCT ON` query,
  not from `account.latest_episode`. The filter, the ordering (`episode_date DESC, id DESC`) and
  `episode_title` are the same, so the result matches. This is an accepted deviation, made to keep
  the query count fixed.
- [Note] src/earbrief/web/templates/admin_listeners.html:18-19: the relative sort links drop the
  token, so clicking one gives a 404 until the admin adds `t` again. The spec chose this on purpose.
- [Note] tests/test_listener_report.py:354-375: the escaping test drops the CHECK constraints on
  `listeners` inside the rolled-back test transaction. That is safe on the test database.

Scope: all Done-when items are built and tested. Nothing out of scope was touched: no migration, no
setting, no dependency, and no change to `metrics.py`, `/admin/metrics` or the morning run.
Tests not loosened: `git diff HEAD -- tests/test_admin_auth.py` is empty. `test_web_layout.py` and
`test_web_layout_probes.py` only gained `admin_listeners` entries. I did not re-run
`scripts/test.sh`; the tester's run ended `== all checks passed`.
Production fit: one page load runs 4 queries plus the auth check. The `pipeline_runs`, ratings and
`retired_spend` reads cover only the 30-day window; the `latest` CTE scans published episodes once.
The after-merge check is in `docs/checklists/after-merge.md`.

Invariants checked: EI-4, EI-5 (no public page changed), EI-8 (nothing logged; no email, feed token
or admin token in the body; autoescape on, no `|safe`), EI-10 (no migration), EI-11 (no new setting;
`ADMIN_TOKEN` unset gives 404 before any connection opens), EI-1/2/3/9 (not touched): all hold
For the orchestrator: none

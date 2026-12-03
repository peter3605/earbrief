# Spec: the admin listeners view

For EAR-66. Reads existing tables only: no migration, no new tracking, no new setting.

## Route
- `GET /admin/listeners`, guarded exactly as `GET /admin/metrics`: route-level
  `Depends(require_admin_token)`, so a missing, wrong or unset `ADMIN_TOKEN` gives 404 before any
  database connection opens. `PRIVATE_HEADERS` (no-store, noindex). Not in `INDEXABLE`.
- `/admin` names it the same way it names `/admin/metrics` today: as text (`<code>/admin/listeners</code>`), **never a link or anything else carrying the admin token**. The token must not appear in any page body (the existing `/admin` test holds this).
- Query `sort`: `cost_30d` (default) or `cost_7d`, both descending, ties broken by listener id
  ascending. Any other value falls back to the default (no 400). The column headers for the two
  cost columns are links that set `sort` **without the token** (relative `?sort=cost_7d`: the browser keeps no token, so the admin re-adds it; acceptable for an admin page, and the token never enters the page body); the active one is marked with
  `aria-sort="descending"`.

## Rows: one per `listeners` row
Every row of `listeners` (started or not, the primary included), LEFT JOINed to `users` on
`users.listener_id`. Deleted accounts have no listener row and are not listed one by one.

| Column | Source |
|---|---|
| Listener | `listeners.id` and `listeners.name` |
| Status | `users.status` when a user is linked; `primary` for listener 1 with no user; `no account` for any other listener with no user. Add "(onboarding)" when `listeners.started_at` is NULL. |
| Signed up | `users.created_at` (date) when a user is linked, else `listeners.created_at` (date) |
| Topics | display names from `listener_topics` (via `accounts.topic_names`), alphabetical; "—" when none |
| Last episode | `account.latest_episode`: its date and title; "—" when none |
| Cost, 7 days / 30 days | `sum(pipeline_runs.cost_cents)` for the listener with `episode_date` in the last 7 / 30 days, today included; shown in dollars to 2 places (`$0.33`); `$0.00` when none |
| Rating rate (30 days) | the `/admin/metrics` definition (rated story segments over story segments of published episodes) for this listener's episodes in the last 30 days; "—" when there are none |
| Failed runs, 7 / 30 days | count of `pipeline_runs` with `outcome <> 'published'` in the window |

"Today" is the same date `/admin/metrics` uses. Windows are by `episode_date`: 7 days means
`today - 6 .. today`.

## Totals
A footer row "All listeners" sums the two cost columns and the failed-run columns over the listed
listeners, **plus** a separate line "Deleted accounts" with `retired_spend` for the same windows,
priced with `SpendConfig.from_env().cents(tokens, tts_characters)`; the "All listeners" total
includes it. (DESIGN §18.9: a deletion never makes the spend drop.)

## Where the code goes
- A new service module `src/earbrief/listener_report.py`: `listener_rows(conn, today, *, sort) ->
  list[ListenerRow]` and `totals(conn, today, rows) -> Totals` (frozen dataclasses), SQL in
  `text()` constants as `metrics.py` does. A fixed number of queries whatever the number of
  listeners (no query per listener). The route holds no SQL.
- Template `admin_listeners.html`, extending the admin layout `metrics.html` uses; a `<table>` with
  `<th scope="col">` headers and a `<caption>`. Names and titles are autoescaped (a listener name
  or episode title with `<script>` renders as text).

## What stays as it is
`/admin`, `/admin/metrics` (still listener 1), `metrics.py`, the CLI. Nothing new is logged
(EI-8). No email or feed token is shown.

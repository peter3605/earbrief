# EAR-66 implementation report

Status: DONE
Summary: Added `/admin/listeners`: an admin-token-only table of every listener (status, sign-up, topics,
last published episode, 7/30-day cost, 30-day rating rate, failed runs), sortable by cost, with
"Deleted accounts" and "All listeners" footer rows. Logic is in a new `listener_report.py` (4 queries
whatever the listener count); `/admin` names it as text (superseded, see Correction).

Files changed:
- src/earbrief/listener_report.py (new): `listener_rows`, `totals`, frozen `ListenerRow`/`Totals`
- src/earbrief/web/app.py (changed): `GET /admin/listeners` (route-level `require_admin_token`, `PRIVATE_HEADERS`); `/admin` context now always carries `token`
- src/earbrief/web/templates/admin_listeners.html (new): table with caption, `th scope`, `aria-sort`, footer rows
- src/earbrief/web/templates/admin.html (changed): link to `/admin/listeners?t=<token>`
- tests/test_listener_report.py (new): all done-when items
- scripts/render-pages.py, tests/test_web_layout.py, tests/test_web_layout_probes.py (changed): the new page joins the EAR-57 structure/escaping/status tests
- tests/test_admin_auth.py (changed): see below
- README.md (changed): `/admin/listeners` entry with each column and its source

Done when:
- Access (no token, wrong, unset, listener session): test_without_the_admin_token_it_is_404_before_any_connection, test_with_admin_token_unset_nothing_opens_it, test_a_listener_session_without_the_token_is_404 (UNREACHABLE engine)
- Rows: test_rows_for_the_primary_a_user_and_an_onboarding_listener, test_a_listener_without_a_user_is_no_account, test_window_edges_are_by_episode_date
- Isolation: test_one_listeners_data_never_shows_in_another
- Sort: test_default_and_cost_30d_sort_by_30_day_cost_then_id, test_cost_7d_sorts_..., test_the_page_sorts_and_an_unknown_sort_is_the_default, test_the_active_column_header_is_marked
- Totals: test_totals_add_deleted_accounts_priced_as_spend, test_the_page_shows_deleted_accounts_and_the_total
- Queries: test_the_query_count_does_not_grow_with_the_listeners (2 vs 5 listeners)
- Escaping (name, episode title, topic): test_names_and_titles_are_escaped
- /admin link, headers, structure: test_admin_links_to_the_page_with_the_token, test_the_page_headers_and_no_email_or_token, test_page_structure[admin_listeners]
- README: updated

Tests: scripts/test.sh, 1908 passed, 0 skipped, 0 failed (27 deselected, the script_regression marker, as before)
Last line of final run: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed:
- tests/test_admin_auth.py::test_with_the_token_it_renders_the_page_and_the_sources: it asserted the admin token never appears on `/admin`. The brief requires `/admin` to link to `/admin/listeners` with the token, so it now asserts the token appears exactly once, in that link.
Deviations from the brief:
- The existing `/admin` page had no real metrics link carrying the token (only `<code>/admin/metrics</code>), so the new link is the first; `token` is now passed to the template always, not only with sign-in on.
- `account.latest_episode` is per listener (a query each), so the last episode is read with one `DISTINCT ON` query using the same ordering and `episode_title`, to keep the query count fixed.
- `totals` takes an optional `spend=` (default `SpendConfig.from_env()`) so tests can pin prices.
Questions for the orchestrator: none

## Correction

Applied the brief's "## Changes" block. `tests/test_admin_auth.py` is back at HEAD (`git diff HEAD` empty).
- `/admin` names `<code>/admin/listeners</code>` as text, no link; `token` is back only in the signin_on `context.update`.
- `/admin/listeners` gets no `token` in its context; sort links are relative (`?sort=cost_7d`, `?sort=cost_30d`); the "Back to admin" link is removed.
- Tests: sort-header test asserts relative links; page-headers test asserts `ADMIN` absent from the `/admin/listeners` body; `test_admin_names_the_page_as_text_and_no_page_carries_the_token` asserts the text mention, no href, and no token in either body.
- README sentence updated. Accepted deviations: DISTINCT ON and `spend=`. The earlier "token always passed" deviation is withdrawn.

Tests whose expected result changed: none.
Last line of final `scripts/test.sh` run: `== all checks passed`

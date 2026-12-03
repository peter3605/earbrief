# EAR-66 test report

Status: PASS
Suite: scripts/test.sh, 1913 passed, 0 skipped, 0 failed (27 deselected, script_regression marker). Last line: `== all checks passed`

Done when:
- Access (no/empty/wrong/feed token, ADMIN_TOKEN unset, admin user's session without token; UNREACHABLE engine): proven by test_without_the_admin_token_it_is_404_before_any_connection, test_with_admin_token_unset_nothing_opens_it, test_a_listener_session_without_the_token_is_404 (test_listener_report.py)
- Rows (primary/active/onboarding; status, sign-up, alphabetical topics, last published episode not the newer failed one, 7/30-day windows incl. 8- and 30-day edges, rating "—", failed runs): proven by test_rows_for_the_primary_a_user_and_an_onboarding_listener, test_a_listener_without_a_user_is_no_account, test_window_edges_are_by_episode_date; on the page by test_the_page_shows_every_column_of_every_row (added)
- Isolation (EI-4): proven by test_one_listeners_data_never_shows_in_another, and both ways by test_two_listeners_with_data_each_see_only_their_own (added)
- Sort (default, cost_30d, cost_7d, ties by id, unknown sort 200 + default): proven by test_default_and_cost_30d_sort_by_30_day_cost_then_id, test_cost_7d_sorts_by_7_day_cost_with_ties_by_id, test_the_page_sorts_and_an_unknown_sort_is_the_default, test_the_active_column_header_is_marked
- Totals (retired_spend priced with SpendConfig, included in "All listeners"): proven by test_totals_add_deleted_accounts_priced_as_spend, test_the_page_shows_deleted_accounts_and_the_total
- Queries (2 vs 5 listeners, same statement count): proven by test_the_query_count_does_not_grow_with_the_listeners
- Escaping (name, episode title, topic name): proven by test_names_and_titles_are_escaped
- `/admin` names `/admin/listeners`; token in neither body; PRIVATE_HEADERS; EAR-57 structure: proven by test_admin_names_the_page_as_text_and_no_page_carries_the_token, test_the_page_headers_and_no_email_or_token, test_the_token_is_on_neither_admin_page_with_a_sort (added), test_web_layout.py page_structure/admin_listeners
- tests/test_admin_auth.py matches HEAD: `git diff HEAD -- tests/test_admin_auth.py` is empty (checked)
- README: `/admin/listeners` section lists each column and its source (read)
- scripts/test.sh passes: yes, last line above

Tests added:
- tests/test_listener_report_probes.py: every column rendered per row on the page (incl. newer failed episode not shown, onboarding "—"/$0.00); two listeners with data isolated both ways and the primary unaffected; rating rate excludes unpublished episodes and episodes 30 days old; a run dated tomorrow is outside both windows, today's is inside; token absent from /admin and /admin/listeners?sort=cost_7d

Failures: none

Beyond the brief:
- Episode titles are derived from the date (`publish.episode_title`), so a `<script>` title cannot occur in real data; the escaping test monkeypatches it. Low; the template autoescapes anyway.
- Last episode is read with a DISTINCT ON query, not `account.latest_episode` (implementer's accepted deviation, to keep queries fixed); ordering and title match. None.
Notes: the full suite took about 26 minutes on a loaded machine; no flakes.

# EAR-B57 implementation report

Status: DONE
Summary: A DOCTYPE is refused in every encoding. `import_shows` reads, embeds with no transaction open, then merges under the listener's lock. Both gaps were real on the old code.
Failures before the fix (8 failed, 34 passed): UTF-16 LE/BE DOCTYPE `DID NOT RAISE OPMLError`; two files at once lost typed interests and file A; same file twice gave two
`done=shows`; no-transaction test `{'open': 1, 'events': 0}`; account deleted during the call raised `IntegrityError` (a 500).

Files changed (`docs/`, `work/STATE.md` changes in the tree are not mine):
- src/earbrief/opml.py, onboarding.py, profile.py (`Seed.statement_vectors`), web/app.py (`get_transactions`, route); README.md: import paragraph
- tests/test_import_transactions.py (new), test_opml.py, durations.json; test_onboarding.py, test_api.py, test_accounts.py (override `get_transactions`), test_your_mix.py (new signature)

Done when:
- DOCTYPE in every encoding, accents intact: `test_a_doctype_is_refused_in_every_encoding`, `..._in_any_other_encoding_is_refused_too`, `test_a_utf_16_export_without_a_doctype_keeps_its_accented_names`
- concurrent files, same file, cap, formula: `test_two_files_at_once_both_keep_their_shows`, `test_the_same_file_twice_at_once_adds_each_show_once`, `test_the_cap_holds_after_the_merge`, `test_with_no_stored_vector_...`
- no transaction, event committed: `test_no_transaction_or_lock_is_held_during_the_model_call`
- untouched data, one call, failure stores nothing: `test_a_merge_leaves_everything_else_and_logs_counts_only`, `test_a_call_that_fails_after_another_import_keeps_only_that_one`, `test_your_mix.py`
- account deleted: `test_an_account_deleted_during_the_call_stores_nothing`
- counts-only log, README, existing tests: the merge log test; `test_your_mix.py` assertions unchanged

Tests (story): narrowed `scripts/test.sh` in groups of three (opml, imports, your mix, topic mix, account pages, onboarding, API, profile, shards and neighbours), all passing; final line `== all checks passed`.
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Notes: the import route's error pages also check the listener is still there (404 if deleted).
Questions for the orchestrator: none (the round 1 padded-file question is closed by round 2)

## Fix round 1
Fed the parser 64-byte slices so entities after a DOCTYPE were not expanded (409 B nested file: 12.4 -> 1.0 ms). A long comment before the DOCTYPE defeated it. Superseded by round 2.

## Fix round 2
The byte search is back before the parser (`<!DOCTYPE`, any case; ASCII, UTF-16 LE and BE). `_NoDoctype` stays as the second check; slicing removed, one `ET.fromstring` call. README sentence still true, unchanged.
Tests: `test_parsing_stops_at_the_doctype` (uncommitted) replaced by `test_the_parser_is_never_given_a_file_with_a_doctype` (3 encodings, plain and comment-padded; all 6 fail with the search
removed) and `test_the_parser_refuses_a_doctype_the_search_misses`.
Measured, 600,884 B comment-padded file (50 MB expansion in an attribute), time and peak RSS growth of `opml.parse`: round 1 76.0 ms, +55.0 MB; now 2.6 ms, +0.0 MB.
`scripts/test.sh` on test_opml, test_import_transactions, its probes, test_onboarding: 116 passed, 0 skipped, 0 failed. Last line: `== all checks passed`. Migrations, paid calls, changed expected results: none.
Decision 0037 is the orchestrator's: check it describes both checks.

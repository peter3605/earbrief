# EAR-B57 test report

Status: PASS (final verdict, after the retest of fix rounds 1 and 2)
Suite: narrowed `scripts/test.sh`, not the full suite. First pass: 598 passed, 0 skipped, 0 failed in six groups. Retest: below.

Done when (first pass; the DOCTYPE item was checked again in the retest):
- DOCTYPE refused in every encoding: proven by `test_a_doctype_is_refused_in_every_encoding`, `..._in_any_other_encoding_is_refused_too`,
  `test_a_utf_16_export_without_a_doctype_keeps_its_accented_names`. HEAD's `opml.py` let UTF-16 LE and BE files through.
- Two files at once, same file twice, cap, formula: proven by `test_two_files_at_once_both_keep_their_shows`,
  `test_the_same_file_twice_at_once_adds_each_show_once`, `test_the_cap_holds_after_the_merge`, and my probes for the exact mean and lock
- No open transaction, rate event committed: proven by `test_no_transaction_or_lock_is_held_during_the_model_call` (real route and engine)
- Everything else unchanged, one call, a failure stores nothing: proven by `test_a_merge_leaves_everything_else_and_logs_counts_only`,
  `test_a_call_that_fails_after_another_import_keeps_only_that_one`, my `test_ratings_and_arms_are_untouched` and failed-call probe
- Account deleted during the call: proven by `test_an_account_deleted_during_the_call_stores_nothing`, and with a failing call by my probe
- Counts-only log: proven by the merge test and `test_the_routes_log_no_typed_words_or_titles`. Tests' strength and README: by reading.

## Retest (2026-12-28, only `opml.py` and `test_opml.py` changed)
Runs: test_opml + probes 228 passed; test_import_transactions + test_onboarding 56; test_your_mix 39; test_shards after the durations
edit. 0 skipped, 0 failed in each final run; last line of each: `== all checks passed`.
- Can a DOCTYPE get past the byte search? None found. With an unguarded parser recording doctype events, I tried every byte at every position
  of `<!DOCTYPE` in each Python codec where expat reads an ASCII DOCTYPE, the same in UTF-16 LE/BE with and without a mark, whole files
  in every codec under three labels, and overlong UTF-8. Every DOCTYPE expat reported was one the search matches.
- The parser is never given such a file: `test_the_parser_is_never_given_a_file_with_a_doctype`. My 601 KB padded file: refused in 2.9 ms.
- Normal exports still import: UTF-8, UTF-16 LE/BE, every single-byte codec expat reads; the fixture export gives the same shows in five
  Unicode forms; an escaped `&lt;!DOCTYPE&gt;` and the word DOCTYPE in a title are fine.
- Can the tests fail? The UTF-16 probe (with a mark) fails with HEAD's ASCII-only search (temporary test, removed).

Tests added: tests/test_import_transactions_probes.py: first pass, concurrency, sessions, failures, EI-4, ratings, routes; retest, the
encoding probes above. tests/durations.json: that file's time, now 4.0 s.
Failures: none
Beyond the brief: none
Notes: nine cases of my new export test failed at first: its labels were ones expat cannot read (`utf_8`, ISO-2022, HZ). I narrowed that new
test to readable ones; no existing test was touched. The concurrency tests' pre-fix failures are the implementer's account, not rerun.

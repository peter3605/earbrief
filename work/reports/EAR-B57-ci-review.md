# EAR-B57-ci review report

Verdict: PASS
Summary: One override in `scripts/render-pages.py` gives the import route the script's own rolled-back
connection, the same way `tests/test_api.py` does. It is the smallest right fix. Two tests were added,
none changed, and nothing under `src/` is touched, so production behaves as before.

Findings:
- [Note] scripts/render-pages.py:509: `nullcontext(conn)` does not roll back when the block raises, as
  `engine.begin` would. Harmless here: the script only takes the success path and rolls everything
  back at the end. The separate transactions are tested in tests/test_import_transactions.py.
- [Note] tests/test_web_layout_probes.py:233: `contents` covers most of what `snapshot` checks, and
  also catches changed rows. The two could become one helper some day; not worth a round.

Checked:
- Scope: both build items done. `no_feed` copies every override; `off` only GETs `/` and `/signin`.
  No other script or test helper needs the fix: I searched every `get_tx` override and every post to
  `/account/mix/shows`, and agree with the implementer's "none". It is the only route that takes
  `Transactions`.
- Tests: the success test looks for the "Imported." message, which the route shows only when shows
  were added, so neither a 404 nor "nothing new" would pass. I did not repeat the tester's run with
  the override disabled.
- Suite: scripts/test.sh with the brief's five paths, 290 passed.
  Last line: `== all checks passed`. Narrowed (rule 14); the full suite was not run.

Invariants checked: EI-3 (the script keeps the offline LLM client), EI-4, EI-8, EI-10, EI-11: all hold
For the orchestrator: commit only `scripts/render-pages.py`, `tests/test_web_layout_probes.py` and
this story's brief and reports; the tree also holds uncommitted EAR-B49 work. "CI is green again" is
proven only by the CI run on the pushed commit.

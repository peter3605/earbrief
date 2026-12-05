# EAR-B28a review report

Verdict: PASS
Summary: Migration 0031, `listen_events.ingest` and `POST /api/v1/listen-events` match the spec and
decision 0018 closely, and follow the B26b route and rate-limit patterns (limit checked first,
429 returned so the rate event is kept). The tests are specific: they compare full `IngestResult`s
and stored rows, so a wrong rule would fail them. Narrowed run (test_listen_events, _probes,
test_account_deletion) ended `== all checks passed`. The full-suite item is waived by Peter until CI runs.

Findings:
- [Note] src/earbrief/listen_events.py:73: if `ingest` is called directly with a negative
  `chapter_index`, it passes the `>= len(views)` check, reads `views[-1]` and then the CHECK
  constraint raises and aborts the transaction. No row is stored with the wrong segment, and the
  route stops this case with a 422. Not needed now. If B29 or another caller ever builds `EventIn`
  itself, add `e.chapter_index < 0 or` to the rejection condition and a test for it.
- [Note] docs/api/openapi.json:274: `le=2**63-1` shows up as the float `9.223372036854776e+18`,
  which is 2^63 after rounding. The server still enforces the exact bound, and the Swift client is
  written by hand (B27/B28b), so it does no harm today. Not needed now. A tidier option for later:
  drop `le` on `episode_id` and reject `value > _MAX_BIGINT` in `_plain_int`.
- [Note] src/earbrief/web/api.py:229: the `Literal[...]` kinds repeat `listen_events.KINDS`. The
  migration's CHECK keeps them honest, so leave it unless the kinds change.
- [Note] src/earbrief/listen_events.py:63: `episode_segments` also loads ratings and sources, about
  4 queries for each distinct episode. With at most 100 per batch and 60 batches an hour, that load
  is bounded. The spec asks for this function.
- [Note] migrations/versions/0031: the FKs briefly lock `listeners`, `episodes` and `segments` while
  the new, empty table is created. Validation has no rows to check, so this is safe on the live
  database.
- [Note] The three deviations the orchestrator accepted (integer upper bounds, `occurred_at` must be
  a string, a repeated rejected event counts as rejected) all match the decision's intent.

Tester's low findings: neither has to be fixed now (both are Notes above). The first cannot be
reached through the route. The second only affects how the schema displays the bound, not how it
is enforced.

Invariants checked: EI-4 (episode_segments, through published_episode, filters by listener; another
listener's, unpublished and missing episodes are refused the same way, and the route test proves
it), EI-8 (no device columns; one log line with only the counts and `listener-%d`; tested with
caplog including the 422/404/rejected paths), EI-10 (adds a table only; tested downgrade),
EI-11 (no setting; only listen_events.py and account.py name the table, probe-tested),
EI-1/2/3/9 not touched. All hold.
For the orchestrator: none. After-merge is correctly "None": the migration runs on deploy.

# EAR-51 review report

Verdict: PASS
Summary: Adds a 15-topic catalog with a loader that enforces spec rules 1-8, an additive migration, a topics sync inside `sources sync`, a best-effort topics sync in the morning run (savepoint, logged, never raised), `check --max-age-days`, and two primary public-domain sources (NASA, FDA). Small, follows `sources.py`'s pattern, and the tests would catch real regressions.

Findings (round 1):
- [Should fix] work/reports/EAR-51-impl.md: new-sources list missing and changed-tests line wrong. FIXED in round 2 (see below).
- [Note] src/earbrief/sources.py:466: `--topics` defaults to `topics.yaml` beside `--config`, not a fixed `config/topics.yaml`. Same result with the default `--config`; reasonable.
- [Note] src/earbrief/worker/pipeline.py:213: morning-run topics sync is a savepoint inside the ingest transaction, beside `sync_sources` as the spec places it. No added lock risk. Acceptable.
- [Note] src/earbrief/topics.py:224: `_FREE_NAMES` renames a displaced row to `(freed) <key>`; a file using that literal name exits 2 cleanly (tested).
- [Note] config/sources.yaml:156-168: NASA and FDA at primary 0.90 can carry a story alone; approved by Peter 2026-12-02, drift and cost watch is in the after-merge checklist.
- [Note] CLAUDE.md: the governor exception under rule 11 is the orchestrator's approved change, not EAR-51's code. Keep it in mind when writing the commit.

Invariants checked: EI-1, EI-3, EI-4, EI-5, EI-7, EI-8, EI-10, EI-11 all hold (detail in round 1; unchanged).

## Round 2

Verdict: PASS. The round-1 should-fix is resolved; no new findings beyond one note.
- Fixed: `work/reports/EAR-51-impl.md` now has a `## New sources` section quoting the `check --max-age-days 14` lines for NASA (ok, 10 items, newest 0.1d) and FDA press releases (ok, 20 items, newest 9.1d), each "primary, proposed 0.90 (approved by Peter 2026-12-02)". "Tests whose expected result changed" now lists `test_no_candidate_yet_is_exact_and_only_for_espn_nba` and `test_method_matches_the_rows`. Round-1 fix text is kept.
- Nothing else changed in code or tests: every file under `src/`, `tests/`, `config/` and `migrations/` was last modified before the round-1 review and tester round 2 (latest is tests/test_topics.py, 16:24; round-1 review 16:47). Since then only the impl report, the brief, `docs/decisions/0005-topic-catalog.md` and `docs/checklists/after-merge.md` changed.
- Orchestrator corrections check out: decision 0005 now says the morning run's `sources sync` brings the catalog to production and the deploy runs only `alembic upgrade head`; after-merge has the EAR-51 trust-score item ticked as approved on 2026-12-02, and the after-deploy topics/drift watch item is there.
- [Note] config/sources.yaml:160,167: the comments still read "# proposed, EAR-52: ... Peter approves" though the scores are now approved. That matches BLOCKED.md (settled for EAR-52), so leave it for EAR-52 to reword.
- [Note] The impl report's check run shows `Formula 1 FAIL no dated entries`, an existing source EAR-51 did not touch. Worth a look in its own story; not this task's scope.

Invariants checked: no code changed this round; EI-1 (no score or threshold touched; the approved scores are documented), EI-8 (report quotes no secrets) all hold.
For the orchestrator: Formula 1 failing `check` (no dated entries) may need its own story.

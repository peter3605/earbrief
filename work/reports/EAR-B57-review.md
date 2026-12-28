# EAR-B57 review report

Verdict: PASS (final, after fix rounds 1 and 2)
Summary: The right change, and in scope. `import_shows` reads, embeds with nothing open, then merges under the listener's lock as
the spec says. A DOCTYPE is refused by a byte search before parsing, then by the parser's own event. No open "Should fix".

## Round 1 (first review: PASS)
- [Should fix, now fixed] src/earbrief/opml.py: raising in `doctype` refused the file but did not stop expat, so entities after the
  DOCTYPE were still expanded. I had not measured it; the implementer did, and the cost was real.
- [Note] src/earbrief/profile.py:624: the worker's `update` reads the seed vector and later writes the blended `embedding` without the
  listener's lock. An import saved between the two keeps its interests and seed, but that `embedding` is the old blend until the
  next profile update or import. It predates this story.
- [Note] tests/test_import_transactions.py:205: the `pg_stat_activity` check counts every client transaction in the database, so
  another session on the loop's database during a run could fail it. Fine while runs are one at a time.
- [Note, now fixed] work/STATE.md: the missing full stop.

Checked then: the rate-limit event and session renewal commit before the call; every exit after the first transaction re-checks the
listener or returns the 404 notice; formula, cap and "nothing left to add" match the spec; no migration, setting or dependency.

## Round 2 (after the fix rounds)
- The fix is right. The 64 KB slices I suggested would not have worked: a comment-padded file still expanded 50 MB. The search
  runs first and covers ASCII-compatible bytes and both UTF-16 orders; a match never reaches the parser. The slicing is gone.
- The tests can fail: one replaces `ET.fromstring` and asserts it was given nothing, plain and padded, in all three forms; one
  switches the search off and shows the event still refuses. The tester's probes compare the search with what expat itself reads.
- Spec, decision 0037, README and the module docstring agree with the code.
- Nothing else moved: by modification time, only `opml.py`, `test_opml.py`, the probes, `durations.json`, the two docs and loop files
  changed after my first report. The rest of the `src/` diff, read again, raises nothing new. `durations.json` also puts one entry in order.
- [Note] src/earbrief/opml.py:47: "stops the parse" in the `_NoDoctype` docstring is loose: it refuses the file, but expat finishes
  its buffer first. The comment at line 31 says so correctly.

Run by me: `scripts/test.sh` on test_opml, test_import_transactions and its probes: 238 passed, last line `== all checks passed`.
The memory and time figures (76.0 ms, +55.0 MB before; 2.6 ms, +0.0 MB now) are the implementer's, not measured again by me.

Invariants checked: EI-3, EI-4, EI-8, EI-9, EI-10, EI-11 all hold
For the orchestrator: none

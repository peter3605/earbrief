# EAR-B48 review report

Verdict: PASS (round 2; round 1 was CHANGES)
Summary: All eight items are covered, the documents read as proposals, the figures follow from the stated assumptions,
and all round 1 blockers and should-fix items are fixed.

## Round 1: CHANGES (line numbers are the spec's at that time; shortened once fixed)
- [Blocker] :62 said the local segment is primary only; listeners who chose `dc_traffic_weather` get it too.
- [Blocker] :115 made a missing shared cap a startup error, which would stop the primary's morning (EI-11).
- [Blocker] :32 left `cites_source` and `needs_attribution` out of `source_key` (EI-1).
- [Should fix] :82 did not say that a null viewer makes `_as_listener_sees` return private text (EI-4).
- [Should fix] :23, 59 moved "why the lead matters" into an open whose check would not cover it.
- [Should fix] :137 did not say shared stories are written two at a time, which the minutes depend on.
- [Should fix] :165 gave 6.7 MB with no label or source, and left out segment files and the voice cache.
- [Should fix] :192 left sections 4 and 6 out of the DESIGN list.
- [Note] call counts, "one row per episode", a clip lost on account deletion, 20.8 against 19.9 cents, 104 against 105.

## Round 2: PASS (current line numbers)
Fixed: all three blockers (:64, :120-122, :32 and :45) and all five should-fix items (:84-88, :59-62, :144-146, :174-176,
:203). Call counts (:15), the `segments` row (:48) and the rounding (:178) are fixed too.
Checked in the new text: the call counts against `script.py`, null handling against `visible_raw_item`, `why.py`'s fixed
sentences, the minutes formula and both sets of results, and 0.1 GB a listener. All correct.

Findings (no action needed to pass):
- [Note] spec:23-24, 61: `why.py`'s sentences say why a story was chosen ("It matches the topics you follow"), not why the
  news matters. So today's lead sentence is replaced, not moved; "What is lost" (:65) could say so.
- [Note] spec:59-62: `opening.check` needs the hand-off in the last sentence. A builder should put the added sentence before it.
- [Note] spec:86: a null id misses `primary_only` items the same way as private ones. The proposed fix covers both.
- [Note] spec:126, 141: the two remaining round 1 notes (clip lost on deletion, medians that do not add up) stand; harmless.

Decision 0034 agrees with the spec. No tests were run (documents only).
Invariants checked: EI-1, EI-2, EI-4, EI-9, EI-10, EI-11 hold as designed; no conflict found with the others.
For the orchestrator: README (around line 1651) says only the primary runs `local`; stale since EAR-68.

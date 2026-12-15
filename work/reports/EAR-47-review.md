# EAR-47 review report

Verdict: PASS
Summary: `eval/run_costs.py` is a small, pure aggregation over `pipeline_runs` that reuses
`eval.cluster_threshold.snapshot_connection` (read-only session and transaction, `_snapshot` name
guard, no env fallback) and `SHARED_STAGES` from the pipeline rather than copying either. Output and
README hold aggregates only, the gap is named plainly, no code default changed, and the fix-round
edge cases (no stages, no finish, reuse wording) are handled and tested. One arithmetic slip in the
implied-defaults reasoning should be corrected before Peter decides on the cap.

Findings:
- [Should fix] README.md:1518-1528: the reasoning counts the primary as one of the ten
  `MAX_ACTIVE_LISTENERS`, but README.md:1200-1201 says the cap excludes the primary (and
  `add-listener` listeners). Ten capped listeners means eleven runs at least. Fix: in the
  `MAX_ACTIVE_LISTENERS` bullet use 1,038 + 10 x 117 = about 2,210 s (about 39% of the hour to
  spare) and say "the primary plus ten listeners; `add-listener` listeners come on top"; in the
  `GLOBAL_DAILY_SPEND_CENTS` bullet use 11 x 19.9 = about 218 cents, so 250 leaves about 15%
  headroom, not 25% (or propose a rounder value with the corrected headroom, still marked for Peter).
  Also change "adds at most 117 s" to "added at most 117 s on the primary's measured days", since 117
  is one listener's observed max, not a bound. Conclusions (keep 10, keep 1/2) do not change.
- [Note] README.md:1497-1500: the per-listener sum includes `local` (the DC segment, primary-only
  since EAR-68) and `profile`/`sessionize`, so it likely overstates a non-primary listener's time.
  Conservative for the implied defaults; worth one clause when the gap is filled.
- [Note] README.md:1487: the snapshot's date range is stated. It is the service's coverage, given in
  the brief, not a per-run or per-person date; within the plan's rules. No ids, emails or rows appear
  in the module output, the README or the reports.
- [Note] README.md:1520: the 05:00-06:00 window is right for the primary's run; with EAR-B32b's
  per-time-zone ticks other listeners' windows differ. Revisit when the two-listener data exists.
- [Note] eval/run_costs.py:237-242: one unbounded `SELECT` over `pipeline_runs`; it runs only
  against the local snapshot, never on the box, so fine.

Invariants checked: EI-11 (no default changed; `GLOBAL_DAILY_SPEND_CENTS` still unset = no cap;
README row only re-worded), EI-4 (aggregates only, ids and dates asserted absent in tests), EI-8
(password not echoed on a bad URL, tested), EI-3/EI-9 (no provider path), EI-10 (no migration,
snapshot read-only): all hold. Decision 0008 respected: cap proposal is Peter's, code unchanged.
For the orchestrator: the story bar (second listener on 3 days) is unmet as expected; the
Should-fix above is a README-only edit and can go in before commit. The proposed 250-cent cap is a
"Needs Peter" item, and per 0008 a day can pass it by up to `LISTENER_CONCURRENCY` x 33 cents;
say so when raising it.

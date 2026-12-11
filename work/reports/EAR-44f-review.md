# EAR-44f review report

Verdict: PASS
Summary: `DEFAULT_THRESHOLD` goes to 0.86 (Peter's decision 0024), `choose_threshold` shrinks to "lowest t
with weighted P >= 0.95, else None", and `render_metrics` reports that pick as one line plus the in-use
threshold. README, the eval README (new "Decision" section), DESIGN.md (only the two allowed lines),
metrics.md and recluster.md (154 -> 110, matching the brief) all agree. It is small and correct, and
the new tests pin the committed evidence to what the code produces. My narrowed run of the same four
files: `== all checks passed` (157 passed).

Findings:
- [Note] tests/test_cluster_threshold_eval.py:12-13: the module docstring still says "every branch of
  `choose_threshold`". That is still roughly true (lowest/none), but it reads like the old close-call
  branches. If the file is touched again, say "the lowest qualifying t, 0.95 inclusive, none, an empty
  bin".
- [Note] eval/cluster_threshold.py:489-500: `render_metrics` prints the `DEFAULT_THRESHOLD` constant,
  not the effective setting. If production overrides it with `CLUSTER_THRESHOLD` (the fallback named in
  decision 0024), metrics.md will still say 0.86 is in use. This is acceptable because the line names
  the constant. Because of `test_committed_metrics_md_is_what_the_metrics_command_makes_now`, any later
  change to the default must also regenerate metrics.md. That is intended, but be aware of it.
- [Note] README.md:782-784: the claim "splits 27 labelled `same` pairs and all 8 `different`" matches
  recluster.md (73->46, 8->0). The old "both drop to zero" sentence is gone, as the brief asked.
- [Note] The `grep "0\.92"` matches that remain are only bin edges, "not sampled above 0.92", and the
  history in the eval README's Decision section, which the brief asks for. No CLI or report text
  recommends a threshold any more. pairs.csv, population.json and labelling.md are unchanged.

Scope: all ten steps were done. Nothing in Out of scope was touched by the implementer. The changes to
the spec, PLAN and STATE are the orchestrator's. No deviations went unreported.

Invariants checked: EI-1 holds. Production runs 0.82 today, so 0.86 tightens merging against what
ships. Against the unmerged 0.92 in HEAD it loosens, but that is Peter's explicit answer
(BLOCKED.md, 2026-12-10; decision 0024). EI-3 holds (no provider calls, and replay passes with no
re-record). EI-10 holds (no migration; the change is a default only). EI-11 holds:
`CLUSTER_THRESHOLD` unset gives the morning run 0.86 as Peter decided, and the env override is still
tested. EI-2, EI-4, EI-5, EI-8 and EI-9 are not touched.

For the orchestrator: docs/checklists/after-merge.md:122-126 still says "once `DEFAULT_THRESHOLD =
0.92` deploys ... set `CLUSTER_THRESHOLD=0.90`". The brief leaves it to you: replace it with the 0.86
watch item, falling back to `CLUSTER_THRESHOLD=0.82` per decision 0024, before this joins a merge.

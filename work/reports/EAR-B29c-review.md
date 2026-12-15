# EAR-B29c review report

Verdict: PASS
Summary: Doc-only change to docs/DESIGN.md (G2, the follow_up_bonus line and sentence, §9 "Signal
strength" and "Nightly profile update"), following the wording Peter approved in work/BLOCKED.md on
2026-12-06. Every edited sentence matches decision 0019, docs/specs/app-signals.md and the code
(signals.SIGNALS_CTE, profile.rated_segments/update, script._CANDIDATE_COLUMNS). All five done-when
items hold; the diff touches nothing else in DESIGN. work/PLAN.md only marks the task in progress.

Checked against the code:
- Thumb wins, else latest complete (+1) / skip (-1) by occurred_at then id; start/stop and
  non-story segments (open, close) give nothing: signals.py:21-49 matches DESIGN:519-524.
- Same 60d window, 21d half-life, 0.5 down weight for app signals: profile.py:87-91 matches the
  nightly block (DESIGN:529-532).
- follow_up is the latest signal on the parent's segments being +1, so a thumbs-down beats a
  completion on that segment: script.py:543-553 matches DESIGN:362 and 366.
- G2's completion rate by position over app listeners matches the spec's /admin/metrics section.

Findings:
- [Note] docs/DESIGN.md:366: "A thumbs-down blocks it even if the segment was completed" is true
  per segment. When a parent aired in several episodes, the code takes the latest signal across
  all its segments, so a later completion of another segment can still earn the bonus. Same as
  the thumbs-only behaviour before; not worth more words in DESIGN.
- [Note] docs/DESIGN.md:521: the row "Segment not rated: neutral" now means "no thumb and no app
  complete or skip"; the paragraph at :524 makes that clear enough.
- [Note] src/earbrief/profile.py:30: the module docstring still says topic weights are the
  "decayed thumbs-up rate"; the code uses signals. Out of scope here (no code changes); could ride
  along with any later profile.py task.

Invariants checked: none apply (documentation only; no code, setting or migration). The new text
does not loosen any EI-1/EI-2 rule and correctly states the EI-4 per-listener scope.

For the orchestrator: the brief's Goal ("DESIGN describes the learning signals the code has used
since EAR-B29") is only partly met, because the approved scope missed other DESIGN text that is now
stale and, in one place, contradicts the new §9 text:
- DESIGN:556 (§9 "Exploration (bandit)"): "Reward = a thumb on an exploration segment ... completes
  and skips are invisible to the server". Since EAR-B29 the reward is the signal (decision 0019,
  "Bandit reward"). This is the important one: §9 now says two different things.
- DESIGN:13 (§1), :92 and :145: the learning loop runs on thumbs only.
- DESIGN:488 and :510: `rated_segment_count` / "rated segments"; the seed now fades on signals.
- DESIGN:537: adaptive `length_budget_s` "waits on EAR-B28" (B28 has landed; still not built).
- DESIGN:568 (§10 metrics as-built): completion and skips are invisible; /admin/metrics now has an
  app-listening section and the seed chart counts signals (EAR-B29b).
- DESIGN:690 (v3): app completions and "completion-based learning" listed as future.
Changing DESIGN beyond the approved wording is Needs Peter: log these in work/BLOCKED.md with
proposed wording (at least for :556) rather than widening this task.

# EAR-43: Rework the open, transitions and lead segment from the first listening notes

Story: https://www.notion.so/429074d920fe813ab5d7e9838fc9a001
Depends on: none

## Goal
Each episode opens with the date and the sections coming and hands off audibly to the first story;
every story segment is introduced by a code-chosen section label ("In sports: ..."); and the lead
is the most important corroborated story, written to say why it matters.

## Context to read
- `docs/specs/episode-structure.md`: the contract. Follow it exactly.
- `docs/decisions/0003-sections-and-lead.md`: why.
- Peter's notes: `git show ear-17-three-morning-listen:docs/v0-notes.md`, morning 2026-11-30
  (the only morning recorded so far). Read-only; do not check that branch out.
- `docs/DESIGN.md` §4 (episode structure), §7 stage 5 (script), "Script regression tests".
- `src/earbrief/script.py`: module docstring; `RULES` (~151-218); `build_prompt` (~427);
  `_read_reply`/`_segment` (~350-421); `_ground` (~711); `compose` (~1034) and `_reframe`
  (~1130-1178); `_write` (~607-652); `FALLBACK_OPEN`; `_CANDIDATE_COLUMNS` (~490);
  `offline_reply` (the fake provider, ~1294).
- `src/earbrief/rank.py`: `select_with_reasons`, `_with_exploration`, `EXPLORE_FROM`.
- `prompts/voice.md`: "The open" and "How it sounds".
- `tests/test_script_regression.py`, `tests/fixtures/frozen/`, `scripts/record-replies.sh`.
- `config/sources.yaml` (topics), `README.md` "Stage 5: script" and "Script regression".

## What to build
- `config/sections.yaml` and a loader, per the spec's table and `default`. A test that every topic
  in `config/sources.yaml` is mapped.
- The candidate query loads the source's first topic; each candidate gets its section.
- `rank`: the lead rule as a post-pass on the picks (spec, "The lead").
- Payload: `date_spoken`, `sections`, and `section` per story. `RULES` (code): the label is added
  by code (segments start with the subject, never a label); the open's three requirements; the
  first story is the lead and says why it matters. `prompts/voice.md`: rewrite "The open" to match,
  and add the lead's "why it matters" to "How it sounds" without contradicting the code rules.
- The open check and code-template fallback (spec, "The open"), including on reframe;
  `FALLBACK_OPEN` becomes the template. Log line on fallback names date and reason only.
- `_write` prepends `In <section>: ` to every story segment's `script_text`.
- The fake provider (`offline_reply`) produces an open that passes the check, so offline runs and
  existing tests exercise the real path.
- Frozen payloads in `tests/fixtures/frozen/` gain the new fields; add regression checks: the open
  passes the code check without falling back; no segment begins with a section label of its own; the
  lead segment has a sentence beyond the facts (judge or a simple check, your choice; say which).
- README: "Stage 5: script" describes sections, the open check and the lead; `docs/` none.

## Out of scope
- Selection, scores, eligibility, grounding rules and word limits, the sign-off, the local segment,
  TTS, normalize's topics, any web page, DESIGN.md (EAR-45 updates §4), the public sample (EAR-61).

## Done when
- [ ] Every topic in `config/sources.yaml` maps to a section; the map is loaded from
      `config/sections.yaml`; an unmapped topic gets `default`; tests.
- [ ] After a fake-provider script run, every story segment's `script_text` starts with
      `In <section>: ` for its story's section; the open, sign-off and local segment do not; test.
- [ ] Grounding never sees the label: a segment that passes grounding without it still passes, and
      the stored text has it; test.
- [ ] Open check: passes an open with date, all sections and a handoff; fails (and the template is
      stored) for each of: no date, a missing section, a last sentence without the first section;
      the template itself passes the check; same on a reframe; tests.
- [ ] Lead: picks with a multi-source story of higher importance than pick 1 put it first, others
      keep relative order, exploration picks keep their positions; no multi-source pick leaves the
      order unchanged; the set of picks is unchanged in every case; tests in `tests/test_rank.py`.
- [ ] The candidate log's positions match the stored segment order; existing candidate-log tests
      pass.
- [ ] Second listener: their episode's labels and lead come from their own picks (EI-4); test.
- [ ] Re-scripting the same date gives the same labels, open check result and order (EI-6); test.
- [ ] Payload carries `date_spoken`, `sections`, `section`; `RULES` and `voice.md` state the
      three requirements; test on `build_prompt`.
- [ ] `scripts/record-replies.sh` run once with the final prompt; replies re-recorded; the new
      regression checks pass on them; cost in the report.
- [ ] Existing tests pass; any expected value changed by the label or order is listed with its
      reason; no assertion removed or loosened.
- [ ] README "Stage 5: script" updated.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
- First morning after deploy: the episode's open names the date and sections and hands off; each
  story starts "In <section>:"; the lead says why it matters (the story's "live run" item; added to
  `docs/checklists/after-merge.md`).

## Paid calls
This task changes what is sent to the script model: run `scripts/record-replies.sh` once, when the
prompt and payload are final. Not again in a fix round unless the prompt changes again.

## Invariants
- EI-1: nothing about credibility, eligibility or selection changes; the lead rule only orders.
- EI-4: sections and the lead come from the listener's own picks.
- EI-6: same date, same inputs, same labels and order.
- EI-11: no new setting; a failed open check falls back to a template, never fails the run.

## Changes
Fix round 1 (review PASS with one should-fix, work/reports/EAR-43-review.md). The prompt and payload
do not change: do not run `scripts/record-replies.sh`.
- `_judged` (`src/earbrief/script.py`, ~1337): check the judge rewrite's open without touching the
  run's report (e.g. a throwaway `ScriptReport()`); set `report.open_template` and write the fallback
  log line only when the rewrite is kept and its open was replaced by the template. Test in
  `tests/test_episode_structure.py`: a rewrite whose open fails the check and that does not score
  higher leaves `open_template` False and stores the first draft's open. The existing test for a
  kept rewrite with a failing open must still pass.
- `tests/fixtures/frozen/2026-11-15-tech-and-politics.json`: the description says "led by
  technology"; make it say what leads now.
- `tests/test_script_regression.py`: the docstring that describes a check on the lead's story id no
  assertion makes: either add that assertion or correct the docstring.
- Report: in the implementation report's deviations, note that the open is checked against the
  stories that air, after grounding (the spec says before grounding; identical when nothing drops).

Fix round 2 (tester FAIL, work/reports/EAR-43-test.md). No prompt change; no paid call.
- The fallback log line for a kept judge rewrite must name the reason as well as the date (spec,
  "The open"). Make the check's reason available to `_judged` (e.g. `_checked_open` returns it, or
  `_judged` calls `opening.check` itself) and include it in the kept-path line. The tester's
  `test_a_kept_rewrite_with_a_failing_open_logs_the_date_and_reason_only` must pass unchanged;
  the rejected-rewrite tests must still pass. No other change.

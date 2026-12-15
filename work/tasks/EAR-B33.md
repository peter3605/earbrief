# EAR-B33: Tell the judge that code speaks the section labels

Story: https://www.notion.so/42a074d920fe810c86c4df6c66118a03
Depends on: none

## Goal
Since EAR-43, code speaks each story's section label ("In sports: ") before its segment, and the
script model is told not to write its own transitions. The judge still scores "transitions" as if
the writer had to bridge stories itself, and never sees the labels. After this task the judge knows
the labels are spoken by code and are the transitions, sees which label each segment gets, and
does not mark a draft down for leaving bridges out.

## Context to read
- `work/stories.md`, "EAR-B33": the story.
- `src/earbrief/judge.py`: `SYSTEM` (the rubric) and the code that builds the judge's JSON input.
- `src/earbrief/sections.py` docstring and `src/earbrief/script.py` around lines 205-215 and 763:
  how labels are chosen and spoken, and what the writer is told (keep the judge consistent with it).
- `prompts/voice.md`, the section-label bullet near line 25.
- `tests/test_script_regression.py` and `tests/fixtures/README.md`: recorded replies and how replay
  fails when the request changes.
- `README.md`, the judge / script regression sections: update them if they describe the rubric or
  the judge's input.

## What to build
1. **The judge's input** gains, for each draft segment, the section label code will speak before it
   (the same text `script.py` speaks, e.g. `"In sports"`; `null` or absent when a segment gets no
   label). Add it to the `draft.segments` entries (`{"story_id", "section", "text"}`) and describe
   the field in the `SYSTEM` input paragraph. Take the label from the same function the voicing
   path uses, so the two cannot drift.
2. **The rubric's "transitions" line** says: code speaks each segment's section label before it,
   and those labels are the episode's transitions; the writer was told not to write its own, so do
   not mark a draft down for missing bridges between stories. Score instead whether the episode
   flows when read with the labels: no segment restating its label ("In sports, ..."), no
   list-like run of disconnected sentences inside a segment, a coherent open and signoff.
   Keep the criterion's name `transitions` and the reply JSON shape unchanged, so stored verdicts
   and `CRITERIA` stay valid.
3. Re-record the script-regression replies once the prompt is final (see Paid calls).

## Out of scope
- Changing `THRESHOLD`, the criteria list, the rewrite rule, or the script model's prompt.
- Changing what code speaks or when.

## Done when
- [ ] The judge's system prompt says section labels are spoken by code and are the transitions, and
      that a draft is not marked down for not writing its own; a test in `tests/test_judge.py`
      asserts the key sentence is in the prompt sent to the provider.
- [ ] The judge's input carries each segment's section label, equal to what the voicing path
      speaks; a test builds a draft with a labelled and an unlabelled segment and checks the JSON
      the judge is sent.
- [ ] Script-regression replies are re-recorded with `scripts/record-replies.sh`, and replay passes.
- [ ] README updated where it describes the judge's rubric or input (or the report says none does).
- [ ] `scripts/test.sh tests/test_judge.py tests/test_script_regression.py tests/test_script.py`
      passes (narrowed run, CLAUDE.md rule 14), plus the shards that hold those files if you run
      the full sharded suite.

## After merge (Peter)
none. (Watch the first live mornings' transitions scores in the run log; no new checklist item.)

## Paid calls
This task changes what is sent to the judge model: run `scripts/record-replies.sh` once, after the
prompt and input are final. Record the cost it prints (or the token counts) in the report. Do not
run it again in a fix round unless the prompt or input changes again. If `.env` is missing, stop and
report BLOCKED.

## Invariants
- EI-3: only `scripts/record-replies.sh` makes a paid call; tests replay.
- EI-2: grounding scoring and the grounding checks are untouched.
- EI-11: the judge's reply shape is unchanged; a morning with the new prompt behaves as before
  apart from the score.

## Changes

**2026-12-09, eighth run (answering the BLOCKED question; Peter's decision in `work/BLOCKED.md`).**
The judge change from the first round (`sections.spoken`, `judge.py`, `script.label`, the
`tests/test_judge.py` tests and the README judge bullet) is already in the working tree, from stash
`21e571d`. The replies under `tests/fixtures/frozen/replies/` are back at the committed recording.
The first round's failed re-recording is not in the tree; it is still in the stash, and you must
not restore it. That committed recording is the base for the new mode. Do not edit these replies
by hand.

Before any paid call, build the record-missing-only mode in **`docs/specs/record-missing-only.md`**
(read it first):
- `scripts/record-replies.sh --missing-only` sets `EARBRIEF_RECORD_REPLIES=missing`, and other
  arguments still go to pytest. In `tests/test_script_regression.py`, add a recording client that
  answers a matching call from the base recording and sends only the rest to the live client, as
  the spec says. `_live_run` picks it when the variable is `missing`. Update the module docstring,
  `tests/fixtures/README.md` if it describes recording, and README "Script regression (EAR-B5)".
- The default mode (`EARBRIEF_RECORD_REPLIES=1`, the script with no flag) must behave exactly as
  it does today.

New done-when items, each proven by a test in a new file `tests/test_record_missing_only.py`. Use
a fake inner client that counts its calls and never touches a network; these tests run in the
default suite.
- [ ] A call that matches the entry at the cursor (task, model, prompt hash) is answered from the
      recording, and the inner client is never called for it.
- [ ] A call whose prompt differs, a call with a different model, and a call past the end of the
      recording each go to the inner client.
- [ ] The saved recording is the calls actually made, in order: unused entries are dropped, and
      replayed entries are copied verbatim. `ReplayLLMClient` replays it with `check_used_up()`
      passing, for a sequence of replayed, live, then replayed again.
- [ ] With a missing base file, every call goes live.
- [ ] With the variable `1`, `_live_run` (or the helper that picks the client) still uses
      `RecordingLLMClient`, which sends every call live. With it unset there is no recorder.
      With `missing`, the new client is used.
- [ ] `scripts/record-replies.sh` passes shellcheck (`scripts/test.sh` runs it).

**Paid calls, replacing the section above.** Only when the new tests and
`scripts/test.sh tests/test_record_missing_only.py tests/test_judge.py` pass, run
`scripts/record-replies.sh --missing-only`, once. In the report, quote the
`missing-only ... replayed, ... live` line for each payload and the cost. Only judge calls should
go live. If any script call goes live, say so; do not stop because of it. Never run
`record-replies.sh` without `--missing-only`, and never run it a second time, in any round.
If the narrowed run below then still fails replay, report BLOCKED with the failing test and the
summary lines. Do not try to work around it.

Narrowed run (rule 14): `scripts/test.sh tests/test_judge.py tests/test_script_regression.py
tests/test_script.py tests/test_record_missing_only.py`.

Additional invariant: EI-3. The mode makes fewer paid calls, never more. CI never records.

**2026-12-09, fix round 1 (from the review).** Correction: `scripts/test.sh` does not run
shellcheck; only `image.yml` lints `box/deploy-box.sh`. The shellcheck item is proven by
`test_record_replies_script_passes_shellcheck`, which fails in CI and skips locally when shellcheck is
missing. The orchestrator checked the fix round's test-only diff itself instead of running a
second tester and reviewer.

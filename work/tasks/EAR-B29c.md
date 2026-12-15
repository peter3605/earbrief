# EAR-B29c: Bring DESIGN §9 and G2 in line with app listening signals

Story: https://www.notion.so/42e074d920fe81abacb0edf48db65892
Depends on: EAR-B29

## Goal
DESIGN describes the learning signals the code has used since EAR-B29 (decision 0019): completes
and skips from the app count alongside thumbs, and a thumb on the same segment wins.

## Context to read
- `docs/decisions/0019-learning-from-app-events.md`: the behaviour to describe.
- `work/BLOCKED.md`, the EAR-B29 DESIGN entry: the wording Peter approved on 2026-12-06.
- `docs/DESIGN.md`: G2 (Goals table), the ranking formula and the follow_up_bonus sentence (~line
  362-366), §9 "Signal strength" and "Nightly profile update".

## What to build
Doc-only, written by the orchestrator (Peter allowed it). No code, tests or other docs change.

## Done when
- [ ] §9's signal table has "Segment completed in the app: strong positive" and "Segment skipped in
      the app: strong negative", each with "a thumb on the same segment wins".
- [ ] "Completions and skips are not signals today" is gone.
- [ ] The nightly profile update block and the follow_up_bonus line and sentence match decision 0019.
- [ ] G2 names segment completion rate for app listeners.
- [ ] Nothing else in DESIGN changes (checked by reading the diff).

## After merge (Peter)
none

## Paid calls
none

## Invariants
none (documentation of existing behaviour).

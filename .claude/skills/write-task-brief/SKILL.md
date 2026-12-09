---
name: write-task-brief
description: Write an Earbrief task brief in work/tasks/ that an implementer with no other context can build from. Use before handing any story to the implementer.
---

# Write a task brief

The implementer starts with nothing but the brief and the files it points to. The tester and
reviewer judge the work against the same brief. Write it for all three.

## Before you write

- You have read the story in `work/stories.md` and its live page on the board.
- Any contract the task needs (table, route, module API, config variable, page flow) exists in
  `docs/specs/`, and any decision it needs is in `docs/decisions/`.
- The task is one reviewable change: a few modules, and a diff a reviewer can read in one sitting.
  If the story is bigger, split it in `work/PLAN.md` first (`EAR-NN`, `EAR-NNb`).
- Each "Done when" item is either provable now by a named test or command, or moved to
  `docs/checklists/after-merge.md` because only production can show it.

## Template

Save as `work/tasks/EAR-NN.md`.

```
# EAR-NN: <story title>

Story: <Launch Control URL>
Depends on: <task IDs, or none>

## Goal
One or two sentences: what exists after this task that did not before, and why it matters.

## Context to read
- `docs/DESIGN.md` §<n>: why it is relevant
- `docs/specs/<file>.md`, section <name>: why it is relevant
- `docs/decisions/<file>.md`: why it is relevant
- `<path to existing code>`: the pattern to follow there
- `README.md`, section <name>: the section this task updates

## What to build
The behaviour, the modules, tables, routes and templates involved, and where they go in the layout
from `docs/conventions.md`. Say what, not how, unless a decision fixes the how. Name every new
setting with its default, and what unset means.

## Out of scope
What a reasonable implementer might add that you do not want in this task.

## Done when
- [ ] <observable behaviour>, checked by <test or command>
- [ ] README updated: <section>
- [ ] `scripts/test.sh` passes

## After merge (Peter)
Items moved to `docs/checklists/after-merge.md`, or "none".

## Paid calls
none | This task changes what is sent to the script or judge model: run `scripts/record-replies.sh`
once the prompt is final.

## Invariants
Which invariants in `docs/invariants.md` this task touches, by ID, and what each means here; or
"none".
```

## Rules

- Link to design, spec and story text; do not copy long passages. Two copies drift.
- "Done when" items describe behaviour, not effort. "A second listener's token gets 404 from
  `/audio/<id>.mp3` for the first listener's episode, covered by a test" can be checked. "Audio is
  secured" cannot.
- Name the edge cases you care about. For Earbrief they are usually: a second listener (EI-4), a
  setting left unset (EI-11), a day with no eligible stories, a rerun of the same date (EI-6), a
  migration on a database that already has rows, an expired or reused token, a form posted twice,
  and text from a user or a feed reaching a template (escaping).
- Any task that touches a page names the route, who may see it (public, signed-in listener, feed
  token, admin) and what a wrong or missing credential gets (404, as today).
- Any task that touches the morning run says what happens to the primary listener's episode if the
  new code fails.
- Do not change a brief after the implementer has started, except to answer a BLOCKED question.
  Note the change at the bottom under `## Changes`.

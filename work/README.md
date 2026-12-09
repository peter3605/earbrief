# work/

The working state of the agent loop. Everything here is written by the agents so that a run can
stop, compact or restart without losing its place.

| File | Purpose |
|---|---|
| `PLAN.md` | The stories for the current milestone, in order, with status |
| `stories.md` | A snapshot of those stories from Launch Control (the board wins if they differ) |
| `STATE.md` | What the orchestrator has done, is doing and will do next |
| `BLOCKED.md` | Blocked tasks, and questions and approvals that need Peter |
| `BOARD.md` | Board updates the orchestrator could not make itself (only if Notion was unavailable) |
| `tasks/EAR-NN.md` | The brief an implementer works from |
| `reports/EAR-NN-impl.md`, `-test.md`, `-review.md` | What each agent did and found |

## The agents

| Agent | Model | Does |
|---|---|---|
| orchestrator | Opus | plans, decides, writes specs and briefs, commits, pushes `loop/public`, updates Launch Control |
| implementer | Sonnet | builds one brief |
| tester | Opus | verifies one story against its brief, adds missing tests |
| reviewer | Opus | reviews one story against the design, conventions and invariants |

Auto-compact is set to 400k tokens in `.claude/settings.json`. Every command in a loop session uses
the loop's own database (`earbrief_loop` in the shared dev Postgres) and has no provider keys.

## Starting a run

From the worktree:

```
cd ~/Repos/earbrief-loop
claude --agent orchestrator
```

Then type:

```
Run milestone public.
```

The first time, Claude Code asks you to trust the folder and shows the commands that
`.claude/settings.json` pre-approves. Docker Desktop must be running (the tests need the dev
Postgres). The orchestrator's instructions hold the whole procedure, so the prompt can stay short.

## Resuming

Start the same way and type `Continue milestone public.` The orchestrator reads `STATE.md` and
`PLAN.md` and picks up from there.

## After a run

1. Read the summary at the top of `STATE.md`.
2. Work through "Needs Peter" in `BLOCKED.md`; answer in place.
3. Review the draft PR from `loop/public`. Merging to `main` deploys, so merge in pieces if it is
   large (the summary suggests where to cut), and work through `docs/checklists/after-merge.md`
   after each deploy, including any `docs/checklists/apps-infra/` change.
4. Run `/lc:reconcile` (or apply `BOARD.md`) so the board matches what merged.

## Using the repo without the loop

Plain `claude` starts a normal session here. The loop only runs when you start with
`--agent orchestrator`. Your own work on EAR-17 stays in `~/Repos/earbrief`, on its own branch.

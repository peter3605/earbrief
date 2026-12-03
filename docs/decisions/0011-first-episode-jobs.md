# 0011: First-episode jobs

Date: 2026-12-03. Story: EAR-59. Spec: `docs/specs/first-episode-jobs.md`.

## Decision

- **A `jobs` table and a one-job-per-minute runner.** The worker is not long-running (§18.6). The
  runner handles one job per timer tick and exits, so a job never shares the 384m worker memory
  with another. The table allows one first-episode job per listener, so "one per account" is a
  database rule, not a check in code.
- **The lock is a session-level advisory lock on a dedicated connection.** The morning run uses
  several connections (decision 0008), so a transaction-level lock would not cover it. The morning
  run waits up to 20 minutes for it, and then runs anyway with an alert: the primary's episode
  matters more than a rare overlap, and `(listener_id, episode_date)` still prevents a second
  episode.
- **A `morning_runs` marker table.** The date a job uses and the 04:45 quiet window need to know
  whether today's stories exist and whether the run has finished. Today only memory knows this.
  `finished_at` is written even when the run fails. The window also ends at 08:00 ET, so a morning
  run that never starts cannot leave jobs queued all day.
- **The 15-minute stop is enforced at checkpoints.** A stage past the deadline is rolled back, so
  nothing is half-published. `anyio.fail_after` covers a call that hangs. The systemd timeout is
  the backstop, and a stale-job sweep cleans up after it.
- **Failed jobs are not retried.** The listener's episode comes from the next morning run. Retrying
  would spend money on a run that already failed once, for an episode due within hours anyway.
- **Off until the timer exists.** `FIRST_EPISODE_JOBS` is unset by default, so merging changes no
  page until Peter installs the timer and sets it (EI-11).
- **Onboarding's own model calls stay outside the daily spend tables**, like `/setup` today. The
  calls are rate-limited (5 an hour) and cost well under a cent each.
- **A listener who joins after that morning's run started is not counted as missed by the 06:00
  check.** They were never in that run, and their first episode is the job's.

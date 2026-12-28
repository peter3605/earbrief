# apps-infra change for EAR-B32: hourly delivery by time zone

**What it enables:** each listener's episode is built at 05:00 in their own time zone and checked
at 06:00 there (decision 0015, `docs/specs/time-zone-delivery.md` Part B).

**Until it is applied:** nothing changes. `DELIVERY_BY_TIME_ZONE` is unset, so `worker` and
`check-published` behave exactly as today. The new `--tick` commands exit 0 without building or
sending anything.

**Assumes** EAR-59's apps-infra change (`docs/checklists/apps-infra/EAR-59.md`) is applied: the
`first-episodes)` case and `earbrief-first-episodes.timer` in the timer list. If it is not, apply it
first, or leave its lines out of the lists below.

## Order

Steps 1 and 2 are safe at any time. **Do steps 3 and 4 together, on the same day, outside 04:45–07:00
ET.**
- If the flag is on while the old ET timers remain, two runs start at 05:00 ET.
- If the ET timers are gone while the flag is off, nothing builds the primary's episode.

1. Merge and deploy EAR-B32. The deploy runs migrations 0028 (`listeners.time_zone`) and 0029
   (`shared_stage_runs`), and the image gets the `tick` and `check-tick` compose services.
2. Apply part A of the patch below (the new jobs and timers) as `apps-admin`. While the flag is off,
   each hourly tick logs "delivery by time zone is off" and exits 0. The ET timers keep building
   and checking as today.
3. Set the flag. Either:
   - add `DELIVERY_BY_TIME_ZONE: "1"` to the shared `*settings` block in
     `box/docker-compose.box.yml` (a one-line commit to `main`), then deploy; or
   - `aws ssm put-parameter --profile apps-admin --name /earbrief/DELIVERY_BY_TIME_ZONE --type String --value 1`, then redeploy.

   It must reach `worker`, `check`, `jobs`, `tick`, `check-tick` and `web` (both ways do). `web` only uses it to say
   "usually ready by 6am in your time zone" instead of "5am New York time" (EAR-B56).
4. Right after step 3 is deployed, apply part B: remove the ET timers and point the silent-run
   alarm at the tick.

## Patch, in `~/Repos/apps-infra`

### Part A: `box/earbrief-job.sh`, the `tick` and `check-tick` jobs

Add two cases beside `first-episodes)`.
- **`tick`** falls through to the script's normal success report (`publish 0`), as `run` does, so
  the silent-run alarm in part B can see it. That is about 720 `put-metric-data` calls a month,
  which costs nothing measurable.
- **`check-tick`** reports only on failure, as `first-episodes` does.

```bash
    tick)
        preflight
        compose_run tick || fail "the hourly tick exited $? (its log names the listener or stage)"
        ;;
    check-tick)
        preflight
        compose_run check-tick || fail "the hourly check exited $? (2: NTFY_TOPIC unset; 1: no database or no ntfy)"
        exit 0
        ;;
```

Add both to the header comment and the `usage:` line.

### Part A: `box/earbrief-tick.timer` and `box/earbrief-check-tick.timer` (new)

```ini
# earbrief EAR-B32: builds the listeners whose local time is 05:00-06:00.
[Unit]
Description=earbrief hourly delivery tick (apps-infra)

[Timer]
OnCalendar=*-*-* *:00:00
Unit=earbrief-job@tick.service
Persistent=false
AccuracySec=5s

[Install]
WantedBy=timers.target
```

`earbrief-check-tick.timer` is the same with:
- `Description=earbrief hourly missed-episode check (apps-infra)`
- `OnCalendar=*-*-* *:00:30`
- `Unit=earbrief-job@check-tick.service`

A tick is stopped by the job service's timeout before the next hour, so ticks never overlap. Listeners
whose tick failed are not built that day: the check names them, and you can rerun within their hour
with `systemctl start earbrief-job@tick`. This matches decision 0015, which has no automatic
catch-up.

### Part A: `earbrief.tf`, add the timers

```hcl
  earbrief_timers = ["earbrief-run.timer", "earbrief-check.timer", "earbrief-audio-sync.timer", "earbrief-first-episodes.timer", "earbrief-tick.timer", "earbrief-check-tick.timer"]

  earbrief_files = {
    # ...existing entries...
    "/etc/systemd/system/earbrief-tick.timer"       = filebase64("${path.module}/box/earbrief-tick.timer")
    "/etc/systemd/system/earbrief-check-tick.timer" = filebase64("${path.module}/box/earbrief-check-tick.timer")
  }
```

Then run `terraform plan`, `terraform apply` and the earbrief-sync document.

### Part B (step 4): remove the ET timers and move the silent-run alarm

In `earbrief.tf`:
- Drop `earbrief-run.timer` and `earbrief-check.timer` from `earbrief_timers` and from
  `earbrief_files`.
- In `earbrief_run_silent`, change the dimension from `Job = "run"` to `Job = "tick"`, and change
  `alarm_description` to:
  "earbrief: the hourly delivery tick has not reported for 26 hours, so no episode is being made.
  Over SSM: systemctl list-timers 'earbrief-*' --all, then send earbrief-sync again (it enables the
  timers only after a deploy)."
- Update the comment above `earbrief_run_silent` to match: the tick reports every hour.
- In `earbrief_job_failed`'s `alarm_description`, change "(the morning run, the 06:00 publish
  check, or the S3 audio copy)" to "(the hourly delivery tick or check, the first-episode runner, or
  the S3 audio copy)".

Check that the earbrief-sync document disables timers that leave the list. If it does not, run
`systemctl disable --now earbrief-run.timer earbrief-check.timer` on the box. Then run
`terraform plan`, `terraform apply` and the earbrief-sync document.

## Check

- After step 2:
  - `systemctl list-timers 'earbrief-*'` shows `earbrief-tick` and `earbrief-check-tick` at the
    next hour.
  - `journalctl -u earbrief-job@tick -n 5` shows "delivery by time zone is off".
- After step 4:
  - `earbrief-run` and `earbrief-check` are gone from the timer list.
  - Hours with no listener due log that nobody is due.
- The first morning:
  - The 05:00 ET tick's log ends with the primary's `status=published`, as the morning run does
    today.
  - `/admin/metrics` shows the primary on time.
  - No ntfy alert arrives.
- A day after step 4, `earbrief-run-silent` is OK in CloudWatch (now watching `Job=tick`).

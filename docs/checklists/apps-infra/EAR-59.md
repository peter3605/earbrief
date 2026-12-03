# apps-infra change for EAR-59: the first-episode job timer

**What it enables:** new listeners get their first episode within minutes of onboarding, instead of
the next morning (DESIGN §18.6, `docs/specs/first-episode-jobs.md`).

**Until it is applied:** nothing changes. `FIRST_EPISODE_JOBS` is unset in
`box/docker-compose.box.yml`, so onboarding queues no job, and the subscribe page says the first
episode arrives tomorrow morning, as before EAR-59.

**Order:**
1. Merge and deploy EAR-59. The deploy runs migration 0026, and the image gets the `jobs` compose
   service.
2. Apply the patch below (Peter, as `apps-admin`).
3. Check it, as below.
4. Set `FIRST_EPISODE_JOBS: "1"` on the `web` service in `box/docker-compose.box.yml` (a one-line
   commit to `main`), and deploy.

## Patch, in `~/Repos/apps-infra`

### `box/earbrief-job.sh`: a `first-episodes` job

Add a case before `--preflight)`. A tick with nothing to do is the normal state, so this job reports
JobFailed only on failure, not 1,440 successes a day:

```bash
    first-episodes)
        preflight
        compose_run jobs || fail "the first-episode runner exited $?"
        exit 0
        ;;
```

Also add it to the header comment and to the `usage:` line
(`run|check|audio-sync|first-episodes|--preflight`).

### `box/earbrief-first-episodes.timer` (new)

```ini
# Installed to /etc/systemd/system and enabled by the earbrief-sync SSM
# document. Runs one queued first-episode job a minute (earbrief EAR-59). The
# runner itself keeps out of the morning run's way (04:45 ET until it finishes).
[Unit]
Description=Run earbrief's queued first-episode jobs (apps-infra)

[Timer]
OnCalendar=*-*-* *:*:00
Unit=earbrief-job@first-episodes.service
Persistent=false
AccuracySec=5s

[Install]
WantedBy=timers.target
```

A tick that starts while the previous one is still running is skipped by systemd, because the
service is still active. That is what keeps jobs one at a time.

### `box/earbrief-job@first-episodes.service.d/timeout.conf` (new)

```ini
# A first-episode job is stopped at 15 minutes by the app; this is the backstop.
[Service]
TimeoutStartSec=17min
```

### `earbrief.tf`

```hcl
  earbrief_timers = ["earbrief-run.timer", "earbrief-check.timer", "earbrief-audio-sync.timer", "earbrief-first-episodes.timer"]

  earbrief_files = {
    # ...existing entries...
    "/etc/systemd/system/earbrief-first-episodes.timer"                        = filebase64("${path.module}/box/earbrief-first-episodes.timer")
    "/etc/systemd/system/earbrief-job@first-episodes.service.d/timeout.conf"   = filebase64("${path.module}/box/earbrief-job@first-episodes.service.d/timeout.conf")
  }
```

Check that the earbrief-sync document creates the drop-in's parent directory and runs
`systemctl daemon-reload` before enabling the timers. If it writes files without creating
directories, add a `mkdir -p` for `/etc/systemd/system/earbrief-job@first-episodes.service.d`.

Then `terraform plan` and `terraform apply`, and run the earbrief-sync document as for any other
change to these files.

## Check

On the box:
- `systemctl list-timers earbrief-first-episodes.timer` shows the next run within a minute.
- `systemctl start earbrief-job@first-episodes` returns, and
  `journalctl -u earbrief-job@first-episodes -n 20` shows the runner exiting with nothing to do.
- `systemctl show earbrief-job@first-episodes -p TimeoutStartUSec` shows 17min.

After step 4 above, onboard a test invite. The subscribe page goes from "queued" to "in your feed"
within about five minutes, and the journal shows one job run.

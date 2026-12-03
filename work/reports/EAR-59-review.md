# EAR-59 review report

Verdict: PASS
Summary: Round 1 found no blockers and two should-fix items. Both are now fixed. Fix 3 adds timeout spend accounting, and it is correct. The morning run's lock and marker are unchanged from round 1: every lock, alert and marker step logs its failure and never raises, the finished marker and the lock release are in `finally`, and tests cover each case. Nothing can stop the primary's episode, or delay it beyond the bounded lock wait.

## Round 2

Fixed since round 1:
- **labelled=True** (jobs.py:397). A job's failure alert now names the listener, and the failed-stage test asserts `(late)` in the ntfy body.
- **Compose comments** (box/docker-compose.box.yml:17-21, 142). Both now name `earbrief-first-episodes.timer`, and the header lists the timer and the `jobs` service.
- **Timeout spend (new):**
  - `_earlier_spend` reads the listener/date `daily_spend` row in a new transaction before `run_pipeline` starts.
  - After the rollback, `_account_for_timeout` sets the row to that earlier value plus `tokens.used` and `chars.used`, as an absolute upsert. The checkpoints before the timeout committed increments of that same usage, so an absolute value counts it exactly once.
  - It writes one `pipeline_runs` row with outcome `timeout`, the run's usage and `cost_cents`. This matches spec step 8.
  - `run_pipeline` is untouched.
  - The tester's three-case test (timeout at the script, tts and publish checkpoints) compares against an independent full run, so it would fail on lost or double-counted spend.
- **`_run_listener` defaults** (run.py). `tokens`/`chars` default to None and fall back to `from_env()`, exactly as before. `_Morning.run_one` passes neither, so the morning run is unchanged.

Findings:
- [Note] run.py, `tokens = tokens or ...`: this relies on `TokenBudget` and `CharacterBudget` being truthy. They are plain dataclasses with no `__bool__` or `__len__`, so it works, but `if tokens is None` would say what is meant. No action needed.
- [Note] jobs.py:442, `morning: Any`: this works around the circular import. The `TYPE_CHECKING` import already used for `Preflight` would let it be typed. No action needed.
- [Note] jobs.py `_account_for_timeout`: the absolute write would overwrite another writer's spend for the same listener and date. That can only happen if the morning run went ahead without the lock on that date (alerted, and rare). The tester raised it. Accepted.
- [Note] jobs.py, the `except Exception` ("error") path: it still drops the rolled-back stage's spend. This is out of the brief's scope (timeouts only), and it is a bug path that also exits 1, so it gets noticed.
- [Note] **test_the_runner_prints_no_secret:**
  - Removing `"late" not in output` is required by fix 1, because the brief now wants the run line labelled. It is not a weakening of EI-8.
  - Listener names are not personal data: accounts name listeners `listener-<id>` (accounts.py:261), and the morning run already prints names when there are several listeners.
  - The token assertion is kept and still covers the log.
  - The tester's new test_a_real_accounts_job_names_it_only_by_its_listener_label_everywhere checks stdout, stderr, the log and the ntfy request for a real invited account. It asserts no token, email, `@`, `/feed.xml` or email local part, and that `listener-<id>` is present. Net coverage of EI-8 on the job path is stronger than before.
- Round 1 notes still stand: a misleading lock alert when the database is down, one extra query per listener in `check_published`, and a job that times out leaving that date's episode part-built (noted in the brief).

Invariants checked: EI-3, EI-4, EI-5, EI-6, EI-8, EI-9, EI-10, EI-11. All hold. EI-9 is better than in round 1: spend from a timed-out job now counts against the per-listener cap and the global cap.

For the orchestrator: one assertion's expectation changed. I judge this a correction forced by the brief's fix 1, with the protection moved to a stronger test, not a narrowing. "Narrowing, weakening or deleting a test" is a Needs Peter item, though, so log it for Peter to see if you read that rule strictly.

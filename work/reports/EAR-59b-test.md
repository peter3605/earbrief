# EAR-59b test report

Status: PASS
Suite: scripts/test.sh (full, no arguments), 2055 passed, 0 skipped, 0 failed (27 deselected: the paid
`script_regression` tests, left out by pyproject's addopts); email Worker pass 15, fail 0, skipped 0.
Last line: `== all checks passed`

Done when:
- Unexpected error after committed stages, whole usage counted once, `error` row, job failed/error, returns 1:
  proven by test_an_unexpected_error_counts_the_runs_whole_usage_once[script|tts] (earlier spend 7/3,
  independent reference run), plus my test_an_error_inside_the_tts_stage_counts_what_was_spent_and_leaks_nothing
  (raises part way through TTS, from inside the provider call) and test_an_error_at_the_publish_checkpoint_counts_the_whole_run.
  These fail if the accounting is removed (spend and run row both differ).
- Accounting failure still settles the job and returns 1: proven by
  test_an_unexpected_error_still_fails_the_job_when_the_accounting_fails (the helper is stubbed) and my
  test_a_raise_inside_the_real_accounting_helper_still_settles_the_job (the real helper runs and raises part way).
- EI-8, no message, token or email in the log or stderr: proven by the marker and token assertions in the
  implementer's test. My TTS test adds an account with a real email and puts the marker, email and token
  in the exception message.
- Existing tests unchanged and passing: the diff only adds to tests/test_jobs.py; test_jobs.py 59 passed.
- Spec step 11 matches the code: checked by reading it. The timeout path changes only the helper's
  name and its new `outcome` argument.
- scripts/test.sh passes: see Suite.

Tests added:
- tests/test_jobs.py: an error inside TTS for a real account (spend, run row, no leaks), an error at the
  publish checkpoint, a raise inside the real accounting helper, and a successful job writing no error
  or timeout row (EI-11).

Failures: none

Beyond the brief: none
Notes: the full suite takes about 24 minutes (pytest 1461.95 s). The first full run was killed when I
handed back early; this report is from the second, complete run.

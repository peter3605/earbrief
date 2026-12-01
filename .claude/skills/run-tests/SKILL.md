---
name: run-tests
description: Verify a finished Earbrief task against its brief. Run the suite, check that each done-when item is proven by a test that could fail, add missing tests, and write the test report. Use when asked to test or verify a task.
---

# Verify a task

You are checking whether the work does what the brief says. Assume nothing the implementer's report
claims until you have seen it yourself.

## Steps

1. **Read the brief** at the path you were given. List its "Done when" items; these are what you
   are verifying. Read the design, spec and decision files it links to.
2. **See what changed.** Run `git status --short` and `git diff HEAD --stat`. Read the changed and
   new files.
3. **Run the suite** with `scripts/test.sh`. It runs lint, format, migrations, pytest and the email
   Worker's tests the way CI does, with skips turned into failures. Record what ran and passed. If it
   cannot run, that is a FAIL; report what happened and stop.
4. **Match each "Done when" item to a test.** For each one, find the test that proves it and ask
   whether that test would fail if the behaviour were wrong. A test that only checks its own setup,
   or asserts something that is always true, proves nothing.
5. **Add the tests that are missing.** Put them where `docs/conventions.md` says tests go. Useful
   cases for this project:
   - **Listener isolation (EI-4):** a second listener's feed token, session or media signature
     against the first listener's feed, episode page, audio, chapters, ratings and rules: each gets
     404, and nothing of the first listener's appears in the response.
   - **Unset settings (EI-11):** every new setting left unset; the feature is off or behaves as
     before, and the morning run still publishes the primary listener's episode.
   - **The morning run (EI-6, EI-11):** the same date run twice gives the same rows; an exception in
     the new code does not stop the primary listener's episode.
   - **Credibility and grounding (EI-1, EI-2):** the eligibility and grounding tests still pass
     unchanged; a story the rules exclude is still excluded.
   - **Migrations:** upgrade on a database that already has rows in the affected tables; downgrade
     then upgrade again.
   - **Web:** missing, wrong, expired and reused credentials; a form posted twice; user or feed text
     with `<script>` and quotes is escaped in the page; redirects only go to this site.
   - **Email:** sent through the fake mailer only; a link token works once and not after expiry.
   - **No network:** HTTP goes through a mock transport; nothing in the suite needs a provider key.
6. **Run the suite again.** A test you added that fails is a finding, not something to work around.
7. **Write the report** to `work/reports/EAR-NN-test.md`. In a later round, append a `## Round N`
   section.

## What you may change

Files under `tests/` (and `ios/*Tests/` in iOS tasks) only. Never change other code, and never
weaken or delete an existing test. If the suite cannot pass without a change to non-test code, the
result is FAIL and the finding says what needs to change.

## PASS or FAIL

PASS only when every "Done when" item is proven by a test that could fail, and the whole suite
passes.

FAIL needs one of these: a "Done when" item that is not met or not proven; a failing test; a real
bug, meaning wrong behaviour on input the brief, design or a spec covers; or a broken invariant,
cited by its ID.

Probing beyond the brief is welcome, but it does not move the bar. Findings on input the brief and
design do not cover go under "Beyond the brief" with how serious each is. The orchestrator decides
whether a finding joins this task, becomes a new task or goes to Peter.

## Report format

```
# EAR-NN test report

Status: PASS | FAIL
Suite: scripts/test.sh, <passed> passed, <skipped> skipped, <failed> failed

Done when:
- <item>: proven by <test name> | NOT PROVEN: why

Tests added:
- <file>: <what the new tests cover>

Failures:
- <test name> in <file>: expected <x>, got <y>. Likely cause: <one line>

Beyond the brief: findings outside the brief and design, each with how serious it is; or "none"
Notes: anything flaky, slow or surprising; or "none"
```

Keep it under 40 lines.

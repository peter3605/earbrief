---
name: review-code
description: Review the change for a finished Earbrief task against its brief, the design, the conventions and the invariants, then write the review report with a PASS or CHANGES verdict. Use when asked to review a task.
---

# Review a task

The tester has shown the code does what the brief says. You are checking what tests do not: that it
is the right change, that it keeps the invariants, that it is safe to deploy to the production box,
and that it will be easy to build on.

## Steps

1. **Read the brief**, then `work/reports/EAR-NN-impl.md` and `work/reports/EAR-NN-test.md`.
2. **Read the change.** Run `git status --short` to find new files and `git diff HEAD` for changed
   ones. Read every changed and new file in full, not only the diff lines.
3. **Read what it is judged against:** the design, spec and decision files the brief links to,
   `docs/conventions.md` and `docs/invariants.md`.
4. **Go through the checklist** below and write down each finding with its severity.
5. **Write the report** to `work/reports/EAR-NN-review.md`. In a later round, append a `## Round N`
   section and say which earlier findings are now fixed.

## Checklist

**Scope**
- Does the change do what the brief asks, all of it, and nothing listed under "Out of scope"?
- Are there deviations the implementer did not report?

**Invariants**
- Check each invariant the brief names, and any other the change touches, by ID.
- EI-1, EI-2: did any credibility rule, threshold or grounding check get looser, even by a default?
- EI-3, EI-9: can any new code path call a provider without a budget, or from the test suite?
- EI-4: every query that reads per-listener data filters by `listener_id`; every route that shows it
  checks the credential and answers 404 otherwise. Look for ids taken from the request and trusted.
- EI-5: does any public page read the database, config or the request beyond what it did?
- EI-8: secrets, tokens, magic links, emails or raw IPs in logs, errors, templates or reports;
  tokens stored unhashed; comparisons not constant-time (`hmac.compare_digest`).
- EI-10: does the migration add only, with defaults that keep existing rows valid, and a working
  downgrade? Will it lock a large table on the live database?
- EI-11: with every new setting unset, does the feed and the morning run behave as before?

**Web safety**
- Autoescaping left on; no `|safe` on anything a user or feed wrote.
- POST for every change; SameSite cookies or a token against cross-site posts; no open redirect
  through a `next` or similar parameter; rate limits where the brief asks.

**Correctness**
- Does the code match the design and specs where they are specific? Where they differ, they win.
- Edge cases: a second listener, a day with no stories, a rerun, an expired token, a deleted
  account, an empty form, a feed with odd characters.
- Do errors surface (logged with the episode date and listener), or are they swallowed?

**Production fit**
- The box is a 2 GB t4g.small shared with other apps: no unbounded queries, no loading every story
  or episode into memory, no N+1 queries on the feed or a page.
- Anything that needs Peter after merge (SSM parameter, apps-infra change, live check) is in
  `docs/checklists/after-merge.md`.

**Tests**
- Would the tests fail if the behaviour were wrong?
- Is anything important reachable only through code no test runs?

**Maintainability**
- Does it follow `docs/conventions.md`: logic in pure functions in a module, routes and CLIs thin,
  module docstrings that say why, README updated?
- Is there a simpler way to do the same thing? Is anything built for a need that does not exist yet?
- Are names accurate?

## Severity

- **Blocker:** breaks an invariant, contradicts the design, a spec or the brief, a security hole, or
  a real bug. Any blocker means CHANGES.
- **Should fix:** will cost time later; a convention broken, a missing edge-case test, needless
  complexity. Three or more mean CHANGES.
- **Note:** worth knowing, no action needed. Never a reason for CHANGES.

Do not raise style preferences the conventions do not cover. Do not ask for work the brief put out
of scope; if you think the brief is wrong, say so under "For the orchestrator".

## Report format

```
# EAR-NN review report

Verdict: PASS | CHANGES
Summary: two or three lines on the change and its quality.

Findings:
- [Blocker] <file>:<line>: what is wrong (EI-N if an invariant). Fix: what to do.
- [Should fix] <file>:<line>: what is wrong. Fix: what to do.
- [Note] <file>:<line>: observation.

Invariants checked: EI-N, EI-N ... all hold | which do not
For the orchestrator: none | a problem with the brief, design, spec or plan
```

Keep it under 40 lines.

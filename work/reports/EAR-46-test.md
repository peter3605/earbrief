# EAR-46 test report

Status: PASS
Suite: scripts/test.sh, 1304 passed, 0 skipped, 0 failed (27 deselected; email worker skipped 0). Last line: `== all checks passed`

Second run (2026-12-02), judged on `git diff HEAD docs/DESIGN.md` against the code and work/BLOCKED.md's answer.

Done when:
- §18 covers every story item: met (18.1-18.13: waitlist and cap, magic link plus Apple later, users/listeners, catalog and the 2-outlet rule, onboarding, first episode, both caps, 06:00 fit, deletion, email-in, Peter-only).
- §2 non-goals: met. Multi-tenant, login system and "no mobile app" are gone; §5.1 keeps EAR-45's `/listen` sentence and points to §18.
- Settings with defaults, unset safe (EI-11): met. MAX_ACTIVE_LISTENERS 10, LISTENER_CONCURRENCY 1 (box 2), GLOBAL_DAILY_SPEND_CENTS unset means no cap, SMTP_PORT 587, mail on only when all four are set.
- No contradiction with invariants, PLAN or stories: met (details below). EAR-60's "no rows remain for a deleted listener" still holds, because raw_items rows belong only to the admin listener.
- No new dependency: met. Apple JWT is flagged as Peter's decision (18.11, BLOCKED.md). Mail uses smtplib.
- scripts/test.sh passes: met (above). This is a prose change, so the suite proves nothing broke and nothing more.

Review edits checked against the code:
- §18.4: matches eligibility.py (`SINGLE_SOURCE_MIN_TRUST = 0.85`, excluded when `max_trust < 0.85`) and §3 rule 3. `beta` is defined, and the wording matches EAR-51's corrected note.
- §18.9 retired_spend: names no nullable listener_id and no PK change, and never reassigns rows to listener 1. These fit daily_spend (PK listener_id, episode_date; 0005) and pipeline_runs (listener_id NOT NULL; 0016). EI-10 holds.
- §18.9 raw_items: the exception is stated with EI-7. raw_items.listener_id exists (0020, EAR-50), and email items are listener 1's.
- §18.6/§18.8 advisory lock: in both sections. No lock exists in src today, so this is new design and consistent.
- Notes: listeners from EAR-B11 is correct (0017). SMTP_HOST/PORT and MAIL_FROM are in box/docker-compose.box.yml, and only the username and password come from SSM. `add-user` is hyphenated and reads the email from a prompt.

Tests added: none (DESIGN.md prose only; no code to test).
Failures: none.

Beyond the brief:
- Medium (EI-11): §18.6/18.8 do not say what the 05:00 run does when a first-episode job already holds the advisory lock. If it blocks with no timeout, a hung job could hold up the primary's episode. Suggest a job start cutoff before 05:00 or a bounded wait.
- Low: §18.9 adds "spend and run records" into retired_spend. daily_spend and pipeline_runs record the same tokens, so adding both would double count. Say which table supplies each column: cost_cents only exists on pipeline_runs and episodes.
- Nit: §18.2's `add-user --admin --listener 1`. The existing `--listener` takes a NAME (`primary`), not an id (admin.py).
- Nit: §18.6's first bullet still says "Before 05:00 ... yesterday's"; the third bullet has the exact rule. They are consistent, but the first is redundant.
Notes: pytest took 7m22s. The previous run's unconfirmed suite is now confirmed.

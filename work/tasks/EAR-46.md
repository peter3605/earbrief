# EAR-46: Write the public-product design: accounts, topic catalog, onboarding, limits and API

Story: https://www.notion.so/429074d920fe8187b651fd6db71af5d6
Depends on: none

## Goal
DESIGN.md has a "Public product" section that the Phase B stories (EAR-50 to 66) and the iOS
stories build against. The orchestrator wrote it (work/PLAN.md: "EAR-46 is yours to write"); there is
no implementer step. The tester and reviewer judge the text.

## Context to read
- The story in `work/stories.md` ("EAR-46") and the Phase B and C stories it serves (EAR-50, 51,
  54-62, 65, 66, B26, B32).
- `work/PLAN.md`: "Decisions already made" and the EAR-46 note (no new dependency; no AWS
  credentials in the containers, so mail goes through SES SMTP with `smtplib` behind a mailer
  interface with a fake).
- `docs/invariants.md`, `CLAUDE.md` "Hosting", `README.md` settings table.
- The change: `git diff docs/DESIGN.md` (§2 non-goals, §5.1 "Explicitly not building", new §18).

## What was built
- §18 "Public product", with 13 subsections: who it is for; accounts and listeners (data model);
  sign-in; topic catalog; onboarding; first episode; limits and cost; fitting before 06:00; account
  deletion; email-in scoping; the iOS app; what stays Peter-only; privacy.
- §2 non-goals revised; §5.1's "not building a login system" line now points to §18.

## Out of scope
- Code, migrations, tests and README. The EAR-45 edits to the rest of DESIGN.md are stashed and
  blocked; do not apply them.

## Done when
- [ ] §18 covers every item in the story's "Done when": who it is for; free with waitlist and cap;
      magic-link sign-in (Apple with the app); users-to-listeners model; topic catalog and the 2+
      independent outlets rule; onboarding steps; first episode right after sign-up; per-listener
      and global spend caps; fitting before 06:00; account deletion; email-in scoping; Peter-only.
- [ ] §2's non-goals no longer say multi-tenant, login system or mobile app are out.
- [ ] Every new setting is named with a default, and unset keeps today's behaviour or turns the
      feature off (EI-11): `MAX_ACTIVE_LISTENERS`, `LISTENER_CONCURRENCY`,
      `GLOBAL_DAILY_SPEND_CENTS`, `SMTP_*`, `MAIL_FROM`.
- [ ] Nothing in §18 contradicts `docs/invariants.md`, the decisions in `work/PLAN.md`, or the
      Phase B stories' "Done when" (report any conflict with the story ID).
- [ ] No new dependency is implied.
- [ ] `scripts/test.sh` passes (no code changed).

## After merge (Peter)
- Read §18: it is your document. The story's last item, "Merged", is yours.

## Paid calls
none

## Invariants
EI-1 (credibility rules unchanged for every listener), EI-4 (per-listener scoping: topics, email-in,
deletion), EI-11 (settings default safe). The section must respect each one.

## Changes
Fix round 1 (tester FAIL, work/reports/EAR-46-test.md). The orchestrator edited §18:
- `LISTENER_CONCURRENCY` defaults to 1 and the box sets 2. `SMTP_PORT` is 587, and mail is on only
  when the host, username, password and `MAIL_FROM` are all set.
- Sign in with Apple's new dependency is flagged in §18.11 and in BLOCKED.md. So is EAR-58's
  Playwright.
- Listener names are `listener-<id>`, with nothing from the email.
- The primary's morning episode is exempt from the global cap, and first-episode jobs count toward
  it.
- A first episode is dated the day of the stories it uses.
- Deletion covers every listener- or user-keyed table, checked by column. The user row is kept as
  `deleted` with its email replaced.
- Apple private-relay addresses are covered. The privacy list includes listen events.

Fix round 2 (tester FAIL on an unfinished suite run only; work/reports/EAR-46-test.md). §18.6: a
first episode uses yesterday's stories until that morning's shared stages finish, not just before
05:00. §18.9: the kept user row's `listener_id` is set to NULL, and spend already counted toward
the day's global cap stays counted.

## Changes
- 2026-12-02 (second run): restored from stash 889ae26 on top of EAR-45 (c652eb4). The one conflict
  (§5.1 "Explicitly not building") keeps both: EAR-45's `/listen` sentence and EAR-46's pointer to
  §18. Peter accepted the review's four edits and three notes (`work/BLOCKED.md`, 2026-12-01), and
  the orchestrator made them as DESIGN text: §18.4 single source at trust ≥ 0.85 and `beta`
  defined; §18.9 `retired_spend` (no nullable `listener_id`, no key change, never reassigned to
  listener 1) and `raw_items` exempt from the deletion test; §18.6/§18.8 one advisory lock shared by
  first-episode jobs and the morning run; listeners from EAR-B11; SMTP_HOST/PORT and MAIL_FROM in
  `box/docker-compose.box.yml`; `add-user` reads the email from a prompt. Header is Draft v0.4,
  2026-12-02.
- 2026-12-02, from the tester's "Beyond the brief" (orchestrator, DESIGN text): §18.6 jobs only
  try the lock and never wait; no job starts from 04:45 ET until the morning run ends; a job is
  stopped after 15 minutes with nothing published. §18.9 `retired_spend(episode_date, tokens,
  tts_characters)` is fed from `daily_spend` only (it stores usage, not cents; `pipeline_runs`
  records the same usage). §18.2 `--listener primary` (the option takes a name). §18.6's first
  bullet no longer repeats the dating rule.

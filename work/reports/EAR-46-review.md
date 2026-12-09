# EAR-46 review report

Verdict: PASS
Summary: Second run. DESIGN text only: §18, the §2 non-goals and §5.1, plus header v0.4. Every first-run finding
is fixed and matches the code, and so are the tester's "Beyond the brief" edits made after its run. Nothing new
breaks an invariant. All findings below are documentation text only. No code, migration or test changed, so the
tester's suite run (`== all checks passed`, 1304 passed) still stands. I did not rerun it.

Earlier findings, now fixed:
- [Blocker, fixed] §18.4: now "outlets below trust 0.85 can never pass", and `beta` is a single primary source at
  >= 0.85 (`SINGLE_SOURCE_MIN_TRUST`). This matches eligibility.py and §3 rule 3. EAR-51's note is corrected too.
- [Should fix, fixed] §18.9: `retired_spend(episode_date, tokens, tts_characters)` is fed only from `daily_spend`.
  Its columns match 0005, where usage is stored and not cents. pipeline_runs (0016) is not added again, so nothing
  is counted twice. No nullable listener_id, no PK change, no reassignment to listener 1. EI-10 holds.
- [Should fix, fixed] §18.9: `raw_items` is the one listed exception (EI-7), and the reason is stated.
- [Should fix, fixed] §18.6/§18.8: one advisory lock. Jobs only try it and never wait, start no later than 04:45 ET,
  and are stopped after 15 minutes. A job started at 04:44 is therefore gone by 05:00, and EI-11 holds.
- Notes fixed: EAR-B11; SMTP_HOST/PORT and MAIL_FROM go in box/docker-compose.box.yml; `add-user` reads the email
  from a prompt. `--listener primary` matches admin.py (NAME) and 0017 (listener 1 is `primary`).

Findings:
- [Note] docs/DESIGN.md:830: the text says what a job does about the lock but not what the morning run does. It is
  safe as written, because the cutoff and the 15-minute stop bound any wait. "Until the morning run has finished"
  also needs a marker that a failed or missing run still sets, or jobs stay queued all day. Both are for the jobs
  story (EAR-59) to state.
- [Note] docs/DESIGN.md:766: `listener-<id>` fits the listeners.name CHECK. Because name is NOT NULL UNIQUE, the
  id has to come before the insert (for example from nextval). This is detail for the implementer.
- [Note] docs/DESIGN.md:881: users.listener_id is itself a `listener_id` column. The deletion test passes on it
  only because the kept user row's listener_id is set to NULL first, as the text says. The test should check it.
- [Note] docs/DESIGN.md:763: long, unwrapped lines in §18.2 and §18.9. Cosmetic.

Invariants checked: EI-1, EI-4, EI-5, EI-6, EI-7, EI-8, EI-9, EI-10, EI-11 all hold.
For the orchestrator: none. Carry the first note into the EAR-59 brief.

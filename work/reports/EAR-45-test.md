# EAR-45 test report (fix round 1)

Status: PASS
Suite: scripts/test.sh, 1304 passed, 0 skipped, 0 failed (27 deselected by the suite's markers; email Worker 15/15). Last line: `== all checks passed`
(An earlier run this round was cut off at 11% when I handed back too early; this is a full rerun that exited 0.)

Done when (checked by reading this round's diff against the code):
- grep railway/supabase/neon/R2/fly.io on docs/DESIGN.md: prints nothing.
- Header Draft v0.3, 2026-12-01: yes.
- §5/§13/§14 box, RDS, S3, SSM, ntfy: unchanged from round 0 (verified then); §5 storage row now says only episode MP3s go to S3 hourly, matching docs/shared-box.md:14 (review should-fix 3: fixed).
- §8: "each served request is logged ... raw rows keep the segment and byte range ... not used to infer what was played ... one `fetch` per device burst (gap > 30 min, sessionize.SILENCE)". Matches listens.py `_INSERT` and sessionize.py (SILENCE = 30 min, grouped by episode/ip_hash/ua_hash). Review should-fix 2: fixed. "Nightly job" is accurate: the daily run calls sessionize (README ~788).
- §5.1 audio endpoint: "each request is logged, and it counts only as a per-episode fetch". Review should-fix 1: fixed.
- Demo step 8 (review blocker): "and nothing more" is gone; it says "records each audio request, with hashed IP and user agent, but counts it only per episode ... never as segments played". Fixed, and true to listens.py.
- Step-8 tests: test_the_demo_page_says_thumbs_are_the_signal_not_byte_ranges and test_the_demo_pages_signal_step_names_thumbs_listen_and_episode_fetches_only are unchanged from round 0 and pass. The third, test_the_demo_pages_signal_step_does_not_say_less_is_recorded_than_is, passes. It fails on the round-0 text: it requires "records each audio request" and rejects "nothing more" in step 8.

Tests added: none this round.

Failures: none.

Findings against the brief's "## Changes":
- Low: Changes asks for "Apple Podcasts (EAR-25)" wherever the text generalises to all podcast apps. §1 and step 8 were fixed. DESIGN still generalises at :91 (§4 "podcast apps fetch the whole file at once (EAR-25)"), :552 (§9 bandit "podcast apps fetch the whole episode") and :564 (§10 "podcast apps fetch whole episodes (EAR-25)"). This is text only; the orchestrator decides.
- Nit: DESIGN :13 cites "(EAR-25)" twice in one sentence.

Beyond the brief:
- Who added test_..._does_not_say_less_is_recorded_than_is: unknown. It is uncommitted and only adds checks. No report claims it: the implementer's report lists no test change, and I did not write it. tests/test_web.py was last modified 2026-12-02 08:11, after the implementer's report (01:34) and before this test session began.
Notes: the suite is slow on this machine (the implementer's run took about 50 minutes). This round's full run took 7m53s of pytest. Two third-party deprecation warnings.

# EAR-45 review report

Verdict: PASS
Summary: Round 2. All four round-1 findings are fixed, and the text now matches the code. Step 8 of the demo page says each audio request is recorded (listens.py `_INSERT`, with keyed `ip_hash` and `ua_hash`) and counted only per episode. DESIGN §5.1, §8 and the §5 storage row match listens.py, sessionize.py (`SILENCE` = 30 min, grouped by episode, ip_hash and ua_hash) and docs/shared-box.md:14 (only `episodes/*.mp3`, hourly). The orchestrator's later edits (DESIGN lines 13, 91, 552, 564) are correct. §3 is untouched.

## Round 2: earlier findings
- [Blocker] index.html step 8 "and nothing more": fixed. It now reads "records each audio request, with hashed IP and user agent, but counts it only per episode". test_web.py's third step-8 test fails if the old sentence comes back.
- [Should fix] DESIGN §5.1 :136 and §8 :451: fixed. :136 says "each request is logged, and it counts only as a per-episode fetch". :451 says the raw rows keep the segment and byte range but are not used to infer play, with one `fetch` per device burst per episode.
- [Should fix] DESIGN §5 storage row :123: fixed. Only episode MP3s are copied to S3, by an hourly host timer.
- [Note] "Podcast apps" generalisation: handled. §1 :13 and step 8 name Apple Podcasts as what EAR-25 measured. :91, :552 and :564 say other apps "are assumed to" fetch the same way.

Findings (all documentation or template text only; none need a change):
- [Note] index.html:233-239: step 8 says the same thing twice: "never which segments were played" and then "never as segments played", and both "hashed IP" and "IP addresses are stored only as keyed hashes". It is accurate, and EAR-61 rebuilds the page.
- [Note] docs/DESIGN.md:552: one bullet cites EAR-25 twice: "*As built (EAR-25, EAR-B1):* Apple Podcasts (EAR-25)". Cosmetic.
- [Note] docs/DESIGN.md:24: G2 keeps its 70% target but now measures the thumbs-up share of rated segments, which is a new measure. This is a goal, not a credibility threshold, but Peter should notice it in the diff (already in after-merge.md as "read the v0.3 diff").
- [Note] DESIGN.md changed after the tester's run (the orchestrator's text edits). No test or script reads DESIGN.md, so the tester's `== all checks passed` still covers the template and the tests, which have not changed since.

Invariants checked: EI-1, EI-2 (§3 and every threshold unchanged; follow_up wording is decision 0002's), EI-3/EI-9 (no provider path), EI-5 (static template text only), EI-8 (no secrets; hashing described correctly), EI-10/EI-11 (no migration, no setting): all hold.
For the orchestrator: none. after-merge.md has the EAR-45 entry. PLAN.md still shows EAR-45 "in progress", so update it when you commit.

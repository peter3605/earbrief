# EAR-45: Bring DESIGN.md and the demo page in line with what was built

Story: https://www.notion.so/429074d920fe814d958dc2ff4a2cffab
Depends on: none

## Goal
`docs/DESIGN.md` and the live demo page describe the system as it runs today: the shared AWS box,
thumbs as the learning signal, and the episode structure, lead and follow-up bonus built in this
milestone. The README sends readers to DESIGN.md, so it must not contradict the README.

## Context to read
- The story text in `work/stories.md` ("EAR-45"): the "Done when" and notes.
- What was actually built, which is the source of truth for every edit:
  - `README.md`, the case study and "Learning from thumbs, not from listening" (~line 68): EAR-25
    showed that byte ranges do not tell you what was played.
  - The hosting facts: `CLAUDE.md` "Hosting", `docs/shared-box.md`, `box/docker-compose.box.yml`.
  - `docs/decisions/0002-follow-up-bonus-from-thumbs.md`, "Proposed DESIGN §7 wording": apply it.
  - `docs/decisions/0003-sections-and-lead.md` and `docs/specs/episode-structure.md`: the §4
    episode structure (section labels, the checked open, the lead rule).
  - Code, where a fact is unclear: `src/earbrief/` (e.g. `web/`, `profile.py`, `rank.py`, `alerts`
    or `guards.py` for ntfy).
- `docs/DESIGN.md` in full.
- `src/earbrief/web/templates/index.html`, the demo page, step 8 "Listening is the signal" (~233).
- `tests/test_web.py`: how the index page is tested.

## What to build
DESIGN.md edits. Keep its structure, numbering and voice, and change only what is wrong. Nothing is
written for the future (EAR-46 adds the public product; do not start it).
- Header: `**Status:** Draft v0.3`, `**Last updated:** 2026-12-01`.
- §4 Episode structure: every story segment gets a section label (`In <section>: `) spoken by code;
  the open names the date and the sections and hands off, is checked by code, and falls back to a
  template; segment 1 is the lead (the most important pick with 2+ independent sources), not simply
  the highest-ranked pick.
- §5 (table, 5.1), §13 and §14: the shared AWS box (EC2 t4g.small arm64, Docker, shared Caddy),
  systemd timers that run the worker, RDS Postgres 18 with pgvector, S3 audio synced by a host
  timer, SSM secrets, ECR and the deploy workflow, SES, ntfy alerts. Replace Railway, Supabase,
  Neon and R2 everywhere in the file, including §7 stage 7 and §8. Keep cost numbers where they
  still hold; mark any you cannot back from the repo as an estimate.
- §7 stage 4: the follow_up term per decision 0002's proposed wording.
- §8 "Range-served audio + tracking": range requests are still served (apps need them), but they
  are logged only as episode-level fetches and are not used to infer what was played. Describe the
  `/listen` page and thumbs if the section doesn't already.
- §9: thumbs and typed rules are the signals. Signal strength, the nightly profile update and the
  bandit describe what they read today; remove completion and skip inference, or mark it as waiting
  on the app's own player (EAR-B28).
- §10 live metrics and §15 milestones: replace any exit criterion that cannot be measured in a
  podcast app (e.g. "completion rate is measurable") with one that can, using what the README's
  evaluation section actually measures (thumbs, replay nDCG, grounding rejection rate).
- §16: mark questions 1 and 3 answered, each with one line saying how (EAR-25: byte ranges don't
  show listening, so per-segment thumbs replaced them). Question 2 stays open (EAR-44 is blocked).
  Question 5 gets one line noting that the follow-up bonus (decision 0002) can make it worse.
- Anything else in DESIGN.md that contradicts the README or the code in the same way: fix it, and
  list each fix in your report.

Demo page, `index.html` step 8: rewrite "Listening is the signal" so that thumbs in the `/listen`
player and typed rules are the signal. Podcast-app fetches count only per episode, not as segments
played. Keep the sentences about IP hashes and rules being shown back if they are still true. Add a
test in `tests/test_web.py` that the page no longer claims byte ranges show what was played and
that it mentions thumbs.

## Out of scope
- The public-product section and §2's non-goals (EAR-46).
- Any change to a credibility rule, threshold or trust score in §3. Describe, don't change.
  Decision 0001 makes the code match §3 rule 5; leave §3 as is unless it is factually wrong, and if
  it is, report it rather than editing it.
- The rest of the demo page (EAR-61 rebuilds it), the README, and any code other than the test.

## Done when
- [ ] `grep -niE "railway|supabase|neon|\bR2\b|fly\.io" docs/DESIGN.md` prints nothing, or only
      lines saying the system moved off them.
- [ ] §5, §13 and §14 describe the box, RDS, S3, SSM and ntfy, matching `CLAUDE.md` "Hosting".
- [ ] §8 to §10 and §15 describe thumbs-first learning; no exit criterion depends on completions in
      a podcast app.
- [ ] §4 describes section labels, the checked open and the lead, matching the spec; §7 has the
      follow_up wording from decision 0002.
- [ ] §16: questions 1 and 3 are marked answered; 2 stays open.
- [ ] The header reads Draft v0.3, 2026-12-01.
- [ ] The demo page's step 8 describes thumbs and episode-level fetches; a test in `tests/test_web.py`
      fails if the old range-request claim comes back.
- [ ] Your report lists every DESIGN section changed, with one line each.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
- Read DESIGN.md v0.3's diff: it is your document (this story is one of the two the loop may edit).
- The live demo page at https://earbrief.peterho.dev shows the new step 8 after deploy.

## Paid calls
none

## Invariants
None changed. EI-1: §3's credibility rules are described, not altered.

## Changes
- 2026-12-01 (second run): the work was restored from stash 8c141fc. Decision 0002's §7 wording is
  in §7 stage 4 (the follow_up comment and the note under the formula). The first run's
  `scripts/test.sh` was refused by the permission check, so the change has never been through the
  suite. Peter has since allowed agents to run the suite on a DESIGN.md change.
- 2026-12-01, fix round 1 (from `work/reports/EAR-45-review.md`). Correction to "What to build":
  range requests are not "logged only as episode-level fetches". `listens.py` writes a
  `listen_events` row per request for each segment the bytes overlap. The sessionizer then collapses
  these into fetches, one per device burst (a gap longer than `SILENCE`, 30 minutes, starts a new
  burst), and they are counted only per episode, never as segments played. Make the review's
  blocker and should-fixes (step 8 in `index.html`; DESIGN §5.1 ~136, §8 ~451, §5 storage row
  ~123), and say "Apple Podcasts (EAR-25)" where the text generalises to all podcast apps. The
  step-8 tests in `tests/test_web.py` must still pass unchanged.
- 2026-12-02, after fix round 1 (orchestrator, doc text only): DESIGN lines 13, 91, 552 and 564 now
  attribute whole-episode fetching to Apple Podcasts (EAR-25), with other apps assumed, and line 13
  cites EAR-25 once. `tests/test_web.py::test_the_demo_pages_signal_step_does_not_say_less_is_recorded_than_is`
  was added by the round-1 tester run that ended on an API error before it reported. It only adds
  checks, it passed the retried tester's suite run, and it is kept.

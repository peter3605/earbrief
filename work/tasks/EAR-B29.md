# EAR-B29: Learn from the app's listening events in the profile update and the bandit

Story: https://www.notion.so/429074d920fe81198dbdd67323c232b8
Depends on: EAR-B28a (done, ca0a3ec). Does not need B28b (the iOS player): the events table and
route exist; tests insert rows directly.

## Goal
For listeners who use the app, completions count as positive and skips as negative, alongside
thumbs and at the same weight, in the nightly profile update, the exploration bandit and
follow_up_bonus. Explicit thumbs still win per segment. `/admin/metrics` shows completion and skip
rate by story position for app listeners (goal G2 as first written).

## Context to read
- `docs/specs/app-signals.md`: **the contract**.
- `docs/decisions/0019-learning-from-app-events.md`, 0018 (what an event means), and
  0002-follow-up-bonus-from-thumbs.md.
- `docs/DESIGN.md` §9 "Signal strength" and "Nightly profile update": today's maths, which stays.
  Do not edit DESIGN.md.
- `src/earbrief/profile.py`: `_RATINGS` (~515), `update` (~575), `arm_counts`, the constants.
- `src/earbrief/bandit.py`: read-only; posteriors are written by `profile.update`.
- `src/earbrief/script.py` `_CANDIDATE_COLUMNS` (~529-552) and `load_candidates`;
  `src/earbrief/rank.py` (~138, ~198).
- `src/earbrief/metrics.py`: `_BY_POSITION`, `collect`; `src/earbrief/web/app.py` `admin_metrics`;
  `src/earbrief/web/templates/metrics.html`.
- `migrations/versions/0031_app_listen_events.py`; `src/earbrief/listen_events.py`. Do not confuse
  `app_listen_events` with the older `listen_events` table (byte ranges).
- Tests to follow: `tests/test_profile.py`, `tests/test_bandit.py`, `tests/test_follow_up.py`,
  `tests/test_metrics.py`, `tests/test_listen_events.py` (fixtures for events).
- `README.md`: the profile/learning section and the admin metrics section.

## What to build
- `src/earbrief/signals.py` as the spec says, used by the profile update, the arm counts and the
  `follow_up` column. One definition, no copies.
- The profile update, bandit rewards and follow_up_bonus read signals; `UpdateResult.from_app`.
- The "App listening" section of `/admin/metrics`.
- README: one or two lines each where the profile update, follow_up_bonus and the metrics page are
  described.
- No migration, no new setting, no ranking weight change.

## Out of scope
- Adaptive `length_budget_s`; a weak positive for "started only"; any web player events.
- Changing `docs/DESIGN.md` (Peter's; the orchestrator logs it).
- Any iOS code. Any change to ingestion or the route.

## Done when
- [ ] Signals are tested as the spec's "Tests (B29)" lists:
      - thumbs win;
      - the latest complete or skip wins;
      - start and stop alone give nothing;
      - non-story chapters and other listeners are ignored;
      - the cutoff filters on `received_at`.
- [ ] The profile update is tested:
      - a completed-only segment acts as a thumbs-up and a skipped-only one as a thumbs-down, on
        the embedding and the topic weights;
      - a mix of thumbs and events in one update;
      - `from_app` is counted;
      - the seed fade counts app signals.
- [ ] Bandit rewards are tested:
      - a completed exploration segment adds alpha;
      - a skipped one adds beta;
      - a thumbs-down beats a completion;
      - a normal-slot segment changes nothing.
- [ ] follow_up_bonus is tested:
      - a completed parent earns it;
      - a thumbed-down parent that was completed does not;
      - a skipped parent does not;
      - a replay cutoff before `received_at` ignores the event;
      - another listener's completion does not count (EI-4).
- [ ] `/admin/metrics` is tested:
      - rates by story position across two listeners, the latest event winning;
      - start-only pairs counted in `started`;
      - the total row;
      - the empty-state sentence;
      - the section rendered behind the admin token, and the route still 404s without it.
- [ ] EI-11: existing profile, bandit, follow-up and metrics tests pass with assertions unchanged.
      A new test shows that a second listener's events change nothing for the first listener.
- [ ] No log line carries event contents or ids (EI-8).
- [ ] README updated.
- [ ] `scripts/test.sh tests/test_signals.py tests/test_profile.py tests/test_bandit.py
      tests/test_follow_up.py tests/test_metrics.py tests/test_rank.py tests/test_listen_events.py`
      ends `== all checks passed`. This is a narrowed run; CI runs the full suite (Peter,
      2026-12-05). The lint and type steps in `scripts/test.sh` still cover the whole tree.

## After merge (Peter)
- Once he has used the app for a few days, check `/admin/metrics` "App listening" for his
  positions, and that his next morning's `profile update` log line shows `from_app` > 0.

## Paid calls
None. Nothing sent to the script or judge model changes.

## Invariants
- EI-4: signals, rewards and follow-ups use only this listener's thumbs and events. The metrics
  aggregate is admin-only.
- EI-8: no event contents or client ids in logs.
- EI-11: with no events, every output is as today; the profile update stays best-effort, so a
  failure never stops the episode.

# EAR-B30a: Sources and why, part 1: record the score terms, the why service, the API field and the web episode page

Story: https://www.notion.so/429074d920fe81d29e21dc025c8bc398 (EAR-B30, part 1 of 2)
Depends on: EAR-B26b, EAR-39 (both done)

## Goal
For every story segment, a listener can see which outlets reported it, with links, and how many
independent sources backed it. They can also see whether it was an exploration pick, and the main
reasons it was chosen, in plain words. This works on the web episode page and in the JSON API that
the app will use (B30b). It is what sets Earbrief apart: you can check where every story came from
and why it was picked.

## Context to read
- `docs/specs/segment-why.md`: **the contract**. `docs/decisions/0020-why-this-story.md`.
- `docs/specs/candidate-log.md`, `src/earbrief/candidates.py` (`entries`, `write`, `for_day`):
  EAR-39's rows, which this extends through `detail`.
- `src/earbrief/rank.py`: `score`, `Scored`, `Selection`, `select_with_reasons`, `Weights`.
  `src/earbrief/script.py`: `_log_candidates`, `_as_listener_sees`, `_VISIBLE_MEMBERS`.
  `src/earbrief/cluster.py`: `outlet_key`, `independent_source_count`.
- `src/earbrief/episodes.py` (`episode_segments`, `_RATED_SEGMENTS`) and `src/earbrief/web/api.py`
  (`SegmentOut`, the episode route); `docs/specs/api.md` around line 102-142.
- `src/earbrief/web/app.py`: `player_context`, `/listen/{id}`, `/account`, `feedback_guard`.
  Templates `player.html`, `_player.html`, `account_episode.html`; the design-system classes from
  EAR-57.
- Tests to follow: `tests/test_rank.py`, `tests/test_candidates.py`, `tests/test_api*.py`,
  `tests/test_listen*.py` or wherever `/listen` is tested; the private-items tests from EAR-50.
- `README.md`: the ranking or candidate-log section, the JSON API section and the web player section.

## What to build
- The weighted terms and the rules adjustment, from the same code path as `score`, recorded in
  `candidate_outcomes.detail` with the count of sources the listener could see (picked and
  exploration rows only).
- `src/earbrief/why.py` with `Why`, `Outlet` and `segment_why`, using the visibility rule that
  ranking uses (shared, not copied).
- `SegmentOut.why` in the API, and a regenerated `docs/api/openapi.json`.
- The "Sources and why" `<details>` on each story chapter in `_player.html`.
- README lines in the three sections above.
- No migration, no new setting, no ranking weight change, no change to which stories are picked.

## Out of scope
- Anything in `ios/` (that is B30b). The feed's show notes and `/feedback` stay as they are.
- Back-filling terms for old episodes.
- Showing raw scores or weights anywhere.

## Done when
- [ ] Ranking is unchanged: `score == sum(terms) + rules` holds on varied candidates, including one
      with no profile and one with a rule. Existing rank and candidate tests pass with their
      assertions unchanged.
- [ ] Picked and exploration rows carry `detail.terms`, `detail.rules` and `detail.sources`; other
      outcomes do not; a rerun of the same date rewrites them (EI-6); a failure while building
      `detail` still lets the script and episode finish (EI-11). Tested.
- [ ] `segment_why` is tested as the spec's "Tests (B30a)" lists:
      - outlets and their order;
      - another listener's private item never shows (EI-4);
      - a non-http URL becomes plain text;
      - each reason rule: tie order, the 0.02 floor, corroboration below 2, exploration first and
        the rules sentence;
      - `recorded = False` for an old episode;
      - another listener's episode gives `{}`.
- [ ] The API is tested: `why` is present on story segments and null on the open and close;
      another listener's episode is 404. `openapi.json` includes the field, and the schema test
      passes.
- [ ] The web page is tested: `/listen/{id}` with the right token shows the outlets and reasons
      and `/account` shows the same block. No token and no session, or another listener's token,
      gets 404. A `<script>` in a feed title is escaped.
- [ ] No log line carries a URL or a listener's reasons (EI-8).
- [ ] README updated.
- [ ] `scripts/test.sh tests/test_rank.py tests/test_candidates.py tests/test_why.py
      tests/test_api.py tests/test_api_episodes.py tests/test_web.py` (adjust it to the real
      names of the API and web test files, and say which in the report) ends
      `== all checks passed`. This is a narrowed run; CI runs the full suite (Peter, 2026-12-05).

## After merge (Peter)
- The day after deploy, open that morning's episode on `/account`. Check that each story's
  "Sources and why" lists real outlets and reasons that make sense.

## Paid calls
None. Nothing sent to the script or judge model changes.

## Invariants
- EI-4: outlets come only from items this listener can see; another listener's episode is 404
  (web) and `{}`/404 (service/API).
- EI-6: a rerun rewrites the rows; a published episode keeps them.
- EI-8: no URLs or reasons in logs.
- EI-11: recording the terms is best-effort and never stops an episode; no new setting.

## Changes
- 2026-12-05, fix round 1 after review (PASS with two should-fixes, work/reports/EAR-B30a-review.md):
  - `episodes.episode_segments` and `SegmentView` do not compute `why`. `listen_events.ingest` must not
    run `segment_why`. The API's `get_episode` calls `segment_why` after `episode_segments`, as
    `player_context` does. A test shows that `ingest` makes no `story_items` query, or does not call
    `segment_why`.
  - The README API row names the nullable fields: "`segment_id`, `rating`, `source` and `why` are null
    for the open and sign-off".

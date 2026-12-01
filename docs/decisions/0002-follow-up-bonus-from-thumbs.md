# 0002: follow_up_bonus is earned by a thumbs-up on the parent story

Date: 2026-12-01 · Story: EAR-42 · Status: decided by the orchestrator; the DESIGN §7 wording is
proposed for Peter (DESIGN is his outside EAR-45/46)

## Context
DESIGN §7 scores `0.10 · follow_up_bonus -- parent story I completed before`. Completions are
invisible in podcast apps (EAR-25), so the term was never built and `config/ranking.yaml` leaves it
out. EAR-42 uses thumbs instead, until the app's own player (EAR-B28) can report completions.

## Decision
- `follow_up_bonus` is 1 for a story whose `parent_story_id` story aired in one of this listener's
  episodes dated before the episode being built, where this listener's latest rating on a segment of
  that parent is a thumbs-up; otherwise 0. If the parent aired more than once and was rated more
  than once, the most recently updated rating decides (a later thumbs-down cancels an earlier up).
  No rating, or a thumbs-down, is 0. Only one level: a grandparent's rating does not count.
- Loaded with the candidate (one more column in `script._CANDIDATE_COLUMNS`, so offline replay gets
  it too), scoped by `listener_id` (EI-4). `rank.Candidate` gains `follow_up: bool = False`, so code
  and tests that build candidates without it behave as before.
- `config/ranking.yaml` gains `weights.follow_up: 0.10`. `Weights.follow_up` defaults to `0.0`, so a
  candidate ranking file written before this (`RANKING_CONFIG_PATH`) loads and scores as it did.
- With no profile, similarity's share is spread over all the other terms, follow_up included. This
  scales every no-profile score by the same factor, so the order of stories without the bonus does
  not change, but the recorded numbers do.
- Offline replay must not see the future: the candidate loaders take an optional `rated_before`
  cutoff, and only ratings updated before it count. The morning run passes none (every rating so
  far); `eval/replay.py` passes `run_started(date)`, the same cutoff it uses for the profile and
  rules.
- The 7-day re-air rule and its parent-story exception (eligibility) are unchanged. Follow-up
  fatigue (open question 5) stays open: one thumbs-up on a parent gives the bonus (at most 0.10) to
  every story that names it as parent, on every later day, until the listener rates it down.

## Why not the alternatives
- Count any listen (`listen_events`): an app downloading the file is not a listen (EAR-25).
- Bonus for any aired parent: rewards a storyline the listener may have disliked.
- Any thumbs-up ever, ignoring a later down: the listener's latest opinion should win, as it does
  for `segment_ratings` itself.

## Proposed DESIGN §7 wording (for Peter)
Replace the comment on the follow_up line with
`-- 1 when I thumbed up the parent story (completions once the app player reports them)`, and add
under the formula: "Until the app's own player reports completions (EAR-B28), follow_up_bonus is
earned by the listener's latest rating on the parent story's segment being a thumbs-up."

## Revisit when
EAR-B28 reports completions; or follow-ups start crowding episodes (open question 5).

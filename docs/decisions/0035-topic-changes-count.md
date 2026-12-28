# 0035: Topic changes count from the next episode

Date: 2026-12-28. Story: EAR-B55. Spec: `docs/specs/topic-changes.md`. Updates decision 0010, whose "the
ranking does not read `listener_topics`" stays true: the ranking reads what *changed*, through the profile vector.

## Decision

- **Record the difference, not a new mix.** Each topic added or removed after sign-up is one row in
  `topic_changes`. The stored seed, learned vector, interests, rules, arms and `seeded_at` are never written by a
  topic change. So typed words, podcasts and ratings are kept by construction, and a listener with no rows gets
  exactly today's numbers. That includes everyone whose saved list already differs from sign-up: no backfill.
- **Apply it when the script is built.** The listener's vector is nudged in memory towards added topics and away
  from removed ones. Nothing is lost if the nudge cannot be made: the episode uses the old mix, and the next run
  tries again.
- **Removing takes back; it does not become a dislike.** Removal subtracts at most the share the mix has of that
  topic. "No NBA" is still said in the listener's own words.
- **Added topics fade like the seed, over 60 ratings given after the change. Removals do not fade**, because they
  can only take back what is there. The seed fades to nothing at 60 ratings, so re-seeding alone would have
  changed nothing for an established listener.
- **Exploration: a removed topic's arms are sampled at the "everything else" prior**, in memory, with their
  ratings kept. Without this a new listener who removes a topic could still get it in up to three exploration
  slots a day. Added topics get no arm boost: they compete for the main slots.
- **One shared vector per catalog topic**, embedded by the worker when first needed and kept in `topic_vectors`.
  Saving topics makes no model call at all, however often an app saves.
- **The primary is left out** at both ends: no rows are written for listener 1 and none are read.

## Not chosen

- *Parse and embed the sign-up text again.* It costs a parse per change, the reply differs each time (so typed
  words would drift), imported shows cannot be told from parsed phrases, and it does nothing after 60 ratings.
- *Match stored interests to topics and drop them.* They are paraphrases that may mix a topic with typed words.
- *Boost or filter stories by topic.* Story topics are free-form model output (decision 0003), so a code map from
  the catalog to them would be a guess.

## Limits

- Topics are compared by meaning, so removing one also slightly lowers close neighbours, and a listener who typed
  "NBA playoffs" and then removes NBA hears somewhat less of it. The typed statement itself stays.
- The step sizes are starting points, to be judged by listening.

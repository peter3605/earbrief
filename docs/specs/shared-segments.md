# Spec: shared stories (EAR-B48)

**Status: proposed.** Nothing here is built or approved. Decision: `docs/decisions/0034-shared-stories.md`.
`docs/DESIGN.md` is unchanged; the parts that would need Peter's edit are listed at the end.

## The idea
Today each listener's script is written by its own model call, even when ten people get the same story.
Write each story once a day, voice it once, and let each episode pick from those. Only the open, the
sign-off, the choice of stories and their order stay personal.

## What is shared today, and what is not
| Work | Today |
|---|---|
| Ingest, normalize, cluster | Once a day for everyone |
| Script and judge | Per listener: one script call, up to two backfill calls, retries, one or two judge calls and at most one reframing call |
| Audio clips | Keyed by text, voice, settings and model, with no listener in the key. Identical text already costs nothing the second time, but two scripts almost never contain identical text |
| Joining, loudness, episode file | Per listener |

So the missing piece is shared **text**. Once the text is identical, the audio is shared with no change to TTS.

## A shared story
**Text rules.** It must stand alone. It cannot say "first", "next" or "earlier", name its place, or
explain why it leads. Today the first story is told it is the lead and says why it matters; that sentence
moves to the personal open, written by code (see "The personal part"). The spoken label ("In sports: ") is added by code from the same public
source, so it is the same for everyone and stays part of the voiced text.

**Table `shared_segments`** (new; additive migration):

| Column | Meaning |
|---|---|
| `story_id`, `item_id` | The story, and the public item the text was written from |
| `source_key` | sha256 of every fact given to the writer: the public items' ids, titles, summaries, entities, sources, claim types, and the `cites_source` and `needs_attribution` flags |
| `version` | `standard`, or another set version (see "Style notes") |
| `writer_key` | sha256 of the rules, voice guide, model and target length |
| `script_text`, `est_seconds` | What is voiced |
| `state`, `reason` | `writing`, `ready` or `rejected`, and which check failed |
| `cost_cents`, `created_at` | For the shared cap and for pruning |

Unique on (`story_id`, `source_key`, `version`, `writer_key`). There is no listener column, by design: the
row must not say who asked for it.

**Keys do the invalidation.** A changed fact, prompt or model gives a new key and new text. Old rows are never
edited. A story that gains a source during the day would therefore be rewritten for a later time zone.
That is correct but costs money, so a `ready` row under 12 hours old is reused when the new sources
change neither the item it was written from nor any credibility result. A correction, a changed claim type or a
changed attribution flag always rewrites.

**An episode's own rows stay.** `segments` keeps one row for each story of each episode, with its own copy of the text, `item_id`
and position, plus a nullable `shared_segment_id`. Ratings, chapters, "why", listening data and account
deletion keep working on `segments` as they do now.

**Two listeners at once.** The writer inserts the `writing` row first; the unique key lets one win. The other
takes other stories first, then checks again. A `writing` row older than five minutes may be taken over, so
a crash never blocks a story.

## The personal part
- **Selection and order** do not change: profile, rules, exploration, follow-up, caps and the lead rule run
  per listener in code.
- **Open:** one small call given the date, the sections and the titles of the episode's shared stories. The existing open check and
  code template stay. The model does not say why the lead matters: that check covers only the date, the sections and the
  hand-off, so such a claim would go unchecked (EI-2). If the open gives a reason, code adds one fixed sentence from the
  recorded reasons, as `why.py` does.
- **Sign-off:** a set line from code, or part of the same small call.
- **Local segment** (traffic and weather): unchanged: the primary, and listeners who chose the DC traffic and weather topic.
- **What is lost:** bridges between two particular stories (the section labels already do most of that work), and the lead's
  line on why the news matters. A code-written reason says why the story was chosen for this listener, which is not the same.

## Style notes
A `style` rule ("skip the score", "more depth") goes into the script prompt today. Shared text cannot
follow one person's note.

| Option | What the listener gets | Cost at 100 listeners (estimate) | Problem |
|---|---|---|---|
| A. Selection only | Topics, own words and ratings choose the stories; everyone hears the same telling | 190 cents a day | Notes about how to tell stories do nothing, and the page must say so |
| B. Two or three set versions ("Standard", "Short", "More detail") | A choice that is real and predictable | 275 (two), 360 (three) | Saves little or nothing below about ten listeners |
| C. Full personal writing | Today's behaviour | 1,090 | Grows with every listener |

**Proposed: A for guests, C for the primary.** Peter's episode does not change at all. Leave room for B through
`version`, and build it only if guests ask for it. Saved style notes are kept, not deleted, and the
page tells their owner that they are not used.

## Isolation (EI-4)
A shared text may be written only from what a stranger could see.

- **The public view.** The shared writer loads a story through the existing visibility code
  (`_as_listener_sees`), as a viewer who is nobody. That viewer does not exist yet and must be
  exact: with a null listener id the visibility SQL yields null for a private item, the story does not count as having a hidden
  member, and its stored, possibly private text comes back. So it needs an explicit public rule, or a non-null id that can
  never be a listener's, and a test that a null id is refused. An item counts only when `raw_items.listener_id` is
  null and its source is not `primary_only`. Title, summary, entities and source are recomputed from
  those items. The writer never receives a hidden item, so there is nothing to filter afterwards.
- **Credibility is judged on the public view.** A story that passes the two-source rule only because of a
  forwarded newsletter is not shareable (EI-1).
- **A listener who sees more** (someone whose forwarded newsletter is in the story, or the primary with a
  `primary_only` source) has two possible paths. The primary keeps personal writing. A guest gets the shared text
  if the public view passes; otherwise the story is not in their episode. Personal text is never written to
  `shared_segments`.
- **No trace of demand.** No listener id, count of requests or reason for writing is stored or logged.
- **Tests before any rollout:** a marker planted in a forwarded newsletter and in a `primary_only` item never
  reaches `shared_segments`, a prompt, a cache clip, or another listener's episode; a story backed only by
  private items gives no row.

## Grounding, the judge and failures
- **Grounding (EI-2):** each shared text passes the same per-story checks before it is marked `ready`, with one
  rewrite. If it still fails it is `rejected`, and every listener's selection moves to its next story. Only a `ready`
  row can be voiced. The listener's own eligibility checks still run at selection.
- **The judge** scores a whole episode today, partly on transitions and repetition. Voice and grounding move to
  the shared text, scored once. Repetition becomes a code check against stories already aired to that listener.
  `episodes.judge_score` for a shared episode is the mean of its stories' scores, so it is **not comparable**
  with today's number; the admin page must label the two apart.
- **One bad text now reaches many people.** That is the main new risk. Mitigations: grounding as above, a judge
  floor for shared text, and an admin action that rejects a row so no later episode uses it. Files already published
  are not changed by it.
- **If the shared path fails** for a story, it is skipped. If it fails as a whole, guests get a missed episode
  and an alarm. It never falls back silently to personal writing, which could cost ten times the cap.
  The primary does not use this path, so EI-11 holds.

## Caps
Shared writing and voicing belong to the day, not to whoever came first. They get their own cap,
`SHARED_STORIES_DAILY_CENTS`, checked before every call (EI-9) and counted in the global cap. The per-listener cap then
covers only the open and sign-off. If it is
unset while the feature is on, the run logs it, raises the alarm and leaves the shared path off: no shared call is made without a
cap, guests miss that morning, and the primary's episode is built as usual (EI-11).

## Deletion and retention
- Deleting an account removes its episodes and `segments` as now. `shared_segments` rows hold no personal data and
  stay. The existing rule already keeps a clip while any other segment uses it.
- Prune `shared_segments` after 7 days, like the voice cache. `segments` holds its own copy of the text, and
  `shared_segment_id` becomes null.
- The privacy page says how long recorded clips are kept. It needs one check against this before rollout, and any
  change to it is Peter's.

## Cost and run time
**Every figure in these tables is an estimate.** No day with two listeners has been measured (README, "Measured cost
and run time"). Measured inputs: 114,676 tokens, 6,191 voiced characters and 19.9 cents for a median one-listener
run; 79 s of per-listener stages (script 25, voice 29, publish 22); 661 s of shared stages. Rates are the ones the
spend guard uses in production: 100 cents per million tokens, 1.5 cents per thousand characters. The guard's token rate is one flat
figure for every model, so a real bill will differ.

Assumptions (all guesses except the arithmetic):
- Of 114,676 tokens, about 15,000 are script and judge, so shared stages cost about 10 cents a day and a listener
  about 10.8 today (1.5 tokens, 9.3 voice).
- 6.5 stories an episode. Different stories aired across all listeners in a day: 25, 40, 50 and 70 at 10, 50, 100 and 500.
- A shared story costs 1.7 cents (880 characters and about 4,000 tokens). An open and sign-off cost 0.95 cents.
- A shared story takes 10 s, and two are written at once. Per-listener work falls to 32 s, 22 of it publish, and two
  listeners run at once. Shared minutes = (661 + stories x 10 / 2 + listeners x 32 / 2) / 60. Writing shared stories one at a
  time gives 18, 31, 46 and 156 minutes instead.
- Set versions are priced as if every story were needed in every version, up to the number of story slots.

**Cents a day**

| Listeners | Today | A. Selection only | B. Two versions | B. Three versions |
|---|---|---|---|---|
| 10 | 118 | 62 | 104 | 130 |
| 50 | 550 | 126 | 194 | 262 |
| 100 | 1,090 | 190 | 275 | 360 |
| 500 | 5,410 | 604 | 723 | 842 |

Keeping the primary on personal writing adds about 10 cents a day to columns A and B.

**Minutes from the start until the last episode is ready** (the window is 60)

| Listeners | Today | Shared |
|---|---|---|
| 10 | 18 | 16 |
| 50 | 44 | 28 |
| 100 | 77 | 42 |
| 500 | 340 | 150 |

What the tables say:
- Money: worth little at 10 listeners, about four to six times cheaper at 50 to 100, about nine times at 500.
- Time: sharing alone does not get 500 listeners out by 06:00. Joining and levelling each file becomes the slow part.
  Levelling each clip once, then joining without re-encoding, is the next step, and delivery by time zone spreads the rest.
- Today's $3.00 global cap would stop at about 27 listeners as things are, and at about 200 with A. Sign-ups are capped at 6 on the box.
- Disk (estimate): an episode of about 7 minutes at 128 kbps is about 6.7 MB (the README measured 5.8), and the feed keeps
  50. That is 3.4, 17, 34 and 168 GB of episode files at 10, 50, 100 and 500 listeners, with or without sharing. Segment files
  and the voice cache, each kept about 7 days, add roughly 0.1 GB a listener today; sharing would shrink the cache part. The box's free disk was not checked.

**If the guesses are wrong:** with twice as many different stories, A costs 104, 194, 275 and 723 cents. It still wins
from 10 listeners up, by less at the low end.

## Rollout
`SHARED_STORIES` unset means off, and the morning run is what it is today (EI-11). Proposed order:
1. **Measure.** A second listener on the box for at least three mornings. This replaces the biggest guess (the
   shared and per-listener split) and shows how many stories overlap.
2. **Build it off:** table, public view, writer, grounding, caps, isolation tests, all on fake providers.
3. **One test listener:** `SHARED_STORIES=test` applies it only to listeners named in a setting. Peter listens for a week.
4. **All guests:** `SHARED_STORIES=guests`. The primary is never included by this setting.
5. **Then** faster joining, and set versions if anyone asks.

Turning it off returns guests to personal writing the next morning. Published episodes do not change.

## Questions only Peter can answer
1. Should guests hear shared stories at all, or is a script written for one person the point of the product?
2. Selection only, or set versions from the start? What should happen to style notes guests have already saved?
3. Does your own episode stay fully personal? (This plan assumes yes.)
4. At how many listeners is this worth building? The estimates suggest between 10 and 50, not before.
5. What daily cap for shared stories, and what global cap at that size?
6. Can the site still say "made for you"? The stories and order would be; the words would not.
7. A story that changes after some people have heard it: rewrite for later time zones, or keep one version a day?
8. May a second listener run on the box for three mornings, so the split can be measured?

## If approved, `docs/DESIGN.md` would need
§4 (the open), Stage 5 (one script call per episode), §6 (data model: the new table and column), Stage 6, §13 (cost), §18.7 and §18.8 (limits, fitting every listener before
06:00), §18.10 (email-in scoping) and §18.13 (privacy). Peter's to change.

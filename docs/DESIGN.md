# Earbrief — Design Document

**Status:** Draft v0.2
**Last updated:** 2026-09-20
**Author:** Peter

---

## 1. Summary

A personal, automatically generated podcast. Every morning a scheduled job reads a curated set of credible news sources, selects the stories most relevant to me, writes a script, converts it to audio, and publishes it to a private RSS feed I subscribe to in a normal podcast app.

The system learns what I want to hear from two signals: what I actually listen to versus skip (measured from HTTP range requests against chapter offsets), and preferences I type in plain English.

**Why it's worth building:** it is a real production pipeline with scheduling, cost control, a recommendation loop, and the hard problem of evaluating non-deterministic output — but the user is me, so scope stays small and the demo is a link someone can subscribe to.

---

## 2. Goals and non-goals

### Goals

| # | Goal | How it's measured |
|---|------|-------------------|
| G1 | A 5–8 minute episode published by 6:00am local, every day | Publish success rate ≥ 99% over 30 days |
| G2 | Content I actually want | Segment completion rate ≥ 70% after v1 |
| G3 | Every factual claim traces to a source | Grounding validation pass rate ≥ 95%, zero unsourced entities in published scripts |
| G4 | Credible sources only | 100% of items come from the allowlist; no story runs on a single low-trust source |
| G5 | Cheap and unattended | < $10/month all-in, no manual steps on a normal day |
| G6 | Improves over time | Exploration-graduation rate > 0; offline replay shows ranking beats a recency baseline |

### Non-goals

- Multi-tenant scale. The data model allows a second listener, but nothing is optimized for it.
- A mobile app. Podcast apps are the client.
- Breaking news. This is a 24-hour recap, published once daily.
- Hosting or reproducing full article text. We summarize and link.

---

## 3. Source policy

**Sources are an explicit allowlist.** Nothing enters the system unless it was added by hand with a trust score. No aggregators, no social platforms, no user-generated content.

### Source classes

| Class | Examples | Default trust |
|-------|----------|---------------|
| Wire service | AP, Reuters | 0.95 |
| Established outlet | Major national papers and broadcasters, specialist trade press | 0.80 |
| Primary source | Official league feeds, club sites, company engineering blogs, government data releases, regulator filings | 0.90 |
| Named reporter | An individual reporter's own site or newsletter, where they are the primary source | 0.70 |
| Paid newsletter | Subscribed newsletters routed to the email-in address | 0.70 |

Trust scores are hand-set, reviewable, and adjustable. They feed the ranking function and the single-source rule below.

### Credibility rules (enforced in code, not left to the model)

1. **Allowlist only.** `sources.enabled = true` and a known `kind`. No discovery of new sources at runtime.
2. **Corroboration.** Each clustered story carries `independent_source_count`. This is a ranking input, replacing the popularity signal an aggregator would have given.
3. **Single-source rule.** A story reported by exactly one source with `trust_score < 0.85` is **not eligible** for an episode. Above that threshold it may run, but the segment must attribute it explicitly ("Reuters is reporting...") rather than state it as fact.
4. **Claim typing.** Every item is classified as `reported_fact | analysis | opinion | speculation | not_news`. `not_news` marks a quiz, puzzle, listicle or "guess the ..." item. Episode policy: at most one `analysis` segment, zero `speculation`, zero `not_news`. Attribution language in the script is driven by this field.
5. **No laundering.** If two allowlisted outlets both cite the same original report, they count as **one** independent source. The normalize step extracts `cites_source` when an article credits another outlet, and clustering collapses them.

### Trade-off being accepted

We are slightly later on breaking stories and lose the "what are people talking about" signal. For a daily morning brief summarizing the past 24 hours, neither matters. Corroboration count is a better proxy for importance anyway, and it is far harder to game.

---

## 4. Product behavior

### Episode structure

```
[00:00] Open              ~15s   date, what's coming
[00:15] Segment 1         45–90s  highest-ranked story
[01:20] Segment 2         45–90s
  ...
[06:10] Segment 6         45–90s  (one slot is an exploration pick)
[07:05] Sign-off          ~10s
```

- Each segment is a **separate audio file**, concatenated at publish time with a short silence bed.
- ID3 chapter markers at known offsets, one per segment.
- Episode notes list source links per segment, plus a feedback link.

**Why separate files per segment:** exact per-segment listening data, per-segment TTS caching, and the ability to regenerate one segment without redoing the episode. This single decision is what makes the learning loop possible.

---

## 5. Architecture

```
  SOURCES (allowlist)        PIPELINE  (cron, 05:00 local)            DELIVERY
 ┌────────────────────┐   ┌────────────────────────────────┐   ┌──────────────────┐
 │ RSS (wires,        │   │ 1 Ingest      → raw_items      │   │ GET /feed.xml    │
 │     outlets)       │──►│ 2 Normalize   → items      (AI)│──►│   ?t=<token>     │
 │ Official/primary   │   │ 3 Cluster     → stories        │   │                  │
 │     feeds & APIs   │   │ 4 Rank        → selection      │   │ GET /audio/{id}  │
 │ Email-in           │   │ 5 Script      → segments   (AI)│   │   (range-served, │
 │     (newsletters)  │   │ 6 TTS         → audio          │   │    logged)       │
 └────────────────────┘   │ 7 Publish     → episode + RSS  │   └────────┬─────────┘
                          └────────────────────────────────┘            │
                                        ▲                               ▼
                          ┌─────────────┴──────────────┐         Podcast app
                          │  LEARNING                  │               │
                          │  profile, preferences,     │◄──────────────┘
                          │  listen_events, bandit     │  range requests, feedback
                          └────────────────────────────┘
```

### Deployable components

| Component | Responsibility | Runtime |
|-----------|----------------|---------|
| `worker` | The 7-stage pipeline; nightly profile update | Scheduled container (Railway cron / GH Actions) |
| `web` | RSS feed, range-served audio + tracking, feedback page, admin | Always-on container (FastAPI) |
| `db` | Postgres + pgvector | Managed (Supabase / Neon) |
| `storage` | Segment and episode audio | Cloudflare R2 (S3-compatible) |

### 5.1 Platform and surfaces

**There is no app to build for listening.** The product is a private RSS feed; the client is whatever podcast app I already use (Apple Podcasts, Overcast, Pocket Casts). That is the whole point of choosing podcast as the medium — playback, offline download, car integration, lock-screen controls and chapter navigation all come free, and the range-request tracking works because the client is a dumb HTTP consumer.

What actually gets built:

| Surface | What it is | Who uses it | Notes |
|---|---|---|---|
| **RSS feed** | `GET /feed.xml?t=<token>` | My podcast app | The delivery mechanism. No UI. |
| **Audio endpoint** | `GET /audio/{id}.mp3` | My podcast app | Range-served through our service so listening can be observed |
| **Companion web app** | ~4 pages, mobile-friendly | Me | Setup conversation, preference rules, per-segment feedback, source management |
| **Metrics dashboard** | One page | Me | Completion rates, costs, pipeline health, bandit arm state |
| **Public demo page** | One static page | Interviewers, friends | Sample episode with an inline player, architecture diagram, "how it works" |
| **Worker** | Headless container on a schedule | Nobody | The pipeline |

**Stack for the web surfaces:** server-rendered pages from the same FastAPI service (Jinja + a little HTMX) — no separate frontend build, no SPA. These pages are low-traffic and single-user; a React app would be more machinery than the job needs. The public demo page is static HTML served from the same origin.

**Explicitly not building:** a native mobile app, a login system (token in the URL is sufficient for one listener), or a web player for daily listening. If multi-listener ever happens (v3), the companion app grows a real auth flow and the demo page becomes the signup surface.

---

## 6. Data model

```sql
-- ── Sources & raw capture ────────────────────────────────────────────────
CREATE TABLE sources (
  id            bigserial PRIMARY KEY,
  name          text NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('rss','api','email','sitemap')),
  class         text NOT NULL CHECK (class IN ('wire','outlet','primary','reporter','newsletter')),
  url           text,
  trust_score   numeric(3,2) NOT NULL CHECK (trust_score BETWEEN 0 AND 1),
  topics        text[] DEFAULT '{}',      -- hint for cold start
  enabled       boolean NOT NULL DEFAULT true,
  etag          text,
  last_modified text,
  last_ok_at    timestamptz,
  fail_count    int NOT NULL DEFAULT 0
);

CREATE TABLE raw_items (                   -- immutable; the replay substrate
  id           bigserial PRIMARY KEY,
  source_id    bigint NOT NULL REFERENCES sources(id),
  external_id  text NOT NULL,              -- guid / url hash
  url          text NOT NULL,
  raw_title    text NOT NULL,
  raw_body     text,
  author       text,
  published_at timestamptz,
  fetched_at   timestamptz NOT NULL DEFAULT now(),
  content_hash text NOT NULL,
  UNIQUE (source_id, external_id)
);

-- ── Normalized & clustered ───────────────────────────────────────────────
CREATE TABLE items (
  id           bigserial PRIMARY KEY,
  raw_item_id  bigint NOT NULL UNIQUE REFERENCES raw_items(id),
  title        text NOT NULL,
  summary      text NOT NULL,              -- 2 sentences, model-written
  topics       text[] NOT NULL,
  entities     jsonb NOT NULL,             -- [{name, type}]
  event_type   text NOT NULL,
  claim_type   text NOT NULL CHECK (claim_type IN
                 ('reported_fact','analysis','opinion','speculation','not_news')),
  cites_source text,                       -- outlet credited as the original
  importance   int NOT NULL CHECK (importance BETWEEN 1 AND 5),
  embedding    vector(1536) NOT NULL,
  model_version text NOT NULL
);

CREATE TABLE stories (
  id                       bigserial PRIMARY KEY,
  canonical_item_id        bigint NOT NULL REFERENCES items(id),
  first_seen_at            timestamptz NOT NULL,
  last_seen_at             timestamptz NOT NULL,
  independent_source_count int NOT NULL DEFAULT 1,
  max_trust                numeric(3,2) NOT NULL,
  embedding                vector(1536) NOT NULL,
  parent_story_id          bigint REFERENCES stories(id)  -- developing storyline
);

CREATE TABLE story_items (
  story_id bigint REFERENCES stories(id),
  item_id  bigint REFERENCES items(id),
  PRIMARY KEY (story_id, item_id)
);

-- ── Episodes ─────────────────────────────────────────────────────────────
CREATE TABLE episodes (
  id            bigserial PRIMARY KEY,
  listener_id   bigint NOT NULL DEFAULT 1,
  episode_date  date NOT NULL,
  status        text NOT NULL,             -- pending|scripted|rendered|published|failed
  audio_url     text,
  duration_ms   int,
  cost_cents    int,
  published_at  timestamptz,
  UNIQUE (listener_id, episode_date)
);

CREATE TABLE segments (
  id               bigserial PRIMARY KEY,
  episode_id       bigint NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
  story_id         bigint NOT NULL REFERENCES stories(id),
  position         int NOT NULL,
  script_text      text NOT NULL,
  audio_url        text,
  start_ms         int,
  end_ms           int,
  was_exploration  boolean NOT NULL DEFAULT false,
  predicted_score  numeric,
  UNIQUE (episode_id, position)
);

-- ── Learning ─────────────────────────────────────────────────────────────
CREATE TABLE listen_events (
  id            bigserial PRIMARY KEY,
  segment_id    bigint REFERENCES segments(id),
  episode_id    bigint NOT NULL REFERENCES episodes(id),
  event         text NOT NULL,             -- start|progress|complete|skip
  position_ms   int,
  ua_hash       text,
  ip_hash       text,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE preferences (
  id           bigserial PRIMARY KEY,
  listener_id  bigint NOT NULL DEFAULT 1,
  text_raw     text NOT NULL,              -- what I typed, verbatim
  parsed_rules jsonb NOT NULL,             -- inspectable, editable
  active       boolean NOT NULL DEFAULT true,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE profile (
  listener_id   bigint PRIMARY KEY DEFAULT 1,
  embedding     vector(1536),
  topic_weights jsonb NOT NULL DEFAULT '{}',
  length_budget_s int NOT NULL DEFAULT 70,
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE bandit_arms (
  topic       text PRIMARY KEY,
  alpha       numeric NOT NULL DEFAULT 1,  -- Beta posterior
  beta        numeric NOT NULL DEFAULT 1,
  trials      int NOT NULL DEFAULT 0,
  updated_at  timestamptz NOT NULL DEFAULT now()
);
```

**Design notes**

- `raw_items` is append-only. Everything downstream is derivable, which is what makes offline replay possible.
- `content_hash` is the cache key for the normalize step — a re-run costs nothing.
- `listener_id` defaults to 1 everywhere. Multi-listener is a later migration, not a rewrite.
- Vector indexes: `ivfflat` on `items.embedding` and `stories.embedding`, cosine ops.

---

## 7. Pipeline stages

### Stage 1 — Ingest (~30s)

Fetch every enabled source concurrently (bounded pool, ~10). Send `If-None-Match` / `If-Modified-Since`; a 304 costs nothing. Parse to `raw_items` with `ON CONFLICT DO NOTHING`.

- Per-source timeout 10s, 2 retries with backoff.
- On failure, increment `fail_count`; at 5 consecutive failures auto-disable the source and notify.
- Email-in: newsletters forwarded to a dedicated address, parsed by a webhook (Postmark / Cloudflare Email Workers) into `raw_items` under an `email` source.
- **Never fetch beyond the feed content** — no full-article scraping. If a feed gives only a headline, that item's summary quality is lower; that is reflected in ranking, not compensated for by scraping.

### Stage 2 — Normalize (AI; ~150 items → ~15 calls)

Batch 10 items per call to a small, cheap model with structured output:

```json
{
  "items": [{
    "raw_item_id": 12345,
    "title": "clean headline, no clickbait punctuation",
    "summary": "two sentences, factual, no adjectives of judgement",
    "topics": ["premier_league", "transfers"],
    "entities": [{"name": "Arsenal", "type": "org"}],
    "event_type": "signing",
    "claim_type": "reported_fact",
    "cites_source": "The Athletic",
    "importance": 3
  }]
}
```

Rules enforced outside the model:
- Response validated against a JSON schema; invalid entries are dropped, not retried indefinitely (max 1 retry).
- `claim_type` and `cites_source` drive the credibility rules from §3 — this is why they are extracted here rather than inferred later.
- Results cached by `content_hash` + `model_version`.

Then embed each item's `title + summary` (one batched embeddings call).

### Stage 3 — Cluster

Within a rolling 48-hour window:

1. Greedy agglomerative clustering on cosine similarity, threshold ~0.82 (tune on real data).
2. Collapse citation chains: items sharing a `cites_source` and an entity set count as one independent source.
3. `independent_source_count` = distinct **originating** outlets in the cluster.
4. Canonical item = highest `trust_score`, tie-broken by longest `summary`.
5. Link to `parent_story_id` when the cluster is similar to a story from the past 7 days — this is how "developing story" continuity works.

### Stage 4 — Rank & select

**Eligibility filter first** (hard rules, no scoring):

```
eligible = story.claim_type not in ('speculation', 'not_news')
       AND NOT (independent_source_count == 1 AND max_trust < 0.85)
       AND story_id NOT IN (last 7 days of segments)   -- unless parent-story update
```

**Score:**

```
score = 0.30 · cosine(story.embedding, profile.embedding)
      + 0.20 · normalized(importance)
      + 0.15 · recency_decay(published_at, half_life=12h)
      + 0.15 · max_trust
      + 0.10 · log1p(independent_source_count) / log(5)
      + 0.10 · follow_up_bonus          -- parent story I completed before
      +        preference_adjustments   -- from parsed_rules, additive/multiplicative
```

**Select** with maximal marginal relevance to avoid five angles on one story:

```
pick = argmax over eligible [ λ·score − (1−λ)·max_similarity_to_already_picked ],  λ ≈ 0.7
```

Fill slots until the estimated read time reaches the target. Then **replace one slot** (position 4 or 5, never first or last) with an **exploration pick**: sample a topic arm via Thompson sampling from `bandit_arms`, take the best eligible story in that topic, mark `was_exploration = true`.

Episode policy enforced at selection: ≤ 1 `analysis` segment, ≥ 3 distinct topics.

### Stage 5 — Script (AI; 1–2 calls)

Input payload per selected story: title, summary, entities, claim_type, source names, trust, `independent_source_count`, and whether it is a follow-up.

Prompt carries: voice guide, `length_budget_s` from the profile, active preference rules, the previous episode's story IDs and topics, and attribution requirements derived from `claim_type`.

Structured output:

```json
{
  "open": "...",
  "segments": [{"story_id": 88, "text": "...", "est_seconds": 72}],
  "signoff": "..."
}
```

**Grounding validation (deterministic, runs after generation):**

1. Extract every named entity and every number from each segment's text.
2. Assert each appears in that segment's story payload (numbers exact-match; entities fuzzy-match against `entities`).
3. Assert single-low-trust-source segments contain an attribution phrase naming the source.
4. Assert `est_seconds` within ±25% of budget.

**Automated judge (AI, 1 call):** scores the draft 1–5 on voice consistency, transitions, repetition against yesterday, and grounding. One regeneration allowed on failure; after that, drop the offending segment and publish shorter.

### Stage 6 — TTS (1 call per segment)

- Cache key: `sha256(segment_text + voice_id + settings + model)`.
- Store each segment as `segments/{episode_id}/{position}.mp3`.
- Measure real durations with `ffprobe`; compute `start_ms` / `end_ms` including the silence bed.
- Failure on one segment → drop that segment, renumber, continue.

### Stage 7 — Publish

1. Concatenate with `ffmpeg` (0.6s silence between segments), normalize loudness (EBU R128, −16 LUFS for spoken word).
2. Write ID3v2 chapter frames (`CTOC`/`CHAP`) at the measured offsets.
3. Upload to R2; set a long cache TTL.
4. Insert/update `episodes`, set `status = published`, record `cost_cents`.
5. Regenerate `feed.xml` (last 50 episodes).

**Runtime budget:** < 5 minutes end to end. Alert if not published by 06:00.

---

## 8. Delivery

### RSS feed

`GET /feed.xml?t=<token>` — RSS 2.0 with the iTunes namespace and `podcast:chapters`.

```xml
<item>
  <title>Friday, 20 September</title>
  <description><![CDATA[
    1. Arsenal complete midfield signing — <a href="...">Reuters</a>, <a href="...">BBC</a>
    2. ...
    <a href="https://.../feedback?e=412">Tell it what to change</a>
  ]]></description>
  <enclosure url="https://.../audio/412.mp3?s=<sig>" length="5312000" type="audio/mpeg"/>
  <itunes:duration>428</itunes:duration>
  <podcast:chapters url="https://.../chapters/412.json" type="application/json+chapters"/>
</item>
```

Token is a random 32-byte secret, rotatable. Audio URLs carry an independent long-lived signature.

### Range-served audio + tracking

The web service proxies the object store so it can observe requests:

```
GET /audio/412.mp3   Range: bytes=1048576-2097151
```

1. Look up `episodes.duration_ms` and each segment's byte offsets (byte ≈ offset via CBR encoding — **encode CBR specifically so byte offsets map linearly to time**).
2. Convert the requested range to a time range.
3. Write a `listen_events` row.
4. Stream the bytes from R2.

**Deriving events from raw ranges** (nightly job, `sessionize.py`):

- Group requests by `(episode_id, ip_hash, ua_hash)` within a 3-hour window.
- Order by request time; map each to segment positions.
- `complete` — the session requested bytes through ≥ 95% of the segment.
- `skip` — the session jumped from < 60% of segment *n* to the start of segment *n+1* within a short wall-clock gap.
- `start` — any bytes in the segment.
- Discard sessions whose request pattern is a straight sequential prefetch of the whole file with no gaps (that is a download, not a listen).

**Known caveat:** some apps pre-download whole episodes. The prefetch heuristic above filters most of it; a small number of sessions will be ambiguous and are dropped rather than guessed. Document this honestly — it is a good interview conversation about noisy signals.

### Feedback page

`GET /feedback?e=<episode_id>` — a textarea, plus thumbs up/down per segment. Free text goes to `preferences.text_raw`; an AI step parses it into `parsed_rules` which are shown back for confirmation and can be toggled off individually.

---

## 9. Learning loop

### 9.0 Cold start — the first run

On day one there is no listening data: `profile.embedding` is null and `topic_weights` is empty. The system must produce a good episode anyway, and must start gathering signal immediately.

**1. A one-time setup conversation.** Rather than a checkbox form, the companion app asks two open questions: what I want to hear most mornings, and what I specifically don't want. My free-text answer goes through the **same preference-parsing step used for ongoing feedback** — one code path, not two — producing `parsed_rules` plus a list of interest statements.

**2. Seed the profile vector from those statements.**

```python
interest_statements = [
    "tactical analysis of Premier League matches, not transfer rumors",
    "MLB roster moves and front-office decision-making",
    "AI infrastructure and developer tooling",
]
profile.embedding = normalize(mean(embed(s) for s in interest_statements))
profile.seed_weight = 1.0        # decays to 0 over ~14 days of real data
```

Statements are stored as natural-language phrases, not keywords — embeddings capture far more from "tactical analysis, not transfer rumors" than from `soccer`. The similarity term in the ranking function then works identically on day 1 and day 100; only the vector's provenance differs. Once listening data arrives, the profile becomes a blend:

```
profile.embedding = normalize( seed_weight · seed_vec + (1 − seed_weight) · learned_vec )
seed_weight = max(0, 1 − completed_segment_count / 60)
```

**3. Source choice is itself a topic signal.** `sources.topics` is populated when a source is added, and those hints contribute to the initial `topic_weights` before any episode exists.

**4. Optional bootstrap imports.** Both are one-off, both improve week one:
- **OPML export from my podcast app** — existing subscriptions are a direct statement of interest. Embed show titles and descriptions, fold into the seed.
- **Forwarded newsletters** — the email-in source already exists; whatever I forward on day one is signal.

**5. Informed bandit priors** instead of a flat `Beta(1,1)` on every arm:

| Arm | Prior | Effect |
|---|---|---|
| Stated interest | `Beta(3, 1)` | Sampled often, assumed good |
| Adjacent to a stated interest | `Beta(1, 1)` | Neutral — genuine discovery |
| Explicitly excluded | disabled | Never sampled |
| Everything else | `Beta(1, 3)` | Rarely sampled |

**6. Front-load exploration.** 3 exploration slots per episode on days 1–3, 2 on days 4–7, decaying to the steady-state 1 by day 14. The first week's job is to collect signal, not to be perfect — an episode that is slightly too broad teaches more than a narrow one that happens to be right, because **skips are the fastest teacher**.

**7. Graceful degradation with no profile at all.** If setup was skipped or the profile job failed, renormalize the ranking weights so the 0.30 similarity term redistributes proportionally across importance, trust, recency and corroboration. The output is then a competent general news brief rather than a broken episode. This path is also the fallback whenever the profile is unavailable, so it is exercised, not theoretical.

**Expected state after one week:** ~40–50 segment outcomes — enough for topic weights to beat the seed and for the first bandit arms to move measurably. That crossover is worth charting on the metrics page; it is the clearest evidence the learning loop works.

### Signal strength

| Signal | Source | Weight |
|---|---|---|
| Typed preference | Feedback page | Highest — becomes a rule, not a weight |
| Segment skipped | Derived from ranges | Strong negative |
| Segment completed | Derived from ranges | Strong positive |
| Segment started only | Derived from ranges | Weak positive |
| Episode downloaded | Enclosure fetch | Ignored (apps auto-download) |

### Nightly profile update

```
completed = embeddings of segments completed in last 60d, time-decayed (half-life 21d)
skipped   = embeddings of segments skipped   in last 60d, same decay
profile.embedding = normalize( mean(completed) − 0.5 · mean(skipped) )

topic_weights[t] = smoothed completion rate for topic t   (Beta(1,1) prior)
length_budget_s  = median duration at which drop-off exceeds 50%, clamped [45, 95]
```

Topic weights are stored as plain readable JSON so the profile can be inspected — "tactical_analysis: 0.81, transfer_rumors: 0.12" — and hand-corrected.

### Preferences as rules

Typed text → structured rules, stored alongside the original wording:

```json
{"scope": {"topic": "transfer_rumors"}, "action": "multiply_score", "factor": 0.3}
{"scope": {"claim_type": "opinion"}, "action": "exclude"}
{"scope": {"entity": "Arsenal"}, "action": "add_score", "value": 0.15}
{"scope": {"global": true}, "action": "style", "note": "explain the why, skip the score"}
```

`style` rules are injected into the script prompt; the rest apply at selection. Rules are inspectable, individually deactivatable, and never silently overwritten by the learned profile.

### Exploration (bandit)

- One slot per episode in steady state (front-loaded per 9.0), arm = topic. Slots sit at story position 4 up to the one before last, so a six-story episode has room for two.
- Thompson sampling over `Beta(alpha, beta)` per arm.
- Reward = a thumb on an exploration segment: up (1) or down (0); `alpha`/`beta` updated nightly. *As built (EAR-25, EAR-B1):* podcast apps fetch the whole episode, so completes and skips are invisible to the server; an unrated segment is no trial, not a failure.
- **Graduation:** when an arm's posterior mean exceeds the median of profile topics over ≥ 8 trials, add it to `topic_weights` and it becomes eligible for normal slots. *As built:* recorded as `bandit_arms.graduated_at`, after which the arm is never explored again.
- Prevents the feed collapsing into three topics — the classic failure of naive recommendation loops.

---

## 10. Evaluation

### Live metrics (per episode, dashboarded)

`completion_rate`, `skip_rate_by_position`, `mean_listen_through`, `exploration_completion_rate` vs baseline, `grounding_pass_rate`, `judge_score`, `cost_cents`, `runtime_s`, `publish_on_time`.

*As built (EAR-B6):* podcast apps fetch whole episodes (EAR-25), so completion, skips and listen-through are invisible to the server. `/admin/metrics` charts the last 30 days from what it does see: devices that fetched each episode, rating rate (rated story segments / story segments), thumbs-up share by story position, exploration versus baseline thumbs-up share, grounding pass rate, cost against the daily cap, on-time publishing (by 06:00 America/New_York), and the seed fading into the learned profile. Runtime and per-stage timings come from `pipeline_runs`, one row per run (section 11).

### Offline replay — the important one

Because `raw_items` is immutable, any past day can be re-ranked with new weights and compared to what I actually listened to.

```
python -m eval.replay --from 2026-08-01 --to 2026-09-15 \
                      --weights configs/candidate.yaml
```

Reports: nDCG against observed completions, overlap with the shipped selection, and topic diversity. Baselines to beat: pure recency, pure importance, random-from-eligible.

### Script regression tests

A frozen set of past story payloads. Generate scripts and assert structural properties rather than exact wording —

- every entity and number is grounded
- length within budget
- required attribution present for single-source stories
- no `speculation` content
- judge score ≥ 3.5

This is how you test a non-deterministic component; assertions are on invariants, not strings. The live run is a local check, made before a prompt or model change; CI makes no paid model calls and instead replays recorded live replies through validation, grounding and the judge's parsing, at no cost (EAR-B5).

---

## 11. Reliability and operations

| Concern | Approach |
|---|---|
| Rerun safety | Idempotent by `(listener_id, episode_date)`; stage outputs checkpointed so a TTS failure doesn't redo ingest |
| Partial data | < 5 eligible stories → shorter episode, never a failed run |
| Dead source | 5 consecutive failures → auto-disable + notify |
| Model outage | Retry with backoff, then fall back to the secondary provider; if scripting fails entirely, publish nothing and alert (no garbage episodes) |
| Cost runaway | Daily spend cap checked before each paid stage; exceeded → halt and alert |
| Missed publish | Push notification if `status != published` by 06:00 |
| Observability | Structured logs per stage with `episode_date` correlation; one row per run in a `pipeline_runs` table with per-stage timings and token counts |

---

## 12. Security and privacy

- Feed token and audio signatures are the only access control — treat the feed URL as a secret, support rotation (old token valid 7 days).
- Hash IP and user agent in `listen_events` with a per-install salt; never store raw IPs.
- API keys in the platform secret store, never in the repo; separate keys for dev and prod with independent spend caps.
- Admin endpoints behind a separate token.
- Feed served over HTTPS only; audio URLs expire only on rotation.

---

## 13. Cost model (per day)

| Item | Volume | Notes |
|---|---|---|
| Normalize | ~150 items / ~15 calls, small model | Dominated by input tokens; cached on re-run |
| Embeddings | ~150 items | Negligible |
| Script | 1–2 calls, larger model | Small output, quality matters here |
| Judge | 1 call, small model | Negligible |
| TTS | ~7 min of audio | **Largest line item** — cache by text hash |
| Hosting | 1 small always-on service + cron | Free tier or a few dollars |
| Storage/egress | ~5MB/day + one listener | Negligible on R2 |

Target: under $10/month. The spend cap enforces it.

---

## 14. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.12 | Best ecosystem for feeds, audio, ML glue |
| Web | FastAPI + uvicorn | Async, streams range responses cleanly |
| DB | Postgres 16 + pgvector (Supabase/Neon) | One store for relational + vector |
| Queue/schedule | Railway cron (or GitHub Actions) | No infra to run |
| Storage | Cloudflare R2 | S3 API, no egress fees |
| Audio | ffmpeg / ffprobe, mutagen for ID3 chapters | Standard |
| LLM | Small model for normalize/judge, larger for script | Cost/quality split |
| TTS | ElevenLabs (quality) or OpenAI (cost) | Behind an interface so it's swappable |
| Deploy | Docker, two services from one image | Simple |

Provider-specific code lives behind `LLMClient` and `TTSClient` interfaces so a swap is a config change — also makes the regression tests runnable against a cheap model.

---

## 15. Milestones

### v0 — "I'm listening to it" (one weekend)

- 10 hand-picked RSS sources
- No ranking: top N by `importance`, deduplicated by title similarity
- Single script call, no judge
- TTS, one file per episode (not yet per segment)
- RSS feed with a token; subscribed in a real podcast app

**Done when:** I have listened to three consecutive daily episodes.

### v1 — "It learns" (2–3 weekends)

- Per-segment audio, chapters, range-served tracking, sessionization
- Clustering with `independent_source_count`, credibility rules from §3
- Ranking function + MMR selection
- Profile update job; feedback page; preference parsing
- Grounding validation

**Done when:** completion rate is measurable and the profile visibly reflects real listening.

### v2 — "It's a real system" (2–3 weekends)

- Thompson-sampling exploration with graduation
- Adaptive `length_budget_s`
- Offline replay harness + baselines
- Automated judge, script regression tests (live locally, replayed in CI)
- Metrics dashboard, spend cap, alerting

**Done when:** replay shows the ranking beating recency and importance baselines.

### v3 — optional

- Second listener (proves the `listener_id` design)
- Web player with per-segment thumbs up/down
- Cross-link to the highlight-feed project ("two clips worth watching, linked in the notes")

---

## 16. Open questions

1. **Byte-offset precision.** CBR encoding makes byte→time linear, at some file-size cost. Is VBR + a byte/time index table worth it instead?
2. **Clustering threshold.** 0.82 is a guess; tune on two weeks of real data before trusting `independent_source_count`.
3. **Prefetch filtering.** How much of the listening data does a "download whole file" pattern actually destroy? Measure before building anything sophisticated.
4. **Trust score maintenance.** Hand-set scores drift. Worth a quarterly review, or just leave them?
5. **Follow-up fatigue.** A developing story can dominate for days. Does `seen_penalty` handle it, or is an explicit per-storyline cap needed?

---

## 17. Why this is good interview material

- **Extracting behavioral signal from a client you don't control.** The range-request trick is non-obvious and shows systems thinking.
- **Deterministic where it counts.** Ranking, scoring, credibility rules and scheduling are plain code; the model handles unstructured text and language generation. Being able to explain that boundary is the whole point.
- **Testing non-deterministic output.** Grounding validation, an automated judge, and structural regression tests — with pass rates to quote.
- **Avoiding recommendation collapse.** Exploration with measured graduation, and the numbers to show it works.
- **Editorial constraints as engineering.** The single-source rule, citation-chain collapsing and claim typing are product requirements enforced in code, not hoped for from a prompt.

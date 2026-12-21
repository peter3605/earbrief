# v0 listening notes

Three consecutive mornings of the real episode in a real podcast app: the v0
exit criterion in `DESIGN.md` section 15 (EAR-17). Write down anything that
grates while it is fresh. These notes feed the voice guide and the first
typed preference rules.

## Mornings

### 2026-11-30 (Mon)

Built before the profile was seeded (2026-11-30), so the story mix is the
pre-profile ranking.

- **Intro:** unclear what's going on, and you can't tell where the intro
  ends and the first story begins. Wants a clearer intro and an audible
  handoff into the first topic.
- **Transitions:** awkward and incoherent between topics. Before going
  into the details, each segment should name its genre, then its topic
  (e.g. "In sports: the Ravens…").
- **Weak lead story:** the lead segment was on Formula 1. F1 itself is fine
  (keep it in the mix); this story just wasn't interesting or insightful.
  The lead slot should go to a story with something to say, and the
  segment should give the "what it means", not just the result.
- **Story mix, missing:** no NFL at all, on a Monday after Sunday's full
  slate of games. Sunday's NFL results (the Ravens especially) should make
  Monday's episode. ESPN NFL is on the allowlist, so this is selection,
  not a missing source. Check the 11-30 run for why.

  **Likely cause (from the code, not yet confirmed against the run):** the
  single-source rule. `eligibility.py` drops a story with one independent
  source unless its `max_trust` is at least 0.85 (`SINGLE_SOURCE_MIN_TRUST`).
  ESPN NFL is the only NFL outlet on the allowlist, at 0.80, so a game
  story ESPN alone carries can never run. The Ravens' own feed (primary,
  0.90) is the only NFL source that passes alone. The same rule explains
  the F1 lead: `Formula 1` is a primary feed at 0.90, so its stories pass
  on one source. `sources.yaml` already records this gap for the Capitals
  and Wizards (ESPN NHL/NBA, same 0.80). Fix options for the story: a
  second NFL outlet, a results-specific exception for game scores, or
  ESPN at 0.85. To confirm, run eligibility on a production dump of the
  11-30 run. Exclusion reasons aren't stored, so they have to be
  recomputed.

### What changed since 11-30

The intro and transitions were reworked in EAR-43; code now speaks the
section labels ("In sports: ...") and the judge scores them (EAR-B33). The
lead segment was also reworked in EAR-43. For the missing NFL, EAR-38 counts
independence by publisher and added the New York Post and Pro Football Talk,
so a game story can pass with a second outlet. EAR-44 set the clustering
threshold to 0.86.

### 2026-12-13 (Sun)

Listened in a podcast app; nothing further to note.

### 2026-12-14 (Mon)

Listened in a podcast app; nothing further to note.

## Evidence

The server sees fetches, not listening: Apple Podcasts downloads the whole
file, so an auto-download and a real listen log the same way
(`docs/listening-test.md`). The log shows the episodes reached the app;
these notes show they were heard.

Fetch events per episode date and user agent, from the box:

```sql
SELECT e.id, e.episode_date, left(le.ua_hash, 8) AS ua,
       to_char(min(le.created_at) AT TIME ZONE 'America/New_York',
               'MM-DD HH24:MI') AS first_fetch_et,
       count(*) AS fetches
FROM listen_events le JOIN episodes e ON e.id = le.episode_id
WHERE le.event = 'fetch' AND e.listener_id = 1
GROUP BY e.id, e.episode_date, ua
ORDER BY e.episode_date DESC, first_fetch_et;
```

Devices that fetched each episode, from `/admin/metrics`:

| Episode date | Devices |
|---|---|
| 2026-12-12 | 1 |
| 2026-12-13 | 1 |
| 2026-12-14 | 1 |

## Turning notes into changes

- Things you'd tell the producer ("less sports", "skip celebrity news"):
  type them on the feedback page so they become preference rules.
- Voice, pacing and script style: these go into the script prompt and voice
  guide. File each with `/lc:groom`.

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

### YYYY-MM-DD (episode id N)

- Voice:
- Pacing / length:
- Story mix:
- Wording, intros, transitions:
- Anything wrong or ungrounded:

### YYYY-MM-DD (episode id N)

- Voice:
- Pacing / length:
- Story mix:
- Wording, intros, transitions:
- Anything wrong or ungrounded:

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

(paste the result here)

## Turning notes into changes

- Things you'd tell the producer ("less sports", "skip celebrity news"):
  type them on the feedback page so they become preference rules.
- Voice, pacing and script style: these go into the script prompt and voice
  guide. File each with `/lc:groom`.

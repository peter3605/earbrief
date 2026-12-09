# Episode structure: the open, section labels and the lead

Serves EAR-43. Design §4 (episode structure) and §7 stage 5 (script). Decision
`docs/decisions/0003-sections-and-lead.md` explains the choices.

## Sections

Every story belongs to one **section**, chosen by code from a fixed map, never by a model.

- The key is the story's canonical item's **source's first topic** (`sources.topics[1]`, Postgres arrays being 1-based; the
  topics in `config/sources.yaml`). It is a closed set; `normalize`'s free-form item topics are not
  used.
- The map is `config/sections.yaml`: `sections:` maps each source topic, exactly as written in
  `sources.yaml`, to a section name; `default:` is the name for a topic not in the map. Starting
  values:

  | Source topic | Section |
  |---|---|
  | world news | world news |
  | US national politics and policy | politics |
  | Washington DC local news | local news |
  | science and health | science and health |
  | US major-league sports: NFL, NBA, MLB, NHL / soccer / tennis, golf, Formula 1 | sports |
  | AI / big tech business / software engineering and cloud infrastructure | tech |
  | stock market, earnings and macroeconomics | business |
  | default | the news |

- A test fails if any topic used in `config/sources.yaml` is missing from the map, so a new topic
  cannot ship unlabeled by accident.
- The label spoken before a story segment is `In <section>: ` (e.g. `In sports: `). Every story
  segment gets one, including consecutive stories in the same section.

## Where the label goes

- Code prepends the label to each story segment's `script_text` when segments are written
  (`script._write`), **after** grounding, regeneration, reframing and the judge. Grounding and the
  judge never see it, so they cannot reject it, and it does not count toward the word limits.
- The model is told, in the code's rules (not only `voice.md`), that the label is added for it: a
  segment must start with the story's subject, never restate the section ("In sports, ..."), and
  never begin with a label of its own. Each story in the payload carries `section`.
- The open and the sign-off get no label. The local segment (if any) is unchanged.

## The open

The model writes it; code checks it.

- Required, in order: the date spoken the way a person says it (weekday, month name and day, e.g.
  "Tuesday, December first" or "Tuesday, December 1"); the sections coming, in running order, each
  named once; and a last sentence that hands off to the first story by naming its section (e.g.
  "We start in politics.").
- The payload gains `date_spoken` (e.g. `Tuesday, December 1`) and `sections` (the distinct
  sections in running order), so the model need not compute either.
- Check (code, after the reply is read, before grounding): the open contains the month name and day
  number of the episode date, the name of every section in the episode, and its last sentence
  contains the first story's section. Case-insensitive; numbers may be digits or words for the day
  (one through thirty-one, and ordinals first through thirty-first).
- On a failed check, the open is replaced by the code template, never sent back to the model:
  `Good morning. It's {date_spoken}, and this is your briefing. Today: {sections joined "a, b and c"}. We start in {first section}.`
  The fallback is logged (one line naming the episode date and the reason, never the text).
- When the set of airing stories changes and the open is reframed, the same check and fallback
  apply to the reframed open, against the stories that actually air.
- `FALLBACK_OPEN` (used when a reframe fails) becomes this template.
- Every open, as written and voiced, then begins with the AI disclosure (EAR-62,
  `docs/specs/legal-pages.md`); it is added after the check and the judge, so it is not part of either.

## The lead

- The first story position goes to the **lead**: among the non-exploration picks, the story with
  the highest `importance` that has `independent_source_count >= 2`, ties broken by score, then by
  pick order. If no pick has two or more independent sources, the lead is the first pick, as today.
- Only the order changes, never what is picked. The lead moves to position 1; the other
  non-exploration picks keep their relative order; exploration picks keep their positions (never
  first, never last, as today). Applied in `rank` after selection, so the running order sent to the
  model, the segments written and the candidate log all agree.
- If grounding later drops the lead, the backfill rules are unchanged (known limitation: the new
  first story was not written as a lead).
- The code's rules tell the model the first story is the lead: its segment says what happened and
  then, in at least one sentence, why it matters to the listener, using only the payload.

## Not changed

Eligibility, scores, selection, segment word limits, grounding rules, the sign-off.

# 0005: The topic catalog is its own file and table, separate from source topics

Date: 2026-12-02 · Story: EAR-51 · Status: decided by the orchestrator

## Context
DESIGN §18.4 asks for a catalog of 15-25 topics a listener picks from, each backed by at least two
independent outlets (or `beta` with one primary source). Three topic vocabularies already exist:
`sources.topics` (phrases from `config/interests.md`, used only for spoken section labels), item
topics (snake_case labels the model extracts; the bandit keys on them), and the profile's
`topic_weights`. Onboarding (EAR-58) and the account pages (EAR-60) need a stable id to store a
listener's choice. Spec: `docs/specs/topic-catalog.md`.

## Decision
- **A new file, `config/topics.yaml`, lists topics and names their sources.** A topic points at
  sources; sources do not point at topics. Source `topics` phrases stay what they are (section
  labels).
- **Synced into `topics` and `topic_sources` by the existing `sources sync`**, which the morning run
  already calls, so the catalog reaches production at the first morning run after deploy with no new
  step (the deploy itself runs only `alembic upgrade head`). Topics
  missing from the file are disabled, never deleted.
- **Topic keys are snake_case**, matching the bandit's arm pattern, so a later story can seed a
  listener's arms from their chosen keys without a mapping.
- **The validation lives in the loader**, not only in a test, so a bad file is refused at sync as
  well as in CI. Outlets are counted by publisher (decision 0001).
- **DC traffic and weather is a `local` topic**: it comes from `local.py`, not outlets, so it has
  no sources and is exempt from the outlet count.
- **New sources take class-default trust scores** and are enabled; the scores are proposals that
  Peter approves in EAR-52 (flagged in the commit and in `work/BLOCKED.md`).

## Options considered
- A `topics` list on each source pointing at catalog keys: mixes the section vocabulary with the
  catalog's, and a topic's outlet count would have to be recomputed from every source.
- Catalog in DESIGN or code only: onboarding needs rows to reference, and Peter edits YAML today.
- New sources disabled until EAR-52: the story's "Done when" requires enabled outlets, and EAR-58
  needs a working catalog. Peter can disable any of them in `sources.yaml` before or after merging.

## Revisit when
Listener topics start filtering the story pool (today every listener ranks the same shared pool),
or a topic's outlets fall below two because EAR-49 drops a source.

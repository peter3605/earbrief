# 0003: Section labels come from the source's topic; the lead is the most important corroborated pick

Date: 2026-12-01 · Story: EAR-43 · Status: decided by the orchestrator

## Context
Peter's first listening notes (EAR-17, 2026-11-30): an unclear open with no audible handoff,
incoherent transitions, and a lead (Formula 1, single primary source) with nothing to say. EAR-43
asks for section labels from a fixed map, an open naming the date and sections, and a lead that says
why it matters. Spec: `docs/specs/episode-structure.md`.

## Decision
- **Section key: the source's first topic.** `config/sources.yaml` topics are a closed set of about
  eleven values, one per source, written by Peter. Item topics from `normalize` are free-form model
  output (any snake_case), so a "fixed map" over them would be a guess. Cost: a generalist feed's
  sports story is labeled by the feed's topic ("world news"); the sport feeds cover sport.
- **Labels are spoken by code, after grounding and the judge.** The model never writes them, so a
  model cannot choose one and grounding cannot reject one.
- **The open is model-written but code-checked**, with a code template as the fallback, so every
  episode meets the requirement even when the model does not.
- **Lead: highest importance among picks with two or more independent sources**, else the first
  pick. Order only; selection is untouched. This departs from DESIGN §4 ("Segment 1 =
  highest-ranked story"); EAR-45 brings DESIGN in line.

## Why not the alternatives
- Map normalize's item topics by keyword: unbounded input, silent misses.
- Ask the model for a section: the story says not the model's choice.
- Template the whole open: reliable but flat; the template is the fallback instead.
- Re-score so the lead wins selection: changes what airs, not only the order (EI-1 territory).

## Revisit when
The listening notes for later mornings disagree, or items gain a closed topic set.

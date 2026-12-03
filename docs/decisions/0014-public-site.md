# 0014: The public site

Date: 2026-12-03. Story: EAR-61. Spec: `docs/specs/public-site.md`.

## Decision

- **`/` sells, `/how-it-works` explains.** The product page leads with what it is, a sample and why
  it can be trusted, with the waitlist form inline. The architecture write-up moves whole to its own
  indexable page, linked from the header, the page body and the footer, so it is one click from
  anywhere.
- **The pitch rests on trust, and only on what is built.** Each claim must map to a mechanism in the
  code or DESIGN; a claim that is not yet true is left out rather than softened.
- **Public pages stay database-free** (EI-5), so the inline form has no topics boxes; topics are
  picked in onboarding.
- **The Open Graph image is a committed PNG rasterised from a committed SVG** with a tool already on
  the machine, so no image library is added. Its URL needs `PUBLIC_BASE_URL`; unset, the URL tags
  are left out.
- **Lighthouse is not added to the repo.** Tests hold its main inputs (page weight, no external
  requests, `preload="none"`, labels and structure); the score itself is checked on production
  after merge.
- **The sample audio is not changed here.** Recording a new sample after EAR-43 needs a real
  morning run and hand-picking (varied topics, no listicles, one story per source), so it is
  Peter's after-merge step; the page is built around the slot `sample.py` already fills.

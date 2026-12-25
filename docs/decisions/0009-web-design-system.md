# 0009: The web design system

Date: 2026-12-02. Story: EAR-57. Spec: `docs/specs/web-layout.md`.

**Replaced by decision 0030 (2026-12-24)** for colours, type and the web font. The other choices here
(one base template, one stylesheet, no framework, no HTMX, `no-referrer`, how accessibility is
checked, developer detail on admin pages) still hold.

## Decision

- **One base template and one hand-written stylesheet; no CSS framework, no build step, no web
  fonts.** The conventions already rule out a JS build. A CSS framework or a font would be a new
  dependency (Peter's call) and would add bytes to every page for a handful of pages. A system font
  stack reads well on phones and costs nothing.
- **The demo page's palette is the base.** It already has light and dark values that Peter has
  seen in production. EAR-57 adds danger and ok colours, and a contrast test keeps every pair at
  WCAG AA, so a later colour change cannot quietly fail contrast.
- **No HTMX yet.** Nothing in EAR-57 needs it, and vendoring it would be a new dependency. The
  first story that needs it (likely EAR-58's topic refinement) should ask Peter, or work without it.
- **Every page gets `no-referrer` and, by default, `noindex`.** Private pages carry tokens in their
  URLs (feed token, admin token). Setting these in the base template means a new page cannot forget
  them. Only the public index, privacy and terms pages opt in to being indexed, as they are today.
- **The accessibility checks in the suite are structural, and axe runs outside it.** Running axe in
  CI needs a headless browser (a new dependency). The suite checks what can be checked from the
  HTML and the stylesheet: labels, one h1, alt text, lang, no inline styles, and contrast. The
  orchestrator runs axe-core and takes the screenshots in a local browser against pages rendered by
  `scripts/render-pages.py`. Peter can repeat that after merge.
- **Developer detail stays on admin pages, but in plain words first.** `/setup` is admin-only, yet
  it is also the page Peter uses to see what the system learned. Plain words come first, with the
  raw model numbers inside a "Model detail" disclosure.

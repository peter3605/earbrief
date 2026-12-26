# Spec: the web app's shared layout and design system

For EAR-57; the look was replaced in EAR-B41. Every server-rendered page shares one base template
and one stylesheet. Decision `docs/decisions/0030-redesign.md` records the look, and
`0009-web-design-system.md` the structure. Later page stories (EAR-58 to 61, 66)
build on this file, and the conventions' rule "every page extends the base template" starts here.

## Files

| Path | What it is |
|---|---|
| `src/earbrief/web/templates/base.html` | The one page shell. Every page template extends it, directly or through a thin layout. |
| `src/earbrief/web/static/earbrief.css` | The shared stylesheet, linked by every page and served by the existing `/static` mount: font, tokens, base, layout and shared components. No `<style>` element in any template. |
| `src/earbrief/web/static/{home,player,onboarding,metrics}.css` | One per large area, linked after it only by that area's pages (decision 0033). No tokens, `@import` or `url(`. The stylesheets a page links total under 32 KB. |
| `src/earbrief/web/static/fonts/` | Schibsted Grotesk as variable woff2 (`latin` and `latin-ext`), and its licence, `OFL.txt`. |
| `scripts/render-pages.py` | Renders every page to static HTML for screenshots and the accessibility check (below). Not part of the suite. |

`_account_base.html` is removed and its pages extend `base.html`. `_footer.html` stays as an
include, used only by `base.html`, and loses its `style=` attribute.

## `base.html`

- `<!doctype html>`, `<html lang="en">`, `<meta charset>`, the viewport meta, and
  `<link rel="stylesheet" href="/static/earbrief.css">`, then `{% block styles %}`, empty by default, for
  an area's own stylesheet. Every page gets
  `<meta name="referrer" content="no-referrer">`, because private URLs carry tokens.
- `{% block robots %}`: defaults to `<meta name="robots" content="noindex, nofollow">`. Only the
  public index, `/privacy` and `/terms` override it to allow indexing. Index and privacy have no
  robots meta today, so those keep their current indexability.
- `{% block title %}`: the page title, as each page has today.
- `<body class="{% block body_class %}{% endblock %}">`, empty by default, so a page can colour the
  header with its hero (the home page, EAR-B43).
- **Header:** a `<header class="site-header">` with the wordmark "Earbrief", which links to `/` on
  public pages, and `{% block nav %}{% endblock %}` for links a page already shows today. No
  account or session state is shown in the header yet (EAR-60).
- `<main id="main" class="page {% block page_class %}{% endblock %}">` holding
  `{% block content %}`. There is also a skip link to `#main`.
- The footer: `{% include "_footer.html" %}` (the Privacy and Terms links, as today).
- `{% block scripts %}` at the end of the body, for the page scripts that exist today (player,
  index). No new JavaScript, and no HTMX file in this story. Vendoring HTMX would be a new
  dependency and needs Peter (the conventions' rule); no page here needs it yet.

## `earbrief.css`

Two `:root` blocks only, one plain and one inside the dark media query. Every colour is a six-digit
hex token there; no rule outside them holds a colour (the metrics chart tokens excepted).

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#FFFFFF` | `#121029` | the page |
| `--surface` | `#FFFFFF` | `#1D1A45` | cards, fields |
| `--stage` | `#F0EFFA` | `#262352` | quiet panel, code |
| `--text` | `#1D1A45` | `#F4F3FF` | text, links |
| `--muted` | `#4C4972` | `#C6C3E2` | secondary text |
| `--faint` | `#5F5C84` | `#ACA8D0` | text of a switched-off setting |
| `--rule` | `#D9D7EA` | `#3B3770` | thin decorative lines |
| `--control` | `#8582A6` | `#8582C0` | outline of a control, switch off |
| `--accent` / `--on-accent` | `#4A3FC4` / `#FFFFFF` | `#B9B0FF` / `#1D1A45` | focus ring, link hover, selected |
| `--accent-soft` | `#E9E6FF` | `#2E2A66` | selected or info background |
| `--primary` / `--on-primary` | `#1D1A45` / `#FFFFFF` | `#FFC633` / `#1D1A45` | primary button, switch on and its knob |
| `--notice` / `--notice-rule` | `#FFF1C9` / `#A87400` | `#3A2F0E` / `#C9A227` | warning |
| `--danger` / `--on-danger` / `--danger-soft` | `#B42318` / `#FFFFFF` / `#FDE8E6` | `#FF9A8F` / `#1D1A45` / `#43202A` | errors, delete |
| `--ok` / `--ok-soft` | `#17692F` / `#E3F4E7` | `#8FDCA6` / `#17382E` | success |
| `--signal` / `--on-signal` | `#FFC633` / `#1D1A45` | same | play button on ink, button on the closing block |
| `--hero` / `--on-hero` | `#FFC633` / `#1D1A45` | `#1D1A45` / `#F4F3FF` | home hero |
| `--band` / `--on-band` | `#C9C0FF` / `#1D1A45` | `#2A2660` / `#F4F3FF` | the home page's coloured band |
| `--closing` / `--on-closing` / `--closing-rule` | `#1D1A45` / `#FFFFFF` / `#5A568C` | same | footer and the block above it; player background |
| `--player-idle` / `--player-button` / `--player-muted` | `#5A568C` / `#393572` / `#D5D2F0` | same | on `--closing` only |
| `--section-world` | `#8FD0F5` | same | |
| `--section-business` | `#9FE0B8` | same | |
| `--section-tech` | `#C9C0FF` | same | tech, AI, software |
| `--section-science` | `#F5B6DA` | same | science and health |
| `--section-sports` | `#FFA58B` | same | |
| `--section-none` | `#CDD3E4` | same | politics, local, no section |
| `--on-section` | `#1D1A45` | same | the only text colour on a section |

- **Type:** `--font` is `"Schibsted Grotesk", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`,
  from two `@font-face` rules (weights 400 to 800, `font-display: swap`, `unicode-range` per file,
  URLs under `/static/fonts/`). Body 1.0625rem at 1.5. `h1` `clamp(2.25rem, 4.4vw, 3rem)`, 1.02 line
  height, 800, -0.04em. `h2` 1.625rem, 1.15, 800, -0.03em. `h3` 1.1875rem, 1.2, 700, -0.015em. `small`
  and `.muted` 0.9375rem. `.page--wide` (admin) keeps smaller headings: `h1` 2rem, `h2` 1.375rem.
  Times and numbers use tabular figures. Every size is in rem, so browser text size works.
- **Layout:** the header and footer content is at most 76rem wide with 1rem side padding, 2rem from
  48rem up. `.page` stays centered at 40rem and `.page--wide` at 76rem. The body is at least the
  height of the window with the footer at its foot. Nothing has a fixed width over 343px. Wide tables
  sit in `.table-wrap`.
- **Header:** no line under it. The wordmark is 1.5rem, 800, -0.03em. Nav links are 1rem, 600, not
  underlined, 44px high, and take an underline on hover. The current page has a 3px bar under it, not
  only a colour.
- **Footer:** a full-width `--closing` block with `--on-closing` links, underlined, 44px high.
- **Components** (class names are the contract later stories use):
  - Buttons: `.button` / `button`, `.button--primary`, `.button--quiet`, `.button--danger`,
    `.button--signal` (on `--closing` only). At least 48px high, 0.625rem corners, 700. The default
    has a 2px `--control` outline.
  - Fields: 2px outline in `--text`, 0.625rem corners, at least 48px high, `.field` labels at 600.
    `.field--large` is 56px, for the home page's one field, and `.button--large` matches it.
  - `.switch`: on `input[type=checkbox][role=switch]` or on `button[role=switch]` with
    `aria-checked`. A 60 by 34px track with a 26px knob, inside a 44px target. On is `--primary` with
    an `--on-primary` knob on the right; off is `--control` with a `--surface` knob on the left. The
    button's text is its accessible name and is visually hidden by the page, not by the component.
    In forced-colours mode it keeps a visible outline and knob.
  - `.section` sets `background: var(--section-bg, var(--section-none))` and `color:
    var(--on-section)`. `.section--world`, `--business`, `--tech`, `--science` and `--sports` set
    `--section-bg`. Any other name, or none, is neutral. A focus ring inside a section is `--on-section`.
  - `.tag` with `.section`: the small label (0.9375rem, 700, 6px corners).
  - `.cluster`: a wrapping row of buttons, switches or blocks with an even gap.
  - `.panel`: a `--stage` block with 20px corners. `.card` stays, with 1rem corners.
  - `.notice` and its kinds, `label`, `.field__hint`, `fieldset`, tables, `details`,
    `.visually-hidden`, `.skip-link`, `.thumbs`, `.chapters` keep their names and take the new look.
- **Motion:** any transition is under 200ms, and none runs under `prefers-reduced-motion: reduce`.
- **Contrast** (checked by the suite in light and dark; 4.5:1 for text, 3:1 for controls):
  - `--text`, `--muted`, `--faint` and `--accent` on `--bg`, `--surface` and `--stage`;
  - `--text` on `--notice`, `--danger-soft`, `--ok-soft`, `--accent-soft`;
  - each `--on-X` on its `X`: accent, primary, danger, signal, hero, band, closing;
  - `--on-section` on every `--section-*`, found by name so that a new section is checked too;
  - `--player-muted` on `--closing`; `--on-closing` on `--player-button`;
  - 3:1: `--control` on `--bg`, `--surface` and `--stage`; `--primary` on `--bg`, `--surface`,
    `--stage`, `--hero` and `--band`; `--surface` on `--control` (the knob); `--accent` on `--bg` and
    `--surface` (the focus ring).

## Pages

All of these extend `base.html`, with no `<style>` element and no `style=` attribute. The one
exception is a `style=` whose value is computed from data, such as a bar's width on the metrics
page; each one must be listed in the implementer's report, and SVG attributes are preferred.

| Template | Route | Who | Notes |
|---|---|---|---|
| `index.html` | `/` | public | Keep its content and script. EAR-61 rebuilds it. |
| `privacy.html`, `terms.html` | `/privacy`, `/terms` | public | Text unchanged. |
| `signin*.html`, `account.html`, `waitlist*.html` | sign-in, account, waitlist | public or session | Same text and forms. |
| `feedback.html` | `/feedback` | feed token | Plain language for listeners. |
| `player.html` | `/listen/{name}` | feed token | Keep its script. |
| `setup.html` | `/setup` | admin | Replace the developer terms in the visible text, such as `Beta(3, 1)`, with plain words (for example "liked 3 of 4 times" or "no signal yet"). Show the raw numbers inside a `<details>` titled "Model detail". |
| `admin.html` | `/admin` | admin | `.page--wide`. |
| `metrics.html` | `/admin/metrics` | admin | `.page--wide`. |

**Nothing about access changes:** every route keeps its guard, and a wrong or missing credential
still gets 404. Page text stays as it is unless this spec says otherwise. Every user- or
feed-supplied value stays autoescaped.

## Accessibility checks in the suite

A test renders every page above, using the existing test fixtures for the credentials and data.
For each page it checks:
- the page has `lang="en"`, the viewport meta and the stylesheet link;
- it has exactly one `<h1>`;
- it has no `<style` and no `style=` attribute outside the listed exceptions;
- every `input` (other than hidden, submit and button), `select` and `textarea` has a `<label for>`
  pointing at its id, a wrapping `<label>`, or an `aria-label`;
- every `button` and every `a` has text or an `aria-label`;
- every `img` has `alt`.

Every page's linked stylesheets exist, start with `earbrief.css`, total under 32 KB, and define every
styled class the page uses.

A second test parses `earbrief.css`, reads the light and dark tokens, and checks every pair in
"Contrast" above against its WCAG ratio. Parsing uses the standard library only.

## `scripts/render-pages.py` (screenshots and axe, outside the suite)

`uv run python scripts/render-pages.py <out-dir>` does the following:
- Builds the app with a `TestClient` against the loop's database.
- Seeds demo rows inside a transaction it rolls back at the end: a primary listener with one
  published episode, a few segments with sources, one rating, one rule, and one waitlisted and one
  invited user. Every email and name is fake.
- Requests every page above with valid credentials and writes each to `<out-dir>/<page>.html`.
- Copies every stylesheet and `fonts/` to `<out-dir>/static/`.
- Writes `<out-dir>/components.html`: every component above in every state, inside the base shell. It
  is never a route.

It needs no provider keys and sends no mail. The orchestrator serves `<out-dir>` locally to take
the screenshots (375px and 1280px wide, light and dark) and to run axe-core in the browser. axe is
injected only into that local browser session, never into the repo or a page.

# Spec: the web app's shared layout and design system

For EAR-57. Every server-rendered page shares one base template and one stylesheet. Decision
`docs/decisions/0009-web-design-system.md` records the choices. Later page stories (EAR-58 to 61, 66)
build on this file, and the conventions' rule "every page extends the base template" starts here.

## Files

| Path | What it is |
|---|---|
| `src/earbrief/web/templates/base.html` | The one page shell. Every page template extends it, directly or through a thin layout. |
| `src/earbrief/web/static/earbrief.css` | The one stylesheet, served at `/static/earbrief.css` by the existing `/static` mount. No other CSS file, no `<style>` element in any template. |
| `scripts/render-pages.py` | Renders every page to static HTML for screenshots and the accessibility check (below). Not part of the suite. |

`_account_base.html` is removed and its pages extend `base.html`. `_footer.html` stays as an
include, used only by `base.html`, and loses its `style=` attribute.

## `base.html`

- `<!doctype html>`, `<html lang="en">`, `<meta charset>`, the viewport meta, and
  `<link rel="stylesheet" href="/static/earbrief.css">`. Every page gets
  `<meta name="referrer" content="no-referrer">`, because private URLs carry tokens.
- `{% block robots %}`: defaults to `<meta name="robots" content="noindex, nofollow">`. Only the
  public index, `/privacy` and `/terms` override it to allow indexing. Index and privacy have no
  robots meta today, so those keep their current indexability.
- `{% block title %}`: the page title, as each page has today.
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

- **Tokens:** CSS custom properties on `:root`, from the demo page's palette (`index.html`
  today): `--bg`, `--surface`, `--stage`, `--text`, `--muted`, `--rule`, `--accent`,
  `--accent-soft`, `--notice`, `--notice-rule`. Add `--danger`, `--danger-soft`, `--ok` and
  `--ok-soft`. Dark mode overrides the same names under `@media (prefers-color-scheme: dark)`, and
  `color-scheme: light dark` is set.
- **Type scale:** a system font stack. Body 1rem at 1.5 line height; `h1` 1.6rem, `h2` 1.25rem,
  `h3` 1.05rem; `small` and `.muted` 0.875rem in `--muted`. No web fonts.
- **Layout:** `.page` is centered, `max-width: 40rem` with `1rem` side padding. Admin and metrics
  pages use `.page--wide` (`max-width: 64rem`). Nothing has a fixed width over 343px (375 minus
  padding). Wide tables sit in `.table-wrap` (`overflow-x: auto`) so the page itself never scrolls
  sideways at 375px.
- **Components** (class names are the contract later stories use):
  - Buttons: `.button` / `button`, `.button--primary`, `.button--quiet`, `.button--danger`, with
    visible `:focus-visible` outlines and a minimum touch target of 44px.
  - Form controls: text, email, number, textarea, select, checkbox and radio, styled to match. A
    file input gets a styled label button.
  - `label`, `.field` (a label and its control, stacked), `.field__hint`, `fieldset` and `legend`.
  - Status messages: `.notice` (info), `.notice--ok`, `.notice--error`, `.notice--warn`. A page
    puts `role="status"` on success and info messages and `role="alert"` on errors.
  - `.card`, tables (`table`, `th`, `td`, `.num` for right-aligned numbers), `details` and
    `summary`, and `.visually-hidden`.
  - Index and metrics keep their page-specific rules, moved into this file under
    `.page--index` and `.page--metrics`.
- **Contrast:** every text and background pair the stylesheet uses meets WCAG AA (4.5:1 for body
  text, 3:1 for large text and UI borders that carry meaning), in light and dark. The pairs that
  must be checked: `--text`, `--muted` and `--accent` on `--bg` and `--surface`; `--text` on
  `--notice`, `--danger-soft`, `--ok-soft` and `--accent-soft`; button text on `--accent` and on
  `--danger`.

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

A second test parses `earbrief.css`, reads the light and dark tokens, and checks every pair in
"Contrast" above against its WCAG ratio. Parsing uses the standard library only.

## `scripts/render-pages.py` (screenshots and axe, outside the suite)

`uv run python scripts/render-pages.py <out-dir>` does the following:
- Builds the app with a `TestClient` against the loop's database.
- Seeds demo rows inside a transaction it rolls back at the end: a primary listener with one
  published episode, a few segments with sources, one rating, one rule, and one waitlisted and one
  invited user. Every email and name is fake.
- Requests every page above with valid credentials and writes each to `<out-dir>/<page>.html`.
- Copies `earbrief.css` to `<out-dir>/static/earbrief.css`.

It needs no provider keys and sends no mail. The orchestrator serves `<out-dir>` locally to take
the screenshots (375px and 1280px wide, light and dark) and to run axe-core in the browser. axe is
injected only into that local browser session, never into the repo or a page.

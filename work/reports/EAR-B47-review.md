# EAR-B47 review report

Verdict: PASS (round 2, at the end). Round 1 was CHANGES.
Summary: Clean, mostly template work: shared partials replace copies, routes stay thin, credentials and forms are
unchanged. One part of the spec was not built: `/privacy` and `/terms` never got the reading-page layout.
I ran remaining_pages + remaining_pages_probes + web_layout: 241 passed, `== all checks passed`.

Findings:
- [Blocker] src/earbrief/web/templates/privacy.html:3 and terms.html:3: neither page sets a page class. The reading-page
  rules are all scoped to `.page--index` (earbrief.css:467-480), which only how_it_works.html:14 uses, so both legal
  pages keep the default 40rem column, line height and list spacing. This contradicts the spec ("Reading pages": one
  column of about 65 characters, new spacing, for all three), and README, the CSS comment and the implementation
  report all say it is done. Fix: add `{% block page_class %}page--index{% endblock %}` to both templates, and a test in
  test_remaining_pages.py that `<main>` on how_it_works, privacy and terms has that class. Look at both pages again at
  375 and 1280, light and dark, and rerun axe on them. No legal wording needs to change.
- [Should fix] tests/test_remaining_pages.py: nothing proves that a `/feedback` story takes its section's colour and label.
  test_hidden_items.py only checks a card without one, so dropping `section` in `feedback_context` would pass. Fix: a
  test where a segment's story has a topic with a section; expect `section--<key>` and its label on that card.
- [Should fix] src/earbrief/web/templates/_copy_script.html:1: the comment names `_feed_link.html`, deleted here. Fix: say
  `_app_rows.html`. The same stale name is in two specs, see below.
- [Note] src/earbrief/web/static/earbrief.css:502-504: the "a block per story" comment sits above the `#say` comment and
  rule, not above `.stories`, which it describes. Worth moving while the file is open.
- [Note] src/earbrief/web/templates/feedback.html:4: mix.css is linked only when something has been said, and its
  `main h1` rule changes the h1's margin, so the heading's spacing shifts after the first remark.
- [Note] feedback.html:38: every story's buttons have the same two names, as the spec words them. A screen reader user
  listing buttons cannot tell the stories apart; `aria-describedby` on the story title would fix that later.

Invariants checked:
- EI-1: no rule, threshold or score changed; `RULE_SENTENCE` is wording only.
- EI-4: `account.rules`, `story_sections` and the toggle are scoped by `listener_id`; the guards are unchanged; the
  probes cover a second listener and wrong tokens.
- EI-5: `/waitlist` additionally reads only the checked-in topics file, best effort. Legal pages read nothing new.
- EI-8: typed words are autoescaped, no `|safe`; the private link is still only in the POST reply, with `no-store`.
- EI-3, EI-9, EI-10, EI-11: no provider call, migration or setting added; feed-off and sign-in-off states are rendered.
All hold.

For the orchestrator:
- Stale specs: account-pages.md:93 and onboarding.md:146 name `_feed_link.html` (now `_app_rows.html`), and
  account-pages.md:89,94 has the old button and feed-off wording. Decision 0033:12 does not list `mix.css` or `entry.css`.
- The look check did not catch the legal pages, so please look at them yourself after the fix.

## Round 2

Verdict: PASS
- [Blocker, FIXED] privacy.html and terms.html set `page--index`; a test wants it on `<main>` of all three reading pages.
  Against HEAD the two templates differ only by that line and the one term. The saved screenshots I opened (terms 1280
  light, privacy 375 dark) show the reading column.
- [Should fix, FIXED] A test wants the exact section colour and label on all three `/feedback` cards.
- [Should fix, FIXED] The `_copy_script.html` comment names `_app_rows.html`.
- Docs: account-pages.md, onboarding.md and decision 0033 match the code. The docs/screens/EAR-B47 README says the page
  with a new private link was left out, and no such file is there (EI-8). I opened three of the images: demo data only.
- [Note, still open] The misplaced `/feedback` comment in earbrief.css:502; optional.
- By file times, no other source file changed since round 1. Invariants still hold. I ran no tests this round; the
  tester reports 370 passed, `== all checks passed`.

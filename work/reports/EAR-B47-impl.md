# EAR-B47 implementation report
Status: DONE
Summary: Every page in docs/specs/remaining-pages.md now uses the new look (new entry layout, reading pages, podcast app, delete account, /feedback). No route or field changes. Nothing committed; axe-core is left for you.
Files changed (paths under src/earbrief/web/ unless given in full):
- templates/_entry.html, _topic_card.html, _app_rows.html, _said_list.html (new): shared entry layout and parts; _feed_link.html (deleted): replaced; templates/signin*.html, waitlist*.html, account_deleted.html (changed): short-task layout; the notice links to sign-in only when sign-in is on
- templates/account_feed, account_delete, account_mix, feedback, onboarding_subscribe, onboarding_topics, privacy, terms (.html, changed): new look, "private podcast link"
- static/entry.css (new); earbrief, home, mix, onboarding .css (changed): styles, dead rules removed, home lede wrapping; app.py, src/earbrief/preferences.py (changed): waitlist cards, /feedback context and wording; docstrings
- scripts/render-pages.py, README.md (changed): new render states; docs
- tests/test_remaining_pages.py, tests/fixtures/legal/{privacy,terms}.txt (new); tests/durations.json, test_web_layout.py, test_web_layout_probes.py (changed, new pages listed)
Done when:
- New system, meaning unchanged, no JS needed: test_remaining_pages (forms, roles, links, legal text, rating pair and tokens), test_web_layout(+probes)
- No listener page says feed/RSS/rule: word test in test_remaining_pages
- Admin readable light and dark, home lede has no lone last word (1024/1280/1440), no sideways scroll (320/375/1280): headless Chrome
- 44px targets: measured; only the unchanged admin links and mix's visually hidden inputs are smaller; Focus visible on signal, section, light and dark backgrounds: checked with Tab in headless Chrome
- axe-core: not run (orchestrator)
Look check fixes (before testing): h1 balance, /feedback spacing and "Source", card text at top, "Back" alignment, `p` text-wrap. I had missed test_hidden_items.py in the first pass; its 4 failures are fixed.
Looked at (headless Chrome, 375 and 1280, light and dark): signin (+error, off), signin_sent/confirm/notice, waitlist (+error, done), account_deleted, account_feed (+link, off), account_delete, account_mix, onboarding pages, feedback, privacy, terms, how_it_works, admin pages, metrics, setup.
Tests: caffeinate -i scripts/test.sh, foreground, narrowed; final runs under Fix round 1. Earlier groups ended "== all checks passed"
Migrations: none. Paid calls: none
Tests whose expected result changed (all old wording or markup):
- test_preferences.py: "Score topic ... times 0.3" -> "Less transfer rumors"; switch and pressed-button markup; "rules below"/"into rules" -> "changes below"/"into changes"; class "rule off" -> "setting setting--off"
- test_account_pages.py: "not available yet" -> "Podcast links are switched off right now."
- test_web_layout.py: card description at the foot ("align-self: end") -> absent, card is "align-content: start" (look fix 3)
- test_hidden_items.py: old /feedback list markup -> the cards; a hidden item's card must have no section, label or link; "source" -> "Source" on /feedback
Deviations: none (no Apple button, "I have a link" or "Six minutes" from the reference pictures, as the spec says)
Questions for the orchestrator: none
## Fix round 1
- RULE_SENTENCE is "It matches something you asked for."; the renderer's first story has detail.rules > 0; GET /feedback passes the injectable now
- Tests added in test_remaining_pages.py: the sentence is on /account and /listen; a remark is dated against the injected clock. Probes file unchanged
- remaining_pages + remaining_pages_probes: 79 passed, "== all checks passed"
- why + player + web: 113 passed, "== all checks passed"; account_pages + account_pages_probes + preferences: 130 passed, "== all checks passed"
- web_layout + web_layout_probes + hidden_items (web_layout drives render-pages): 187 passed, "== all checks passed"; today_page + api_listener + story_sections_probes: 72 passed, "== all checks passed"
## Fix round 2 (review)
- privacy and terms take page--index (they had missed the reading layout, though I had reported it done); no wording changed. _copy_script.html comment names _app_rows.html
- Tests added: all three reading pages have the class; /feedback cards carry their section's colour and label
- Headless Chrome, 375 and 1280, light and dark: /privacy and /terms now match /how-it-works (column, line height, headings). axe not re-run
- remaining_pages + probes + web_layout: 245 passed, "== all checks passed"
- public_site + public_site_claims + legal_pages: 128 passed, "== all checks passed"

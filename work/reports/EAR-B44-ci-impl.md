# EAR-B44 CI fix implementation report

Status: DONE
Summary: earbrief.css is split per decision 0033 into the shared sheet plus home, player, onboarding and
metrics.css, each linked from its own pages through a `styles` block. Bytes: shared 19,879; largest page 26,714.

Files changed:
- src/earbrief/web/static/{earbrief,home,player,onboarding,metrics}.css (changed, four new): rules moved verbatim.
  Moved to the shared sheet because two areas need them: the two `.play` icon rules, `button[aria-pressed]`
  (also /feedback) and `.settings`. Only the header comment was reworded.
- templates base, index, account_episode, player, metrics, onboarding_topics, onboarding_subscribe (changed): links.
- scripts/render-pages.py (changed): copies every stylesheet; components sheet links player.css.
- tests: web_layout_support (`stylesheets()`, `all_css()`), test_web_layout (+ per-page budget, missing-link,
  area-file and renderer tests), probes, home, today page and public site read every sheet they need.
- README.md (changed): "Pages and the stylesheets".

Done when:
- failing test passes, limit unchanged: test_the_stylesheet_and_fonts_stay_small_and_on_this_site (every .css).
- per-page budget: test_a_page_links_its_stylesheets_within_the_budget.
- missing link fails: test_a_page_links_the_stylesheet_of_every_class_it_uses (also drops each link in turn).
- looks the same: Chrome, the same after-split HTML served with the old single sheet and with the split ones; all
  35 pages at 375 and 1280, light and dark, computed style and box of every element and pseudo-element, also with
  `.is-playing`, `aria-pressed` and `details` open, plus screenshots. No computed differences in real states.
  Screenshot hashes differed in a few cases, a different set on each run, with 0 style differences and PSNR
  70-108 dB (antialiasing noise). A first pass that forced aria-pressed onto the scrub buttons, which never have
  it, showed `.scrub button` now winning over the generic pressed rule; unreachable, so left as is.

Tests: scripts/test.sh in three groups, 389 passed, 0 failed, each ending `== all checks passed`
(public_site + web_layout + probes 179; home + onboarding + onboarding_probes 119; today + player + metrics 91).
Migrations: none
Paid calls: none
Tests whose expected result changed: test_the_page_budget_for_speed_and_accessibility: one stylesheet link
became the exact list (two on `/`), as decision 0033 requires.
Deviations from the brief: none
Questions for the orchestrator: none

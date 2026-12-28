# Spec: the remaining pages (EAR-B47)

Moves the pages the redesign has not reached into the system in `web-layout.md`. Look:
`docs/design/redesign/screens/AppSignIn.png` and `AppPickApp.png`; for the rest, the pages already built (home,
sign-up, Today, Your mix) are the reference. No route, guard, form field, status code or stored value changes.

## One layout for a short task (`_entry.html`)
Extends `_public.html`. Used by `/waitlist` and its thank-you, `/signin`, the "check your email" page, sign-in
confirm, the sign-in notices, and "account deleted".
- From the design: a stack of section-coloured strips, then a `--signal` block that holds the h1, one line of text and the
  form. The strips are decoration: empty, `aria-hidden`, no text, shorter on a phone than in the design so the form is
  in view at 375 by 667.
- At 1280 the block spans the window like the home hero, the content keeps one readable column, and the
  strips sit beside it. No sideways scroll at 320.
- Large field and a full-width primary button, as on the home page. Errors and results stay `role="alert"` and
  `role="status"` with the same words.
- Not from the design: "Sign in with Apple" and "I have a link" (the app only). Do not say "Six minutes" anywhere.
- Styles go in a new `entry.css` (decision 0033), or in `home.css` moved to the shared sheet where both need a rule.

| Page | h1 | Text |
|---|---|---|
| `/signin` | Sign in | Field label "The email you were invited with"; button "Email me a sign-in link"; under it "Earbrief is invite-only for now." with a link to the waitlist when it is on |
| Sent | Check your email | unchanged |
| Confirm | Confirm sign-in | unchanged; the button still posts, the GET still uses nothing up |
| Notices | unchanged | unchanged, with a primary button to `/signin` |
| `/waitlist`, done | unchanged | unchanged; topics keep their checkboxes, drawn as sign-up step 1 draws them |
| Account deleted | unchanged | "Your episodes, ratings, your mix and your private link are gone." |

## Reading pages (`/how-it-works`, `/privacy`, `/terms`)
One readable column (about 65 characters), the new heading scale, lists and spacing; the diagram uses tokens in both modes.
- **Privacy and terms keep every statement.** The only words that change are "feed link" to "private podcast link".
  "Last updated" does not change, because no meaning does. Peter reads the wording before launch (it is on his list already).
- `/how-it-works` is about how the thing is built, for engineers. It keeps "RSS feed" and "rules" where they
  name parts of the system. Its claims and their tests stay.

## Signed-in pages
- **Podcast app (`/account/feed`)**: title and h1 "Your podcast app". With a new link: the same rows as sign-up step 2 (Apple Podcasts,
  Overcast, Pocket Casts), then "Another app" with the private link and Copy; share one partial with step 2. Without:
  "Your private link was shown once, when you signed up, and can’t be shown again. If you have lost it, or want to stop an
  old one working, get a new one." and the button "Get a new link". The seven-day sentence stays.
  Off: "Podcast links are switched off right now." The link is still shown once, only in the reply to the POST.
- **Delete account**: under Settings in the nav's meaning; what is removed is a list with the same items ("your feed link" becomes
  "your private podcast link", "your rules" becomes "your mix"); the danger button and the typed word stay.

## Pages opened from an episode link
- **`/feedback`** (signed token in the query): title of the episode as h1; "What should change?" first; "This episode" as section-coloured
  rows, each with the source link and the pair "More like this" / "Less like this" in words, not emoji, posting the same 1
  and -1; "What you’ve told it" lists each remark with its settings in `Rule.plain()` words and the same switch as Your mix.
  The page keeps its own token in every form and link. Saved messages do not say "rule".
- **`/listen/...`** took the new player in EAR-B45: only check it.
- **`/setup`** (primary only, setup token): shared components only; no wording work.

## Admin
`/admin`, `/admin/listeners`, `/admin/metrics`: no redesign. They use the shared tokens, headings, tables and buttons,
stay readable in both modes at 1280, and tables scroll inside their own box at 375. "Rule" and "feed" are fine there.

## Home page
At 1280 the hero's intro must not leave its last word alone on a line: `text-wrap: pretty`, plus a small change of the column's width if
Chrome still leaves one. Check 1024, 1280 and 1440. The words do not change.

## Words
No page a listener can open shows "feed", "RSS" or "rule", except `/how-it-works`. A test renders each listener page (account, episode,
mix, settings, podcast app in its three states, delete, deleted, feedback, listen, sign-in pages, waitlist, sign-up)
and looks at the visible text; "feedback" is a different word and is allowed.

## Accessibility
axe-core reports nothing on any rendered page at 375 and 1280, light and dark. The orchestrator runs axe in a
local browser, as in `web-layout.md`; it is not a dependency. `scripts/render-pages.py` renders every state named above.

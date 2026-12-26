# Spec: the home page (EAR-B43)

`GET /`, public. Reference: `docs/design/redesign/Main.dc.html` and `screens/Main.png`. Replaces the
"`GET /`: the product page" section and the `/` wording of `docs/specs/public-site.md`; that file's
"Rules for every public page", Open Graph and performance sections still hold. Layout parts and tokens:
`docs/specs/web-layout.md`.

## Sample data

`static/sample/episode.json` chapters gain two optional, hand-written fields:
- `section`: a key from `config/sections.yaml`'s `display` (`world`, `business`, ...);
- `short_title`: the headline as the page shows it.

`sample.Chapter` gains `section: SectionTag | None`, `short_title: str | None`, `length_s` (to the
next chapter's start; the last ends at `duration_s`) and what the template needs from them. `Sample`
gains `stories`: the chapters without the open, the sign-off and traffic and weather, told apart by
their fixed chapter titles. A missing, unknown or unreadable section is neutral with no label, never
an error (EI-11). `sample install` writes neither field, and prints a line saying to add them by hand.

Values for the installed sample (the audio is not touched):

| Chapter | section | short_title |
|---|---|---|
| China ... | world | China investigates Politburo member Chen Jining |
| Dell ... | business | Dell rises as AI demand more than doubles sales |
| Tom Hart ... | sports | Tom Hart is Max Verstappen’s new race engineer |
| Minutes ... | business | Fed releases minutes from its discount rate meetings |
| Five drivers ... | sports | Five drivers most likely to win in Qatar |
| Orioles ... | sports | Orioles sign ‘Fastball Freddy’ to a record deal |

## Page

The body carries a page class. Content is 76rem wide (72.5rem is fine to match the reference).
Header and hero share one `--hero` block with `--on-hero` text; blocks run the full window width.
One column at 375, two at 1280, as in the reference.

1. **Hero, left.**
   - `h1`: "A few minutes of news, made for you each morning". (The reference says "Six minutes" and
     "every morning". The code aims for seven, a day's length varies, and a day with no eligible
     story has no episode. Logged for Peter.) `clamp(2.75rem, 5.6vw, 4.5rem)`, line height 1.
   - "Pick your topics. Earbrief reads outlets you can trust overnight and sends one short episode to
     your podcast app."
   - Sign-in on: the form, as today (`method="post" action="/waitlist"`, one labelled required email
     field), with `.field--large` and `.button--large`, then "Free, with limited places. Written and
     read by AI." and "Already invited? Sign in" (`/signin`).
   - Sign-in off: no form, no `/waitlist` or `/signin` anywhere on the page. "Earbrief is not open to
     new listeners yet." and "Written and read by AI."
2. **Hero, right: the running order.** `h2` "Hear a real episode"; "6 minutes 22 seconds" from the
   data. Then the stories as an `<ol>` of `<button type="button" data-start>` rows: section label,
   short title (else the title), length as `m:ss`, on `.section--<key>`; 4px gaps, 16px outer
   corners.
   - **Heights.** `min-height` is 1.3px per second of the story, through classes in 5-second steps
     (`.run--60`), from 30 to 150 seconds and clamped, so there is no `style=`. A row grows if its
     text needs more, and is never under 44px.
   - **Player.** A real `<audio id="sample" preload="none" controls>` with today's download fallback.
     The script hides the native controls and shows the round 64px play button (`aria-label` "Play the
     sample" / "Pause the sample"), enables the rows, and shows "Tap a story to skip to it."
     Pressing a row sets `currentTime` and plays; it must work before the metadata has loaded. The
     row being heard is marked by the audio's own time and state (`timeupdate`, `play`, `pause`,
     `ended`), not by the click: ink background, white text, `aria-pressed="true"`. In dark mode the
     hero is ink too, so the marked row needs its own visible treatment. If `play()` is refused or
     the audio errors, the native controls come back.
   - **Without JavaScript:** the native controls show, the rows are a readable list and do not look
     broken, and the "Tap" sentence and round button are absent.
   - The placeholder notice stays for `placeholder: true`. No sample installed: "No sample episode is
     installed yet." and the page still renders.
3. **Checks** (page background). `h2` "Every news story is checked before you hear it", then three
   `h3` points with rules between them, in the reference's words:
   - "Only outlets we chose by hand": "No aggregators and no social media. Nothing gets added while
     the show is being made."
   - "Names and numbers must match the source": "Code compares each news story with the headlines and
     summaries it came from. A story that fails is dropped."
   - "Two copies of one report count once": "If one outlet repeats another, that is one source. You
     can open the original articles from any episode."
4. **Your words** (`--band`). `h2` "Tell it what to change, in your own words", "Say it once and it
   becomes a setting you can see and switch off. Rate a story and tomorrow’s episode learns from it."
   The card shows three examples: "Less transfer gossip" on, "Explain why it matters, skip the score"
   on, "More about batteries" off. Real `input[type=checkbox][role=switch]` controls, each in a label,
   outside any form and with no `name`, so they flip without script and send nothing. An off row's text
   is `--faint`. A line for screen readers, or a visible short one, says these are examples.
5. **Closing** (`--closing`), joined to the footer. `h2` "Plays in Apple Podcasts, Overcast and
   Pocket Casts"; sign-in on: a `.button--signal` link "Join the waitlist" to the form's id; off: none.
   The shared footer follows with links How it’s built, Privacy, Terms (the footer's first link text
   changes on every public page; the address stays `/how-it-works`).

The header nav stays "How it works" and, with sign-in on, "Sign in". Both fit one line with the
wordmark at 375 if the type allows; else they wrap without overlap.

Claims: each sentence above is checked against the code by the implementer and listed with what makes
it true. One that is not true is reported, not shipped. "Checked" is only for news stories. The
words "feed", "RSS" and "rule" do not appear in the page's visible text.

`title`, description and OG text follow the new wording ("Earbrief", capital E). The OG image is
redrawn in the new look, still 1200 by 630 and under 200 KB, from the committed SVG and the command
kept inside it; it uses the committed font file if headless Chrome loads it, else system fonts.

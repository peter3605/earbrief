# Earbrief redesign: reference for building

These files are visual references. Each `.dc.html` holds one screen: markup with inline styles, then a small script with sample data. `{{name}}` values come from that script. Do not ship these files or `support.js`.

| File | Screen |
|---|---|
| `Main.dc.html` | Web home |
| `Topics.dc.html` | Web sign-up, step 1 of 2 |
| `Today.dc.html` | Web, signed in: today's episode |
| `AppToday.dc.html` | iPhone: Today |
| `AppPlaying.dc.html` | iPhone: Now playing |
| `AppWhy.dc.html` | iPhone: Sources and why |
| `AppMix.dc.html` | iPhone: Your mix |
| `AppSignIn.dc.html` | iPhone: Sign in |
| `AppPickTopics.dc.html` | iPhone: sign-up 1 of 2, topics |
| `AppPickApp.dc.html` | iPhone: sign-up 2 of 2, where to listen |
| `AppMaking.dc.html` | iPhone: Today while the first episode is being made |
| `AppEarlier.dc.html` | iPhone: Earlier |
| `AppSettings.dc.html` | iPhone: Settings, opened from Your mix |
| `AppOffline.dc.html` | iPhone: Today, offline and not downloaded |
| `AppMissed.dc.html` | iPhone: Today, no episode was made |

`screens/` has a picture of each one, named after its file. The web pictures are scaled down.

## The idea

The episode's running order is the interface. Stories are solid blocks, stacked in the order they play. Size shows length and colour shows section. The same blocks become the scrubber in the player.

## Colours

| Role | Value |
|---|---|
| Ink: text, primary buttons, player background | `#1D1A45` |
| Signal: home hero, app Today, play button | `#FFC633` |
| Page | `#FFFFFF` |
| Quiet panel | `#F0EFFA` |
| Secondary text on white | `#4C4972`, `#5F5C84` |
| Control outline on white | `#8582A6` |
| Player: idle scrubber, idle button, secondary text | `#5A568C`, `#393572`, `#D5D2F0` |
| World | `#8FD0F5` |
| Business | `#9FE0B8` |
| Tech, AI, software | `#C9C0FF` |
| Science and health | `#F5B6DA` |
| Sports | `#FFA58B` |
| Local, politics, or no section | `#CDD3E4` |

Text on every section colour is ink. Only light surfaces are drawn; derive the dark theme from these.

## Type

Schibsted Grotesk throughout. Headlines 800 with tight tracking (-0.035em to -0.045em). Story titles 700. Body 400 at 16 to 21px. Times use tabular figures.

## Words

- "Your mix", never "rules" or "preferences".
- "Podcast app", never "feed" or "RSS".
- "More like this" and "Less like this" map to ratings 1 and -1.
- "Checked" is claimed for news stories only.

## Native controls

Use Apple's own Sign in with Apple button; the black one drawn here only marks its place.

## Sample content

Stories and lengths come from the current sample episode, with titles shortened. `[Outlet one]` and the reasons in "Why you got this" are placeholders.

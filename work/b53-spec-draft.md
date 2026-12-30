
## Sign-in and sign-up (EAR-B53)

Decision 0042. Look: `AppSignIn`, `AppPickTopics`, `AppPickApp`. This replaces the `SignInView` layout under "Sign-in (B27a)" and "Onboarding" under B27b; the API calls, the errors table and
the nonce flow stay.

### Sign-in

Signal background and on-signal ink in light and dark, status bar legible. Everything scrolls; when it fits, the controls sit at the bottom as drawn. No system title bar.
- Four bars under the status bar, 196 high in all, 3-point gaps, heights 74:50:64:38, in the world, tech, business and sports colours, hidden from VoiceOver. They shrink (to 96 at least) before anything has to scroll.
- "Earbrief" at 56, a heading; "A few minutes of news, made for you each morning."
- Apple's own button, black, 56 high, radius 12.
- "Or use the email you were invited with", the field (white, ink border, 56), "Email me a link" (ink, 56; disabled while empty or working), "I have a link" (underlined, 44), "Earbrief is invite-only for now."
- **"I have a link"** swaps the email label, field and button for "Paste the link from your email", its field with the focus, and "Sign in"; the underlined link then reads "Use my email instead", which swaps back. What was typed in either is kept.
- **"Email me a link"** done: the same paste state opens, with "If that address has an invite, a link is on its way. Copy it from the email and paste it here." above the field, announced. The same words whatever the address.
- A failure's sentence shows above the field, in on-signal ink with a warning symbol (the danger red is too weak on signal), announced, and is cleared by the next action or swap. Buttons are disabled, with a spinner in the one tapped, while a request is out.

### No invite

Shown when Apple's sign-in gets `forbidden("not_invited")`; `AuthModel` holds it apart from `message`. Background and text roles of an ordinary page. Heading "You need an invite". "Earbrief is invite-only for now, and the email on
this Apple ID isn't on the list." "If you were invited at another address, or you hid your email from us, sign in with the email that got the invite." Ink button "Use my invite's email": back to sign-in, the email field
focused. Outlined "Join the waitlist": `/waitlist` of the API's base URL in the browser. The settings screen's Apple linking is not affected.

### No listener

Signed in, `listener == nil`: heading "This account isn't set up yet", "You're signed in as <email>, but there is no podcast for this account. Ask the person who invited you.", "Check again" (`refresh()`) and "Sign out". Failures show their sentence.

### Step 1: topics

`OnboardingModel.step`: `.topics`, `.app`, `.connect`.
- "Step 1 of 2" (muted) with an underlined "Sign out" opposite; heading "What do you want to hear about?"; every topic of `GET /topics` in its order, in two equal columns (one at accessibility sizes), buttons at least 68 high, radius 12, text leading. On and
  off look and read as Your mix's chips. No region headings and no descriptions on screen.
- "Anything more specific?" and a field, placeholder "More about batteries", at most 2000 characters, growing with its text.
- Pinned at the bottom on signal: a strip 22 high of one equal block for each chosen topic, in the API's order and section colours, 3-point gaps (hidden from VoiceOver), and an ink button: "Pick at least one" (disabled), "Continue with 1 topic", "Continue with 3 topics". At
  accessibility sizes the strip goes, and the footer may scroll with the page. The keyboard never hides the field.
- The button saves the topics once (`PUT /topics`) and goes to step 2. A failure stays, with its sentence above the footer, announced. The load failing: its sentence and "Try again".

### Step 2: where to listen

- "Step 2 of 2" with an underlined "Back" opposite (VoiceOver escape and the edge swipe too); going back keeps the topics, words, zone and choice. Heading "Where do you want to listen?".
- One choice of five, rows at least 66 high: "In this app" ("Learns fastest"), "Apple Podcasts", "Overcast", "Pocket Casts", "Another app" ("Copies your link"). The first is chosen at the start. Chosen: the tech section colour, on-section ink, 2-point `Theme.text`
  border; others: background, `control` border. A tick too with Differentiate Without Color. VoiceOver: name, note, selected.
- "Other apps use a private link. Anyone who has it can hear your episodes, so don't share it."
- "Time zone: New York" and an underlined "Change", which opens the zone list of Settings with search, choosing only: no request, and no line about delivery. It starts as the phone's zone, or `UTC` when that is not a name the server takes. The list is B52's filtered one.
- Pinned at the bottom on signal, the ink "Make my episode" (spinner and disabled while working).

"Make my episode" calls `onboardingAbout(want:, dontWant: "", opml: nil, timeZone:)` once, however often it is tapped:
- 201 and "In this app": `AuthModel.refresh()`, which shows Today and its making screen. If the refresh fails, the sentence shows and the button becomes "Go to my episode", which only refreshes: the episode is already started and is not asked for twice.
- 201 and another choice: `.connect`, with the reply's `feed_url`. "Another app" also puts it on the clipboard.
- 409 `already_started`: refresh. 409 `topics_needed`: step 1 with "Pick at least one topic." 422 `time_zone`: "Pick your time zone from the list." Another 422: "That's too long. Shorten it and try again.", on step 1, where the text is. The rest from the
  error table, here. All are announced. A reply after the login ended changes nothing.

### Connect another app

No way back: the episode has been started. Heading "Add Earbrief to Overcast" ("Add Earbrief to your app" for "Another app"). Text: "You're set up. Add your private link now: it is shown only this once. You can make a new one in Settings."
- A named app: ink "Open Overcast" (the link from `SubscribeLinks`) and outlined "Copy link". If it does not open: "Couldn't open Overcast. Copy the link and add it there yourself."
- "Another app": "Your link is copied. Paste it where your app adds a show by its address." and outlined "Copy link again".
- The link itself as selectable text, and "Anyone who has it can hear your episodes, so don't share it." Copying is announced ("Copied.").
- "Go to my episode": `refresh()`. A failure shows its sentence.
- `feed_url` null: heading "Other podcast apps aren't available right now", "You're set up. Listen in the Today tab.", and the same last button.
- The link lives only in the model and goes with it.

# 0038: The iPhone app's shell: one theme, our own tab bar, one app-wide player

Date: 2026-12-28. Story: EAR-B49. Contract: `docs/specs/ios-app.md` ("The redesign's shell") and
`docs/specs/listen-events.md` ("Lifecycle"). Changes when a session ends; what the four events mean (0018) is unchanged.
Peter approved the look and the bundled font by running `docs/design/redesign/loop-plan.md`.

## Decision

- **One theme file.** Colours, type, spacing and section colours live in `Views/Theme.swift`, with the same roles and the same light
  and dark values as the web's tokens (decision 0030). No other file names a colour.
- **The font is bundled as TTF.** iOS does not load the web's woff2 files, so the app carries the variable TTF of the same family from the
  Google Fonts repository, with its licence. If it does not load, the system font stands in behind the same tokens.
- **We draw the tab bar.** A `TabView` keeps each tab's state, its own bar is hidden, and a bar of ours sits under the mini player.
  iOS 26 floats the system bar on glass, and iOS 17 to 18 do not, so the system bar cannot match the design on both. Ours must
  carry what the system's gave: tab bar and selected traits, and the large content viewer.
- **The player belongs to the app, not to a screen.** `PlayerServices` holds the one current player. Now playing is a cover over the
  tabs that shows it, and the mini player shows it above the tab bar.
- **A session now ends** when another episode is opened, or when the login ends (sign-out, deletion, a 404 or 401). Closing Now
  playing, changing tab and locking the phone do not end it. Opening the episode that is already open shows it again, unchanged.
- **Screens can be opened on sample data in Debug builds only,** through launch arguments, so every story can be looked at.
  The code is inside `#if DEBUG`, touches no Keychain, network or stored file, and is not in a Release build.

## Rejected

- *The system tab bar with `UIDesignRequiresCompatibility`:* Apple calls it temporary.
- *`tabViewBottomAccessory` for the mini player:* iOS 26 only, and the app supports iOS 17.
- *A local server with seeded data for screenshots:* it needs the database, a login and audio files, and cannot show offline or a missed day.
- *A close button on the mini player:* the design has none. Pause is enough, and it already sends `stop`.

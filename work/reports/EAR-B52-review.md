# EAR-B52 review report

Verdict: CHANGES
Summary: The server half is sound: both routes act only on the bearer's listener, reuse the web's services, and hold no transaction during the import; no migration. The app follows the drawings closely. One line of the brief is not met (late replies), and the fix is small.
I ran no tests. Suite results are the tester's: 948 Python passed; iOS 431 passed, 1 failed (the B49 seek test the brief accepts). All findings are from reading.

Findings that MUST BLOCK the commit:
- [Blocker] `ios/Earbrief/Models/RulesModel.swift:87,109-118`, `ios/Earbrief/Models/SettingsModels.swift:66-72`: the brief's EI-4 line says a reply landing after the login ended changes nothing. Topics and imports were guarded in round 2; these two were not. "Added." or an error can be announced after sign-out, `add()` calls the API again under whatever login is then current, and a late zone save calls `refresh()`, which with no token puts "Something went wrong. Try again." on the sign-in screen. No listener sees another's data, so EI-4 itself holds. Fix: give both models `isLive` as `ImportModel` has; pass `auth.liveLogin()` at `HomeView.swift:107` and `SettingsScreens.swift:57`, captured once when the model is made. After each await, on success and failure, return if not live: no message, announcement, draft change, reload or refresh (`save` returns false). Extend `testRepliesAfterTheLoginEndedSayNothing` to add, toggle and zone save, success and failure.

Findings that CAN FOLLOW LATER:
- [Should fix] `SettingsModels.swift:72`: if the zone is saved but re-reading `me` fails, the screen closes as a success and Settings keeps the old zone. Fix: use the `time_zone` and `delivery` in the PUT's reply to update the signed-in `Me`, guarded by login; test with `me()` failing.
- [Should fix] `SettingsModels.swift:21`: the list is every zone iOS knows, but the server (`listeners.py`, `_zone_names`) takes only `UTC` and Area/City names outside `Etc/` and `US/`. A bare `GMT`, which I believe iOS lists (not run), gets 422 and "Something went wrong". Fix: filter to the server's rule, add `UTC`, keep the saved zone; test that `GMT` is absent and `UTC` present.
- [Should fix] `ios/Earbrief/Views/MixParts.swift:258`: row values use `.time`, whose tabular digits make the email read "sample@example . com" in the pictures. Fix: a non-tabular 16/600 role for these values (the drawing's size).
- [Note] `SettingsView.swift:21` and `SettingsScreens.swift:180` both announce `auth.message`, so an Apple error may be spoken twice.
- [Note] `AuthModel.swift:39`: nothing outside the class reads `login`; it could stay `private`.
- [Note] The six time-zone pictures on SE and Pro Max (02:23-02:24) predate the final field (06:27). The typed "delete" check has no test. No real tap or spoken VoiceOver was tried.

Picture differences decision 0041 does not name (I viewed a sample of the 65; all cosmetic, none blocks):
- Mix: empty-field Add is pale with an outline, drawn solid ink (the spec disables it); an extra row for words that changed nothing (specified); no mini player in `ready:mix`; subtitle 17, drawn 16; tab icon has three sliders, drawn two; sample topics and shows differ.
- Settings: row names 17, drawn 18; values 15, drawn 16; button text 17, drawn 18; Delete red `#B42318`, drawn `#A3240F`; 20 above Sign out, drawn 24; the email's tabular font (above).
- Both: hairlines `#D9D7EA`, drawn `#C9C7DC`; section headings weight 800, drawn 700.

Invariants checked: EI-1 to EI-11 against the diff, all hold; the brief's added late-reply line under EI-4 does not
For the orchestrator: both fix rounds are used, so the blocker needs your decision on a third, small round. `docs/specs/ios-app.md:414` itself prescribes `knownTimeZoneIdentifiers`, and sign-up uses the same list; correct the spec with the zone-list fix. Add the picture differences to 0041 or a follow-up story.

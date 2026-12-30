# EAR-B53 implementation report

Status: DONE
Summary: Sign-in, no-invite, no-listener, the two sign-up steps and connect-another-app are rebuilt to the spec,
with seven sample screens and 63 pictures. iPhone only: no Python touched, so the Python suite was not run.

Files changed (under ios/):
- Auth/AuthModel.swift, Models/OnboardingModel.swift, Models/TopicsModel.swift (changed): paste field, focus, no-invite state; steps topics/app/connect
- Views/SignInView.swift, Views/OnboardingView.swift (changed), Views/NoListenerView.swift (new): the screens; FirstEpisodeView removed
- Views/TopicList.swift (deleted): unused. OPMLFile and FirstEpisodeModel are still used, so kept
- Views/Theme.swift, MixParts.swift, SettingsScreens.swift, App/RootView.swift (changed): text roles, ink button, shared chip/field/zone list
- Sample/ (changed): sign-in, sign-in-link, no-invite, pick-topics, pick-app, connect, no-listener
- EarbriefTests/SignInTests.swift (new), OnboardingTests, TestSupport, SampleTests, TesterAddedTests, TesterB27bTests (changed); README.md
- docs/screens/EAR-B53/ (new, 6.8 MB)

Done when:
- Screens match drawings: pictures looked at beside drawings (light, dark, largest, SE); differences listed below
- Apple button and nonce flow unchanged: SignInWithAppleButton; existing AppleSignIn and AuthModel tests pass
- Paste field, focus, sentence; no-invite; email with no invite looks the same; no listener: SignInTests
- Step 1 button, one save, API order; step 2 request, once; every reply incl. late; GMT; each app choice; null feed_url: OnboardingTests
- Labels, traits, announcements, targets, largest text: announcements in SignInTests/OnboardingTests; rest by code and pictures, VoiceOver not driven
- No delivery time/feed/RSS/rule in text, link not logged or kept: grep of new views; the existing no-print test; link lives only in the model
- README updated; `caffeinate -i scripts/ios-test.sh` last line: `== ios checks passed`

Tests: scripts/ios-test.sh, 460 passed, 0 skipped, 0 failed
Migrations: none
Paid calls: none
Tests whose expected result changed:
- TesterAddedTests testAppleSignInNotInvitedShowsSentence, renamed ...ShowsTheNoInviteScreen: no-invite state, no message
- SampleTests testUnknownNamesStopWithAClearMessage: the seven new screen names
- OnboardingTests (class OnboardingTests): rewritten for the new steps. testBadOPMLFilesAreRejectedWithoutACall removed: MixTests testAFileTheAppRefusesIsNotSent covers it
- TesterB27bTests: four onboarding tests moved to the new API (null feed_url, already_started, two offline ones, two of them renamed); the Latin-1 and oversize tests now check OPMLFile/ImportModel, as sign-up takes no file

Deviations from the brief: none intended. Seen against drawings: "Email me a link" is dimmed while empty (spec), tagline is the spec's, sample data has five topics.
Note: a Read of my own saved tool output under ~/.claude/projects was refused by the deny rule. I did not retry it and read repo files instead.
Questions for the orchestrator: none

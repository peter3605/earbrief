# EAR-B27b implementation report

Status: DONE
Summary: Onboarding (topics, about with OPML and time zone, subscribe links, first-episode polling), home tabs (Episodes, Topics, Rules, Settings), feed-link in Settings, AuthModel.refresh(), Apple-cancel fix. No new API methods, no server change.

Files changed:
- ios/Earbrief/Models/*.swift (new): OnboardingModel, FirstEpisodeModel, EpisodesModel, TopicsModel, RulesModel, FeedLinkModel, SubscribeLinks
- ios/Earbrief/Views/{OnboardingView,EpisodesView,TopicList,RulesView}.swift (new); SettingsView, SignInView (changed: feed link, cancel check)
- ios/Earbrief/App/RootView.swift, EarbriefApp.swift (changed): AppRoute, HomeView, api passed in
- ios/Earbrief/Auth/AuthModel.swift, AppleSignIn.swift (changed): refresh(), isCancel
- ios/EarbriefTests/{OnboardingTests,HomeTests}.swift (new); TestSupport.swift (changed: FakeAPI configurable)
- README.md, ios/README.md (changed): one-line updates

Done when:
- OnboardingModel (ticks, no-next, PUT, about body, errors, refresh, OPML rejects): OnboardingTests
- SubscribeLinks vectors: SubscribeLinksTests
- FirstEpisodeModel (poll, 15 min, cancel, one-call states, message): FirstEpisodeTests
- Episodes/Topics/Rules (empty, save, add replies, reload, toggle revert): HomeTests
- Feed link (confirm, URL+links, 404 sentence): HomeTests
- isCancel .canceled/.failed; handlers return early on cancel: testAppleCancelIsNotAFailure
- Routing via AppRoute.for: testRoutes
- EI-8 grep for print/os_log/Logger/NSLog/debugPrint/dump in ios/ *.swift: 0 matches
- Last line of scripts/ios-test.sh: == ios checks passed
- Last line of scripts/test.sh: == all checks passed

Tests: scripts/ios-test.sh passed; scripts/test.sh passed (both final runs, last lines above)
Migrations: none
Paid calls: none
Tests whose expected result changed: none (FakeAPI stubs that were fatalError are now configurable)
Deviations from the brief: none. Notes: "Pick at least one topic" in onboarding is held by the composed TopicsModel; polling stops on a fetch error and shows its sentence; the 15-minute stop is after the sleep that passes 900 s (91 calls).
Questions for the orchestrator: none

git status --short (after final runs):
 M README.md, ios/Earbrief/{App/EarbriefApp,App/RootView,Auth/AppleSignIn,Auth/AuthModel,Views/SettingsView,Views/SignInView}.swift, ios/EarbriefTests/TestSupport.swift, ios/README.md, work/PLAN.md, work/STATE.md
 ?? ios/Earbrief/Models/, ios/Earbrief/Views/{EpisodesView,OnboardingView,RulesView,TopicList}.swift, ios/EarbriefTests/{HomeTests,OnboardingTests}.swift
(no generated files)

## Fix round 1
DONE. refresh() returns its sentence and onboarding shows it; toggle revert re-finds the rule by id and index; polling retries after `transport` only. New tests: testFailedRefreshShowsItsSentence, testFailedToggleRevertsTheRightRuleAfterAReload, testTransportErrorRetriesOnTheNextTickOtherErrorsStop. Changed: testAnErrorStopsPollingWithASentence now uses `rateLimited`; refresh closures return `String?`.
ios-test: `== ios checks passed`. test.sh: `== all checks passed`.

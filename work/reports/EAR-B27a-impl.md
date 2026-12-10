# EAR-B27a implementation report

Status: DONE
Summary: `ios/` holds an XcodeGen SwiftUI app (iOS 17, Swift 6, no packages) with an API client for all 18 /api/v1 routes, Keychain token store, link/Apple sign-in, AuthModel, Sign-in, Settings and Root views. `scripts/ios-test.sh` builds and tests it on a simulator.

Files changed:
- ios/project.yml, ios/Config/{Debug,Release}.xcconfig (new): project, Info.plist keys, ATS localhost, optional Local.xcconfig include
- ios/Earbrief/API/* (new): APIClient (with `Route` table), Models, APIError, TokenStore
- ios/Earbrief/Auth/* (new): AuthModel, AppleSignIn, LinkToken
- ios/Earbrief/App, Views, Earbrief.entitlements (new): app, RootView, SignInView, SettingsView
- ios/EarbriefTests/* (new): APIClient, OpenAPI schema, LinkToken, AppleSignIn, AuthModel tests, stubs
- ios/README.md, README.md (new/changed): docs
- scripts/ios-test.sh (new, executable); .gitignore, .dockerignore (changed)

Done when:
- ios-test.sh generates, builds, tests, prints `== ios checks passed`: met by the final run
- API client tests (methods/paths/bodies, bearer, notSignedIn, status map, decoding, token save/clear): APIClientTests (all 40 tests passed, 0 failed)
- openapi.json path+method check (both directions): OpenAPISchemaTests
- LinkToken, nonce, AuthModel (incl. each table sentence): LinkTokenTests, AppleSignInTests, AuthModelTests
- EI-8 grep: `grep -rn "print(\|os_log\|Logger\|NSLog" ios/Earbrief` finds nothing; no logging in the app
- .dockerignore/.gitignore: `git status` shows only `?? ios/` source; ios/Earbrief.xcodeproj and ios/build are ignored (`!!`)
- README and ios/README.md written
- scripts/test.sh passes

Tests: scripts/ios-test.sh 40 passed, 0 skipped, 0 failed. Last line: `== ios checks passed`
scripts/test.sh last line: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief:
- Pasted text that is not a link shows its own sentence ("That doesn't look like the link from the email. Paste the whole link.") rather than "Something went wrong".
- Added `AuthModel.linkApple` and `appleFailed`, needed by Settings and the Apple button.
- `signIn`/`signInWithApple` return the expiry Date, not the token.
- The Info.plist is generated into ios/build/Info/ (ignored). The app shows an empty view when hosted by XCTest so it never touches Keychain or network.
Questions for the orchestrator: none

git status --short (after final runs):
 M .dockerignore / M .gitignore / M README.md / M docs/checklists/after-merge.md / M work/PLAN.md
?? docs/decisions/0017-ios-app.md, docs/specs/ios-app.md, ios/, scripts/ios-test.sh, work/tasks/EAR-B27a.md
(ios/Earbrief.xcodeproj/ and ios/build/ are ignored)

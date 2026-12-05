# EAR-B27a: iOS app part 1: XcodeGen project, API client, sign-in, settings, scripts/ios-test.sh

Story: https://www.notion.so/429074d920fe811dbe41e1b9887522c1 (EAR-B27, part 1 of 2)
Depends on: EAR-B26c

## Goal
`ios/` holds a SwiftUI app that builds and passes its unit tests on a simulator with one command.
It can sign in with an emailed link (and with Apple once Peter signs it), keeps the bearer token in
the Keychain, shows who is signed in, signs out and deletes the account. Its API client covers every
`/api/v1` route, so the later screens are only views.

## Context to read
- `docs/specs/ios-app.md`: **the contract**, the sections up to and including "Sign-in (B27a)". The
  B27b outline is for orientation only.
- `docs/decisions/0017-ios-app.md`: iOS 17, no packages, the `.xcodeproj` not committed, the bundle
  id, the base URL.
- `docs/api/openapi.json` and `docs/specs/api.md`: every route, its body, reply and error codes.
- `docs/decisions/0016-api-and-apple-sign-in.md`: why a bad bearer is 404 and Apple never creates an
  account.
- The `build-governor:heavy-build` skill: `xcodebuild` is an expensive build. Ask the governor
  before each `scripts/ios-test.sh` run.

## What to build
- `ios/project.yml`, the app sources and the unit tests, laid out as the spec says.
- `scripts/ios-test.sh`, as the spec says, executable.
- `.gitignore`: `ios/*.xcodeproj/`, `ios/build/`, `ios/Local.xcconfig`. `.dockerignore`: `ios`.
- A short `ios/README.md`: how to generate the project, run the tests, point a Debug build at a
  local server (`Local.xcconfig`), and that signing is Peter's (see
  `docs/checklists/after-merge.md`).
- The main README: a short "### The iOS app (EAR-B27)" subsection after the JSON API section. It
  says where the app is, the command to run its tests, the minimum iOS version, and that CI does not
  build it.

## Out of scope
- Onboarding, topics, rules and episode screens (B27b); the player (B28).
- Signing, a team id, provisioning, TestFlight, app icons beyond a placeholder (or none).
- Any Swift package or other dependency. If something seems to need one, stop and report.
- A CI job for iOS. Any change to Python code or the API.
- Committing the generated `Earbrief.xcodeproj`.

## Done when
- [ ] `scripts/ios-test.sh` generates the project, builds the app and runs the unit tests on a
      simulator. It prints `== ios checks passed` as its last line, with no signing.
- [ ] API client tests through a stub `URLProtocol`. Each of these is tested:
      - every method sends the right method, path and JSON body;
      - the bearer header is sent on authed calls and not on `signin-link`, `session` or
        `session/apple`;
      - an authed call with no token throws `notSignedIn` and makes no request;
      - each status maps to its `APIError` with the `{"error"}` code;
      - replies decode, from fixtures shaped like the schema;
      - `signIn` saves the token, and `signOut` and `deleteAccount` clear it, even on `notFound`.
- [ ] A test loads `openapi.json` from the test bundle and finds every path and method the client
      calls, so a renamed server route fails the iOS tests.
- [ ] `LinkToken.extract` is tested on the emailed URL, a bare token, whitespace around either, a URL
      with no `t`, and junk.
- [ ] The nonce helper is tested: the raw nonce is 32 random bytes as URL-safe base64, two calls
      differ, and the hash is the lowercase SHA-256 hex of the raw nonce (a known vector).
- [ ] `AuthModel` is tested against a fake `EarbriefAPI`:
      - no token gives `.signedOut`;
      - a token and `me()` give `.signedIn`;
      - `notFound` from `me()` clears the token and gives `.signedOut`;
      - a transport error keeps the token;
      - each error in the spec's table gives its sentence.
- [ ] No `print`, `os_log` or `Logger` call in the app writes a token, identity token, link token or
      email (EI-8). Checked by a grep in the test report.
- [ ] `ios/` is in `.dockerignore`, and the generated project and build output are git-ignored.
      `git status` after a test run shows no generated files.
- [ ] README updated, and `ios/README.md` written.
- [ ] `scripts/test.sh` still passes (no Python change is expected).

## After merge (Peter)
Already in `docs/checklists/after-merge.md` under EAR-B27: the bundle id and team, the Sign in with
Apple capability, `APPLE_BUNDLE_ID`, running on the phone, and TestFlight.

## Paid calls
None.

## Invariants
- EI-4: the app only ever sends its own bearer token. A 404 on `GET /me` means signed out.
- EI-8: no token or email in any log. The token is kept only in the Keychain, this device only.
- EI-11: nothing on the server changes. With `APPLE_BUNDLE_ID` unset, Apple sign-in answers 404,
  which the app shows as "Something went wrong"; the emailed link still works.

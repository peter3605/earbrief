#!/usr/bin/env bash
# Builds the iOS app and runs its unit tests on the first available iPhone simulator (EAR-B27,
# decision 0017). It is not part of scripts/test.sh or CI: macOS runners cost money.
#
#   scripts/ios-test.sh [extra xcodebuild test arguments, e.g. -only-testing:EarbriefTests/PlayerTests]
#
# The Xcode project is generated from ios/project.yml and git-ignored. No signing is needed.
set -euo pipefail
cd "$(dirname "$0")/../ios"

step="start"
trap 'echo "== ios checks failed at: ${step}" >&2' ERR

for tool in xcodegen xcodebuild xcrun; do
  command -v "$tool" >/dev/null || { echo "scripts/ios-test.sh: $tool is not installed" >&2; exit 2; }
done

step="xcodegen generate"
xcodegen generate --quiet

step="pick a simulator"
udid="$(xcrun simctl list devices available | grep -E '^ +iPhone ' | head -1 \
  | sed -E 's/.*\(([0-9A-Fa-f-]{36})\).*/\1/' || true)"
if ! [[ "$udid" =~ ^[0-9A-Fa-f-]{36}$ ]]; then
  echo "scripts/ios-test.sh: no available iPhone simulator" >&2
  false
fi

step="xcodebuild test"
xcodebuild test -quiet -project Earbrief.xcodeproj -scheme Earbrief \
  -destination "id=${udid}" -derivedDataPath build/DerivedData CODE_SIGNING_ALLOWED=NO "$@"

echo "== ios checks passed"

#!/usr/bin/env bash
# Screenshots of the iOS app on made-up data (docs/specs/ios-app.md, "Sample screens").
#
#   scripts/ios-screens.sh <story id> <scenario>:<screen> [<scenario>:<screen> ...]
#
# Builds Debug, then saves docs/screens/<story id>/<scenario>-<screen>-<device>-<variant>.png on
# three of its own simulators (made when missing) in light, dark and at the largest accessibility
# text size, each scaled down to at most 440 pixels wide to keep the repo small. Shuts down only the
# simulators it booted. SHOT_SECONDS is the wait before each picture.
set -euo pipefail

usage() {
    echo "usage: scripts/ios-screens.sh <story id> <scenario>:<screen> [...]" >&2
    exit 2
}
[ $# -ge 2 ] || usage
story=$1
shift
[[ "$story" =~ ^[A-Za-z0-9-]+$ ]] || usage
for pair in "$@"; do
    [[ "$pair" =~ ^[a-z]+(-[a-z]+)*:[a-z]+(-[a-z]+)*$ ]] || usage
done

root="$(cd "$(dirname "$0")/.." && pwd)"
out="$root/docs/screens/$story"
bundle=dev.peterho.earbrief
wait_seconds=${SHOT_SECONDS:-3}
booted=()

step=start
cleanup() {
    status=$?
    for udid in ${booted[@]+"${booted[@]}"}; do
        xcrun simctl shutdown "$udid" || true
    done
    [ "$status" -eq 0 ] || echo "== ios screens failed at: $step" >&2
}
trap cleanup EXIT

cd "$root/ios"
step="xcodegen generate"
xcodegen generate
step="xcodebuild build"
xcodebuild build -quiet -project Earbrief.xcodeproj -scheme Earbrief -configuration Debug \
    -destination 'generic/platform=iOS Simulator' -derivedDataPath build/screens CODE_SIGNING_ALLOWED=NO
app="$root/ios/build/screens/Build/Products/Debug-iphonesimulator/Earbrief.app"
mkdir -p "$out"

# The udid of the simulator with this name, making it if there is none.
simulator() {
    local udid
    udid=$(xcrun simctl list devices available |
        awk -v name="$1" 'index($0, "    " name " (") == 1' |
        sed -n -E 's/.*\(([0-9A-F-]{36})\).*/\1/p' | head -n 1)
    [ -n "$udid" ] || udid=$(xcrun simctl create "$1" "com.apple.CoreSimulator.SimDeviceType.$2")
    echo "$udid"
}

for device in "17e:EAR-loop 17e:iPhone-17e" "se:EAR-loop SE:iPhone-SE-3rd-generation" \
    "pro-max:EAR-loop Pro Max:iPhone-17-Pro-Max"; do
    IFS=: read -r slug name type <<<"$device"
    step="simulator $name"
    udid=$(simulator "$name" "$type")
    if ! grep -q "$udid" < <(xcrun simctl list devices booted); then
        xcrun simctl boot "$udid"
        booted+=("$udid")
    fi
    xcrun simctl bootstatus "$udid" -b >/dev/null
    xcrun simctl status_bar "$udid" override --time 9:41 --batteryState charged --batteryLevel 100
    xcrun simctl install "$udid" "$app"
    for variant in light dark largest; do
        appearance=light
        size=large
        [ "$variant" != dark ] || appearance=dark
        [ "$variant" != largest ] || size=accessibility-extra-extra-extra-large
        xcrun simctl ui "$udid" appearance "$appearance"
        xcrun simctl ui "$udid" content_size "$size"
        for pair in "$@"; do
            scenario=${pair%%:*}
            screen=${pair##*:}
            step="$name $variant $pair"
            xcrun simctl terminate "$udid" "$bundle" >/dev/null 2>&1 || true
            xcrun simctl launch "$udid" "$bundle" -sample "$scenario" -screen "$screen" >/dev/null
            sleep "$wait_seconds"
            shot="$out/$scenario-$screen-$slug-$variant.png"
            xcrun simctl io "$udid" screenshot "$shot" >/dev/null 2>&1
            # An unknown name stops the app; do not keep a picture of the home screen for it.
            if ! xcrun simctl terminate "$udid" "$bundle" >/dev/null 2>&1; then
                rm -f "$shot"
                echo "The app stopped on $pair: is the scenario or screen name right?" >&2
                exit 1
            fi
            width=$(sips -g pixelWidth "$shot" | awk '/pixelWidth/ {print $2}')
            if [ "$width" -gt 440 ]; then
                sips --resampleWidth 440 "$shot" >/dev/null
            fi
        done
    done
    xcrun simctl ui "$udid" appearance light
    xcrun simctl ui "$udid" content_size large
done

echo "== ios screens saved in docs/screens/$story"

#!/bin/bash
set -euo pipefail
umask 077
if [[ "$(uname -sm)" != "Darwin arm64" ]]; then
    echo "A native Apple Silicon macOS runner is required" >&2
    exit 2
fi
if [[ "${GITHUB_ACTIONS:-}" != true || "${NATIVE_RUNNER_ENVIRONMENT:-${RUNNER_ENVIRONMENT:-}}" != github-hosted ]]; then
    echo "A disposable standard GitHub-hosted macOS runner is required" >&2
    exit 2
fi
archive=${1:?installer archive}
expected=${2:?official zip SHA-256}
version=${3:?expected app version}
engine_version=${4:?expected engine version}
report=${5:?new private result directory}
mkdir -m 700 "$report"
trap 'echo "Failed at native step line $LINENO" > "$report/failure.txt"' ERR
tmp=$(mktemp -d)
mount="$tmp/volume"
pid=
finish() {
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    fi
    if /sbin/mount | /usr/bin/grep -Fq " on $mount ("; then
        /usr/bin/hdiutil detach "$mount" -quiet || return 1
    fi
    rm -rf "$tmp"
}
trap finish EXIT
[[ "$(shasum -a 256 "$archive" | cut -d' ' -f1)" == "$expected" ]]
unzip -t "$archive" > "$report/zip-test.log"
entry=$(unzip -Z1 "$archive")
[[ "$entry" == "MrCall Desktop-$version-arm64.dmg" ]]
unzip -p "$archive" "$entry" > "$tmp/installer.dmg"
shasum -a 256 "$tmp/installer.dmg" > "$report/dmg.sha256"
mkdir "$mount" "$tmp/install" "$tmp/home" "$tmp/user-data" "$tmp/cache" "$tmp/private-tmp"
hdiutil attach -nobrowse -readonly -mountpoint "$mount" "$tmp/installer.dmg" > "$report/mount.log"
app="$tmp/install/MrCall Desktop.app"
ditto "$mount/MrCall Desktop.app" "$app"
hdiutil detach "$mount" -quiet
codesign --verify --deep --strict --verbose=2 "$app" > "$report/signature.log" 2>&1
codesign --display --verbose=4 "$app" > "$report/signature-details.log" 2>&1
[[ "$(plutil -extract CFBundleShortVersionString raw "$app/Contents/Info.plist")" == "$version" ]]
[[ "$(plutil -extract CFBundleIdentifier raw "$app/Contents/Info.plist")" == ai.mrcall.desktop ]]
sidecar="$app/Contents/Resources/bin/zylch"
[[ "$(lipo -archs "$sidecar")" == arm64 ]]
for tool in 'stapler' 'spctl'; do
    if [[ "$tool" == stapler ]]; then
        command=(xcrun stapler validate "$app")
    else
        command=(spctl --assess --type execute --verbose=4 "$app")
    fi
    if "${command[@]}" > "$report/$tool.log" 2>&1; then
        echo 0 > "$report/$tool.exit"
    else
        echo "$?" > "$report/$tool.exit"
    fi
done
cat > "$tmp/visible.swift" <<'SWIFT'
import CoreGraphics
import Foundation
guard let wanted = Int(CommandLine.arguments[1]) else { exit(2) }
let end = Date().addingTimeInterval(45)
while Date() < end {
    if let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly,.excludeDesktopElements], kCGNullWindowID) as? [[String:Any]] {
        for window in windows {
            guard let pid = window[kCGWindowOwnerPID as String] as? Int, pid == wanted,
                  let layer = window[kCGWindowLayer as String] as? Int, layer == 0,
                  let box = window[kCGWindowBounds as String] as? [String:Any],
                  let width = box["Width"] as? Double, width >= 200,
                  let height = box["Height"] as? Double, height >= 120 else { continue }
            print("Visible main process window PID \(pid) dimensions \(width) x \(height)")
            exit(0)
        }
    }
    Thread.sleep(forTimeInterval: 0.4)
}
exit(1)
SWIFT
xcrun swiftc "$tmp/visible.swift" -o "$tmp/visible"
clean=(/usr/bin/env -i HOME="$tmp/home" PATH=/usr/bin:/bin:/usr/sbin:/sbin TMPDIR="$tmp/private-tmp" ZYLCH_HOME="$tmp/home/.zylch" XDG_CACHE_HOME="$tmp/cache" /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network-outbound (remote ip "*:*"))')
"${clean[@]}" "$sidecar" --version > "$report/sidecar-version.log" 2>&1
grep -Fq "$engine_version" "$report/sidecar-version.log"
printf '%s\n' "$engine_version" > "$report/version.txt"
"${clean[@]}" "$app/Contents/MacOS/MrCall Desktop" --user-data-dir="$tmp/user-data" > "$report/launch.log" 2>&1 &
pid=$!
"$tmp/visible" "$pid" > "$report/window.log"
kill -0 "$pid"
ps -p "$pid" -o pid=,command= > "$report/running.log"
printf '%s\n' "Window and native sidecar verified for $version" > "$report/result.txt"

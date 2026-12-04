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
finish() {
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
for file in "$archive" "$tmp/installer.dmg" "$app"; do
    if xattr -p com.apple.quarantine "$file" >/dev/null 2>&1; then value=present; else value=absent; fi
    printf '%s %s\n' "$(basename "$file")" "$value" >> "$report/quarantine.log"
done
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
here=$(cd "$(dirname "$0")" && pwd)
xcrun swiftc -swift-version 5 "$here/WorkspaceLaunch.swift" -o "$tmp/open-bundle"
clean=(/usr/bin/env -i HOME="$HOME" USER="$USER" LOGNAME="$USER" PATH=/usr/bin:/bin:/usr/sbin:/sbin TMPDIR="$TMPDIR")
"${clean[@]}" ZYLCH_HOME="$tmp/engine-profile" "$sidecar" --version > "$report/sidecar-version.log" 2>&1
grep -Fq "$engine_version" "$report/sidecar-version.log"
printf '%s\n' "$engine_version" > "$report/version.txt"
control=0
"${clean[@]}" "$tmp/open-bundle" "/System/Applications/Calculator.app" "$tmp" "$report/window-control.json" control || control=$?
status=0
"${clean[@]}" "$tmp/open-bundle" "$app" "$tmp" "$report/workspace.json" target || status=$?
python3 "$here/crash_receipt.py" "$report/workspace.json" "$app" "$tmp/electron.log" "$report/diagnostic.json"
if [[ "$control" -ne 0 || "$status" -ne 0 ]]; then
    printf 'Native observer control exited %d; target exited %d\n' "$control" "$status" > "$report/failure.txt"
    exit 1
fi
python3 "$here/settings.py" "$sidecar" "$report/settings-rpc"
printf '%s\n' "Window and native sidecar verified for $version" > "$report/result.txt"

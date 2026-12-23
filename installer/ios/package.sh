#!/usr/bin/env bash
# package.sh <folder with the files of the game> <MASQPro program> <output folder> [simulator]    (runs on macOS)
# Makes MASQPro-ios.ipa, or MASQPro.app for the simulator. Without a certificate of Apple the .ipa can't be installed
# as it is: the player signs it with an Apple account, with a program such as AltStore or Sideloadly.
set -euo pipefail
GAME=$1 PROGRAM=$2 OUT=$3 KIND=${4:-device}
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$HERE/../..
VERSION=$(cat "$GAME/version.txt")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
APP=$WORK/Payload/MASQPro.app
mkdir -p "$OUT" "$APP"
install -m 755 "$PROGRAM" "$APP/MASQPro"
cp -R "$GAME" "$APP/game"
# The computer opponent is a Windows program.
rm -r "$APP/game/WindBot"
cp "$ROOT/COPYING" "$ROOT/LICENSE" "$APP/"
# The sizes of the icons of EDOPro, with the picture of MASQPro. Icons for iOS can't be transparent.
sips -s format jpeg "$HERE/../masqpro.png" --out "$WORK/icon.jpg" > /dev/null
for icon in "$ROOT"/ios-assets/*.png; do
	size=$(sips -g pixelWidth "$icon" | awk '/pixelWidth/ { print $2 }')
	sips -s format png -z "$size" "$size" "$WORK/icon.jpg" --out "$APP/$(basename "$icon")" > /dev/null
done

cp "$ROOT/gframe/ios-Info.plist" "$APP/Info.plist"
set_text() { plutil -replace "$1" -string "$2" "$APP/Info.plist"; }
set_text CFBundleIdentifier io.github.zedja123.masqpro
set_text CFBundleExecutable MASQPro
set_text CFBundleName MASQPro
set_text CFBundleShortVersionString "${VERSION%%-*}"
set_text CFBundleVersion "${VERSION%%-*}"
# This name would look for the icon in Assets.car, which has the one of EDOPro.
plutil -remove CFBundleIcons.CFBundlePrimaryIcon.CFBundleIconName "$APP/Info.plist"
plutil -remove CFBundleIcons~ipad.CFBundlePrimaryIcon.CFBundleIconName "$APP/Info.plist"
if [[ $KIND == simulator ]]; then
	plutil -replace CFBundleSupportedPlatforms -json '["iPhoneSimulator"]' "$APP/Info.plist"
	set_text DTPlatformName iphonesimulator
fi
plutil -lint "$APP/Info.plist"
codesign --force --sign - "$APP"

if [[ $KIND == simulator ]]; then
	cp -R "$APP" "$OUT/"
else
	OUT=$(cd "$OUT" && pwd)
	rm -f "$OUT/MASQPro-ios.ipa"
	(cd "$WORK" && zip -qry "$OUT/MASQPro-ios.ipa" Payload)
fi

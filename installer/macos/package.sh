#!/usr/bin/env bash
# package.sh <folder with the files of the game> <universal MASQPro program> <output folder>    (runs on macOS)
# Makes MASQPro-macos.dmg. The app is signed "ad hoc", without a certificate of Apple: macOS asks before the first start.
set -euo pipefail
GAME=$1 PROGRAM=$2 OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$HERE/../..
VERSION=$(cat "$GAME/version.txt")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
APP=$WORK/dmg/MASQPro.app/Contents
mkdir -p "$OUT" "$APP/MacOS" "$APP/Resources"
install -m 755 "$PROGRAM" "$APP/MacOS/MASQPro"
cp -R "$GAME" "$APP/Resources/game"
cp "$ROOT/COPYING" "$ROOT/LICENSE" "$APP/Resources/"

mkdir "$WORK/masqpro.iconset"
for size in 16 32 128 256; do
	sips -z $size $size "$HERE/../masqpro.png" --out "$WORK/masqpro.iconset/icon_${size}x${size}.png" > /dev/null
done
iconutil -c icns "$WORK/masqpro.iconset" -o "$APP/Resources/masqpro.icns"

cp "$ROOT/gframe/Info.plist" "$APP/Info.plist"
for entry in CFBundleIconFile=masqpro.icns CFBundleIdentifier=io.github.zedja123.masqpro CFBundleExecutable=MASQPro \
	CFBundleName=MASQPro CFBundleDisplayName=MASQPro "CFBundleShortVersionString=${VERSION%%-*}" "CFBundleVersion=${VERSION%%-*}"; do
	plutil -replace "${entry%%=*}" -string "${entry#*=}" "$APP/Info.plist"
done
plutil -replace CFBundlePackageType -string APPL "$APP/Info.plist"
plutil -lint "$APP/Info.plist"

codesign --force --sign - "$WORK/dmg/MASQPro.app"
codesign --verify --strict --verbose=2 "$WORK/dmg/MASQPro.app"
ln -s /Applications "$WORK/dmg/Applications"
hdiutil create -volname MASQPro -srcfolder "$WORK/dmg" -fs HFS+ -format UDZO -ov "$OUT/MASQPro-macos.dmg"

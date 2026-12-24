#!/usr/bin/env bash
# package.sh <folder with the files of the game> <universal MASQPro program> <output folder>    (runs on macOS)
# Makes MASQPro-macos.dmg, and MASQPro-macos.zip for the automatic update (see gframe/bundled_game.h). The app is signed "ad hoc", without a certificate of Apple: macOS asks before the first start.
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

# The update: the same app without the files of the game, and the files that change with the program.
UPDATE=$WORK/update
mkdir -p "$UPDATE/MASQPro.app/Contents/Resources" "$UPDATE/script" "$UPDATE/lflists"
cp -R "$APP/MacOS" "$APP/Info.plist" "$UPDATE/MASQPro.app/Contents/"
cp "$APP/Resources/masqpro.icns" "$APP/Resources/COPYING" "$APP/Resources/LICENSE" "$UPDATE/MASQPro.app/Contents/Resources/"
codesign --force --sign - "$UPDATE/MASQPro.app"
codesign --verify --strict --verbose=2 "$UPDATE/MASQPro.app"
cp "$ROOT/ocgcore/seats.lua" "$ROOT/ocgcore/seat_rules.lua" "$UPDATE/script/"
cp "$ROOT/lflists/Domain.lflist.conf" "$UPDATE/lflists/"
rm -f "$OUT/MASQPro-macos.zip"
(cd "$UPDATE" && zip -qrX - .) > "$OUT/MASQPro-macos.zip"

ln -s /Applications "$WORK/dmg/Applications"
hdiutil create -volname MASQPro -srcfolder "$WORK/dmg" -fs HFS+ -format UDZO -ov "$OUT/MASQPro-macos.dmg"

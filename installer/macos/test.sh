#!/usr/bin/env bash
# test.sh <MASQPro-macos.dmg> <MASQPro-macos.zip> <folder for the pictures>    (runs on a Mac without MASQPro)
# Installs MASQPro as a player does, starts it and takes pictures of the screen. Fails if it isn't running after that.
# Then puts the update in the folder of the game, as a newer version, and fails if that program doesn't run.
set -euo pipefail
DMG=$1 ZIP=$2 SHOTS=$3
mkdir -p "$SHOTS"
SHOTS=$(cd "$SHOTS" && pwd)
hdiutil attach -nobrowse "$DMG"
cp -R /Volumes/MASQPro/MASQPro.app /Applications/
hdiutil detach /Volumes/MASQPro
open --stdout "$SHOTS/output.txt" --stderr "$SHOTS/errors.txt" /Applications/MASQPro.app
for i in 1 2 3; do
	sleep 25
	screencapture -x "$SHOTS/start-$i.png" || true
done
folder="$HOME/Library/Application Support/MASQPro"
ls -la "$folder" "$folder/repositories" || true
cp "$folder"/*.log ~/Library/Logs/DiagnosticReports/MASQPro* "$SHOTS/" 2>/dev/null || true
cat "$SHOTS"/*.txt
pgrep -l MASQPro

pkill -x MASQPro
sleep 3
unzip -qo "$ZIP" -d "$folder"
plutil -replace CFBundleShortVersionString -string 999.0.0 "$folder/MASQPro.app/Contents/Info.plist"
codesign --force --sign - "$folder/MASQPro.app"
open /Applications/MASQPro.app
sleep 25
screencapture -x "$SHOTS/updated.png" || true
pgrep -fl MASQPro
pgrep -f "Application Support/MASQPro/MASQPro.app/Contents/MacOS/MASQPro"

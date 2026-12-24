#!/usr/bin/env bash
# test.sh <MASQPro-macos.dmg> <folder for the pictures>    (runs on a Mac without MASQPro)
# Installs MASQPro as a player does, starts it and takes pictures of the screen. Fails if it isn't running after that.
set -euo pipefail
DMG=$1 SHOTS=$2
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

#!/usr/bin/env bash
# test.sh <MASQPro-macos.dmg> <MASQPro-macos.zip> <folder for the pictures>    (runs on a Mac without MASQPro)
# Installs MASQPro as a player does, starts it and takes pictures of the screen. Fails if it doesn't open its window.
# Then puts the update in the folder of the game, as a newer version, and fails if that program doesn't run.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DMG=$1 ZIP=$2 SHOTS=$3
mkdir -p "$SHOTS"
SHOTS=$(cd "$SHOTS" && pwd)
folder="$HOME/Library/Application Support/MASQPro"
library=$(mktemp -d)/software_opengl.dylib
clang -dynamiclib -framework AppKit -Wno-deprecated-declarations -o "$library" "$HERE/software_opengl.m"

start() {
	DYLD_INSERT_LIBRARIES=$library /Applications/MASQPro.app/Contents/MacOS/MASQPro >> "$SHOTS/output.txt" 2>&1 &
}
# The game shows a message when it can't start, and the program keeps running.
check() {
	pgrep -fl MASQPro
	if grep "Failed to create" "$folder/error.log"; then
		exit 1
	fi
}
# The library writes one line for each window that the game opens.
opened() {
	for i in $(seq 24); do
		[ "$(grep -c -e '-> found' "$SHOTS/output.txt")" -ge "$1" ] && return
		sleep 5
		if [ "$i" = 5 ] || [ "$i" = 24 ]; then
			echo "No window after $((i * 5)) seconds"
			screencapture -x "$SHOTS/no-window-$1-$i.png" || true
			sample MASQPro 3 -file "$SHOTS/no-window-$1-$i.sample" > /dev/null || true
		fi
	done
	exit 1
}
collect() {
	ls -la "$folder" "$folder/repositories" || true
	cp "$folder"/*.log ~/Library/Logs/DiagnosticReports/MASQPro* "$SHOTS/" 2>/dev/null || true
	cat "$SHOTS"/*.txt "$folder"/*.log || true
}
trap collect EXIT

hdiutil attach -nobrowse "$DMG"
cp -R /Volumes/MASQPro/MASQPro.app /Applications/
hdiutil detach /Volumes/MASQPro
start
for i in 1 2 3; do
	sleep 25
	screencapture -x "$SHOTS/start-$i.png" || true
done
opened 1
check

pkill -x MASQPro
sleep 3
unzip -qo "$ZIP" -d "$folder"
plutil -replace CFBundleShortVersionString -string 999.0.0 "$folder/MASQPro.app/Contents/Info.plist"
codesign --force --sign - "$folder/MASQPro.app"
start
opened 2
sleep 15
screencapture -x "$SHOTS/updated.png" || true
check
pgrep -f "Application Support/MASQPro/MASQPro.app/Contents/MacOS/MASQPro"

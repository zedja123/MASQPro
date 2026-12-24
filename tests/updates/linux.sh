#!/usr/bin/env bash
# linux.sh <program that starts the installed MASQPro> <MASQPro-linux.zip> <folder for screenshots>
# Accepts the update as a player does and checks that the new files stay after the next start. Needs a screen of
# 1280x800 (Xvfb), openbox, xdotool, ImageMagick and zip, and doesn't run as root. Uses an empty home folder.
set -euo pipefail
START=$(realpath -s "$1") ZIP=$(realpath "$2") SHOTS=$3
PORT=${PORT:-8123}
WORK=$(mktemp -d)
mkdir -p "$SHOTS" "$WORK/home" "$WORK/web" "$WORK/expected"
export HOME=$WORK/home LIBGL_ALWAYS_SOFTWARE=1
unset XDG_DATA_HOME
FOLDER=$HOME/.local/share/MASQPro
cleanup() {
	pkill -f "^$FOLDER/MASQPro" || true
	kill $(jobs -p) 2>/dev/null || true
	cp "$WORK/output.txt" "$SHOTS/" 2>/dev/null || true
	rm -rf "$WORK"
}
trap cleanup EXIT
fail() { echo "$1"; import -window root "$SHOTS/failure.png"; exit 1; }
check() {
	(cd "$WORK/expected" && find . -type f) | while read -r file; do
		cmp "$WORK/expected/$file" "$FOLDER/$file" || exit 1
	done || fail "$1"
}
running() { pgrep -f "^$FOLDER/MASQPro" > /dev/null; }

unzip -q "$ZIP" -d "$WORK/expected"
cp "$ZIP" "$WORK/web/MASQPro-linux.zip"
# Without changes for Linux since the release, both programs are the same. Some bytes after the end make this one different.
printf 'update test' >> "$WORK/expected/MASQPro"
(cd "$WORK/expected" && zip -q "$WORK/web/MASQPro-linux.zip" MASQPro)
cat > "$WORK/web/update.json" <<END
{ "version": "999.0.0", "files": [ { "name": "MASQPro-linux.zip", "url": "http://127.0.0.1:$PORT/MASQPro-linux.zip", "md5": "$(md5sum "$WORK/web/MASQPro-linux.zip" | cut -c1-32)" } ] }
END
openbox 2> /dev/null &
python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$WORK/web" 2> /dev/null &
sleep 1

"$START" -u "http://127.0.0.1:$PORT/update.json" > "$WORK/output.txt" 2>&1 &
sleep 20
running || fail 'MASQPro did not start'
cmp -s "$WORK/expected/MASQPro" "$FOLDER/MASQPro" && fail 'The installed program is already the new one'
import -window root "$SHOTS/1-question.png"
# "Yes", at a fixed place of the window
window=$(xdotool search --onlyvisible --name "Masquerena's Club" | tail -n 1)
xdotool mousemove --window "$window" 461 366 sleep 1 mousedown 1 sleep 0.2 mouseup 1
sleep 20
import -window root "$SHOTS/2-updated.png"
running || fail 'MASQPro did not start again'
check 'The update did not install this file'
echo 'Updated'

# The launcher of the package must not put the old program back.
pkill -f "^$FOLDER/MASQPro"
sleep 2
"$START" >> "$WORK/output.txt" 2>&1 &
sleep 15
import -window root "$SHOTS/3-next-start.png"
running || fail 'MASQPro did not start the next time'
check 'The next start changed this file'
[ ! -e "$FOLDER/MASQPro.old" ] || fail 'The old program was not deleted'
echo 'Still updated after the next start'

# New defaults replace the settings of an earlier version once. What the player chooses afterwards stays.
SETTINGS=$FOLDER/config/system.conf
restart() { # Starts the game and closes it as a player does, so that it saves the settings.
	"$START" >> "$WORK/output.txt" 2>&1 &
	sleep 15
	import -window root "$SHOTS/$1.png"
	xdotool windowactivate --sync "$(xdotool search --onlyvisible --name "Masquerena's Club" | tail -n 1)" key alt+F4
	for _ in $(seq 20); do running || return 0; sleep 1; done
	fail 'MASQPro did not close'
}
setting() { grep -q "^$1 = $2" "$SETTINGS" || fail "$3: $(grep "^$1" "$SETTINGS")"; }
pkill -f "^$FOLDER/MASQPro"
sleep 2
sed -i '/^settingsVersion/d; /^dpi_scale/d; s/^scale_background.*/scale_background = 1/' "$SETTINGS"
echo 'dpi_scale = 2.000000' >> "$SETTINGS"
restart 4-new-defaults
setting dpi_scale 1.0 'The update did not change the UI scale'
setting scale_background 0 'The update did not change the background'
sed -i 's/^dpi_scale.*/dpi_scale = 1.500000/; s/^scale_background.*/scale_background = 1/' "$SETTINGS"
restart 5-own-choice
setting dpi_scale 1.5 'The UI scale of the player was lost'
setting scale_background 1 'The background of the player was lost'
echo 'New defaults only once'

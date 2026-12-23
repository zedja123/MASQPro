#!/bin/sh
# Starts MASQPro. The game writes its settings, decks and card lists next to its own files, so they are copied to the
# folder of the player on the first start and whenever the package brings another version. Existing settings are kept.
set -e
game="$(dirname "$(readlink -f "$0")")/game"
folder="${XDG_DATA_HOME:-$HOME/.local/share}/MASQPro"
if ! cmp -s "$game/version.txt" "$folder/version.txt"; then
	mkdir -p "$folder"
	keep="--exclude=./version.txt"
	for file in ./config/system.conf ./config/user_configs.json; do
		[ ! -e "$folder/$file" ] || keep="$keep --exclude=$file"
	done
	# $keep holds only the fixed names above. tar replaces a program that is running instead of writing into it.
	# shellcheck disable=SC2086
	tar -C "$game" $keep -cf - . | tar -C "$folder" --no-same-owner -xf -
	# Last, so that an interrupted copy starts again.
	cp "$game/version.txt" "$folder/version.txt"
fi
exec "$folder/MASQPro" -C "$folder" "$@"

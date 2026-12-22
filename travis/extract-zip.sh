#!/usr/bin/env bash
# Usage: extract-zip.sh <file.zip> [destination]
# GitHub's Windows images no longer ship unzip in Git Bash, but do have 7-Zip.

set -euo pipefail

ZIP=$1
DEST=${2:-.}

if command -v unzip > /dev/null; then
	unzip -uo "$ZIP" -d "$DEST" > /dev/null
elif command -v 7z > /dev/null; then
	7z x -y "-o$DEST" "$ZIP" > /dev/null
else
	"/c/Program Files/7-Zip/7z.exe" x -y "-o$DEST" "$ZIP" > /dev/null
fi

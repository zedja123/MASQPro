#!/bin/bash
# setup.sh <folder>: gets ygocarder (https://github.com/lauqerm/ygocarder, by lauqerm) and adds the drawing page
set -e
COMMIT=2f21484be2fe82eb486ff1a584c477d5400b4f5e
HERE=$(cd "$(dirname "$0")" && pwd)
if [ ! -d "$1/.git" ]; then
	git init -q "$1"
	git -C "$1" fetch -q --depth 1 https://github.com/lauqerm/ygocarder $COMMIT
	git -C "$1" checkout -q FETCH_HEAD
fi
[ -f "$1/node_modules/.yarn-integrity" ] || (cd "$1" && yarn install --frozen-lockfile --ignore-scripts)
cp "$HERE/draw.html" "$1/domain-draw.html"
cp "$HERE/draw.tsx" "$1/domain-draw.tsx"

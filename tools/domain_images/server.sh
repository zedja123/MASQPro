#!/bin/bash
# server.sh <folder>: draws the images into <folder>/images, with Docker and nothing else. See README.md.
set -e
PLAYWRIGHT=1.63.0
if [ "$1" != --inside ]; then
	mkdir -p "$1"
	cp "${BASH_SOURCE[0]}" "$1/server.sh"
	exec docker run --rm --name masqpro-cards --init --ipc=host --memory "${MEMORY:-1500m}" --cpus "${CPUS:-1}" $DOCKER_ARGS \
		-e BRANCH="${BRANCH:-master}" -e WORKERS="${WORKERS:-2}" -v "$(cd "$1" && pwd):/work" -w /work \
		"mcr.microsoft.com/playwright:v$PLAYWRIGHT-noble" bash /work/server.sh --inside
fi

update() { # update <repository> <branch>
	[ -d "$1/.git" ] || git init -q "$1"
	git -C "$1" fetch -q --depth 1 "https://github.com/zedja123/$1" "$2"
	git -C "$1" checkout -q -f FETCH_HEAD
}
update MASQPro "$BRANCH"
update BabelCDBZedja master
export NODE_PATH=/work/npm/node_modules
[ -d "npm/node_modules/playwright" ] || npm install --silent --prefix npm "playwright@$PLAYWRIGHT"
D=MASQPro/tools/domain_images
bash $D/setup.sh ygocarder
python3 $D/cards.py --cdb BabelCDBZedja/cards.cdb --out jobs.json
python3 $D/art.py --jobs jobs.json --out art | grep 'download'
# cards without art keep their usual image: not a failure
node $D/draw.mjs --ygocarder ygocarder --jobs jobs.json --art art --out images --workers "$WORKERS" --keep >draw.log || true
tail -n 30 draw.log
! grep -v -e ': Error: no art$' -e '^[0-9/]* *to draw$' -e '^[0-9]*/[0-9]*$' -e ' drawn, ' draw.log

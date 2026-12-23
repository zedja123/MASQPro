# Card images for Domain with 3 and 4 players

Draws the cards whose text changes for 3 and 4 players (`tools/domain_text`) with their new text. The client shows
these images only in Domain duels with 3 or 4 players.

The cards are drawn by [ygocarder](https://github.com/lauqerm/ygocarder), made by lauqerm. It isn't part of this
repository: `setup.sh` gets the version that `draw.tsx` was written for. The art comes from YGOPRODeck, which asks not to be
used as an image server: `art.py` downloads each picture once, and players never get images from there through this tool.

```bash
export NODE_PATH=$(npm root -g)     # where Playwright is
D=tools/domain_images
bash $D/setup.sh ../ygocarder
python3 $D/cards.py --cdb cards.cdb --out jobs.json              # or only some: ... jobs.json 35699 36591747
python3 $D/art.py --jobs jobs.json --out art
node $D/draw.mjs --ygocarder ../ygocarder --jobs jobs.json --art art --out images
```

- About 6,140 cards: 5 minutes with 4 workers, 700 MB. 22 alternate artworks have no picture yet and keep the usual image.
- Run the same commands after a change of the texts or of the database: only the cards that changed are drawn, and the
  images of older texts are removed.
- `draw.mjs` lists the cards that failed, such as the ones without art, and returns an error.
- The cards carry the mark "DOMAIN" where the set number is printed.

## File names

`<passcode>-<FNV-1a (32 bits) of the Domain text, in hexadecimal>.jpg`, for example `36591747-b2d4450a.jpg`. The client works
out the same name from the text it shows (`ImageDownloader::GetDomainPicName`), so that an image never shows another text
than the card panel. It therefore needs images made from the same texts as `gframe/domain_texts_data.inl`.

## Where the client looks

1. `pics/domain/` in the archives of `expansions`
2. `pics/domain/` in the game folder
3. the addresses of the type `domain` in `config/configs.json`: `{ "url": "https://.../{}.jpg", "type": "domain" }`, where `{}` is
   the file name. What it downloads is kept in `pics/domain/`.
4. the server of the ranked matches (`RANKED_SERVICE_URL`, or `rankedService` in `config/configs.json`): `<address>/cards/{}.jpg`
5. the usual image of the card

An address that doesn't answer within 5 seconds isn't asked again for 5 minutes, so that the usual images appear.

`"url": "default"` stands for the address the program was built with: `./premake5 ... --domain-pics="https://.../{}.jpg"`.

## On the server

`server.sh <folder>` draws the images on a machine that only has Docker, and draws again what changed when it is started
again. It takes the texts from the master branch and the cards from BabelCDBZedja. It needs about 6 GB of disk, and 45 minutes
the first time (`CPUS=2 WORKERS=2 MEMORY=2500m` is faster). The web server gives out `<folder>/images` as `/cards/`. Images of older texts stay, for the players who have an older client.

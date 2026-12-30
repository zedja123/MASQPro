# HD card pack

The client has the option "HD card images" (Settings, Graphics), off by default. With it, official cards are shown from
`pics/hd`, and a missing one is downloaded from `<server of the ranked matches>/hd/<passcode>.jpg`. The button
"Download all HD cards" downloads the whole pack, one file at a time. Nothing of the pack is part of the game files.

Pictures of expansions, repositories and archives still come before the HD ones. A picture that is only in `pics` is
replaced by the HD one while the option is on. A card without an HD image keeps its usual picture.

Other addresses can be added in `config/configs.json`: `{ "url": "https://.../{}.jpg", "type": "hd" }`.

## Server

The images come from YGOPRODeck, which asks apps to keep their own copy. On the server:

    python3 fetch.py ~/server/hd

It takes about an hour and 2.2 GB, and can be run again to get the new cards. A second argument limits the number of
images, to try it. The web server of `util/vps/masqpro` in Multirole serves the folder at `/hd/`.

# Boss duels

1 to 4 players against a boss: a bot of the server with a deck of its own, on a Multirole server with the accounts service.

- **Rules of the boss**: one Skill card in its deck, `c279000001.lua` of ZedjaCustomCards. Tests: `tests/boss/boss_test.py`.
- **1 player**: an ordinary duel. **2 to 4 players**: the table of the 3 and 4-player Domain (`domain/multiplayer_stage2.md`,
  `domain/multiplayer_stage4.md`) with the duel flag `DUEL_BOSS` as well. Tests: `tests/boss/team_test.py`.
- **Rooms and the bot**: `docs/bots.md` and `docs/multiplayer.md` in Multirole.

## Engine, with DUEL_BOSS and 3 to 5 seats

- The boss always has seat 1, the players seats 0, 6, 7 and 8. The fifth seat (`SEAT_FIFTH`) exists only here:
  `OCG_MultiplayerOptions::team5`, and `MSG_FIELD_DISABLED` has 16 more bits. The boss has a turn after each player. The first turn has no draw, and
  the first Battle Phase is that of the last player in the first round.
- The players are allies: "your opponent" is the boss, for the boss it is one of the players, chosen like in Domain. Cards that say
  "all", "each player" or "on the field" also mean the allies.
- Only the boss can be attacked by the players. Nobody shares the Extra Monster Zones.
- `team2` of the duel's options has the LP of the boss, 8000 for each player.
- `MSG_WIN` is 0 for the players together and 1 for the boss. A player who is out leaves the duel, and the others go on.

## Client

- **Hosting**: "Boss duel" in the window of the host, only with a server where the player is signed in with their account. It fixes
  the rules that the server asks for, and takes them back when it is not ticked any more (`Game::SetBossDuel`).
- **Room**: the last place is for the boss. "Choose a boss" lists those of the server (`ranked.cpp`).
- **Duel**: the big field shows the boss, the allies are on the small boards, up to three of them. `dInfo.IsAlly(view)`, `IsBoss(view)`, `StartLP(view)`.
- Strings 7228 to 7240.

# Multiplayer Domain, stage 2: full engine

Date: 2026-12-22. Rules: Domain rulebook 1.4 and `multiplayer_rules.md`. Engine and replay file format only;
server (stage 3), client (stage 4) and online tests (stage 5) come later. Everything was tested without a screen.

## Results, on the finished engine

| Check | Result |
|---|---|
| Two-player duels against the engine of master | 200 random duels (100 with Domain rules), 0 different |
| Two-player Domain tests | 44 of 44 |
| Seats, turns, chains, zones | 10 of 10 |
| Elimination | 23 of 23 |
| Cards with 3 and 4 players | 80 of 80, among them the 24 of the rulebook and the 36 chosen beforehand |
| Random duels with 3 and 4 players | 700, none with a crash, a script error or a difference when repeated from its log |
| Memory checker (AddressSanitizer) | 60 duels on the final version, about 500 before; clean |

Random duels find crashes and errors, not wrong rulings. Only the 80 card tests check the right result.
The earlier 900 duels had 2 script errors; both were fixed as general rules and their duels now pass.

## What was added

- **Elimination** (`ocgcore/elimination.cpp`): a player who lost finishes the current turn as if only passing;
  later turns are skipped. Their cards leave the duel. `OCG_DuelRemovePlayer` does the same for a player who
  surrenders or disconnects; `MSG_ELIMINATED` (213) tells the client.
- **Durations**: "until your next turn" lasts through the turn of every other player.
- **Limits of stage 1**: player numbers inside other values (Droll & Lock Bird), Normal Summons to an
  opponent's field ask which one, Creature Swap moves the cards together.
- **Rules**: written by `tools/seat_rules.py` from text and script. No script was changed. Testing every card
  (`multiplayer_ground.md`) raised the number from 737 scripts to 1,536 of 13,541; the few cards that text and script
  can't settle are in the tool's `CORRECTIONS` list. New in this stage, among others:
  - "cannot target monsters you control for attacks" protects only the monsters of that player (26 cards);
  - numbered values of a script that aren't one value for each player (4 cards).
- **Replays** (`gframe/replay.*`): flag `REPLAY_MULTIPLAYER` (0x800) and header version 2, which older clients
  refuse. The first team lists every player in seat order. Entries: `[1][length u16][data]` for a response,
  `[2][seat][reason]` for a player who left. After a player who was being asked leaves, that question has no
  response. Nothing writes these files yet (stage 3) and the client can't play them yet (stage 4).
- **Repeatable duels**: effects are ordered by creation, not by memory address.

## Faults found that aren't about 3 and 4 players

- From stage 1, never in master: Contact Fusions could not be cancelled, also with two players. Fixed.
- Three old memory faults and an endless loop of the engine. Fixed.
- Official scripts that fail the same way with two players, not changed: 79997591, 84899094, and 45508030
  (passes a wrong parameter; the engine now ignores it).

## Known limits

- Summoning Curse (61650133): the chosen opponent banishes, not the controller of each monster.
- 24088928 and 90488465: cards placed on the bottom of the Deck are counted over all opponents together.
- BIG Win!? (84677654) and Black Garden (the player who gets the Token; ATK can be halved twice).
- When a player is eliminated, their cards don't cause "leaves the field" effects.
- The tool lists 8 effects whose text and script disagree in a way it can't settle (`--report`).

## Readings the rulebook doesn't settle

- "Your opponent's monsters cannot target monsters for attacks, except ..." with no "you control" is read
  literally: it also protects the monsters of the other players.

## Loading

`seats.lua` and `seat_rules.lua` must be served with the other script files, by server and client. The engine
reports an error if they are missing.

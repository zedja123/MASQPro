# Multiplayer Domain: every official script tested against the rulebook

Date: 2026-12-23. Rules: Domain rulebook 1.4 and `multiplayer_rules.md`. Tools in `tests/domain/`:

| File | What it does |
|---|---|
| `ground.py`, `ground.lua` | Level 1: plays each card on tables made for it, until every function of its script ran |
| `scopes.py`, `card_text.py` | Level 2: compares whom each effect reached with what the card text says |
| `seat_cards.py ground` | Exact tests of the faults found this way |

## Results
| Run, with official OCG/TCG cards | Result |
|---|---|
| Level 1, 4 players | 13,436 cards in 54,275 duels. 83,262 of 90,174 script functions ran (92.3%), 10,225 cards completely. 41 cards with errors: faults of the scripts themselves, of the test, or fixed |
| Level 1, 3 players | 2,499 cards, no error that doesn't also happen with 4 or 2 players |
| Level 1, compared with 2 players | 255 cards did less with 4 players, and each was read: chance or shorter duels, except three general faults, all fixed |
| Level 2, 4 players | 13,436 cards, 144,425 resolved effects. 9,618 cards with something to compare: 172,926 comparisons agree, 216 didn't and were read one by one |
| Level 2 again, finished rules | 2,672 cards: every card with a rule and 1,200 others at random. 74 findings, read: false alarms or the limits below |
| Exact tests | 163 in `seat_cards.py`, all pass. Every example of the rulebook about effects and players has one |
| 2-player duels | 240 random duels give the same result as with the core before this work |

The level 1 and 2 runs of all cards came before the last fixes. After those, only the cards they touch ran again (350 in
the last round). 3,818 cards have no text that level 2 can compare, or none of their effects resolved in the runs: for
them only level 1 says something.

## What the levels prove, and what they don't

- **Level 1**: the script runs without a crash, a script error or an endless loop. It says nothing about rulings.
- **Level 2**: the effect reached the right players ("your opponent", "each player", "on the field"). It doesn't check
  amounts, order or timing. Text it can't read is counted as "not checked", never as passed.
- The checks were proved by switching rules off on purpose: without the rules of
  `seat_rules.lua`, 64 of the 163 exact tests fail. Level 2 is weaker: of 337 cards with a rule and something to compare,
  it noticed 66. The others need a certain situation, or their rule is about who decides or what is counted. So "no
  finding" on level 2 is a good sign, not a proof.

## Faults found and fixed, all as general rules

The number of scripts with a rule in `seat_rules.lua` grew from 737 to 1,536. The faults were in these groups:

- effects that act on an opponent but only show it while resolving: the opponent is declared on activation;
- parts after "then" or in a later phase: the opponent is chosen when that part applies;
- "each player" and "both players": every player, also for Decks, targets, refusals and delayed parts;
- "each field", "both GYs": one from every field;
- comparisons and counts: LP differences add up, one card of each player is compared at once;
- columns, zones and Extra Monster Zones: only the player in front;
- conditions: any opponent who meets them, every opponent for "both players", and an effect on "your opponent's" cards
  applies only to the opponents who meet the condition;
- "by your opponent" and "owned by your opponent" were not recognised while no opponent was chosen;
- "your next/3rd Standby Phase", "until the end of your opponent's next turn": counted in the turns of the right player;
- "during your opponent's turn": about the turn player;
- three memory faults in the engine, found with AddressSanitizer.

## Official scripts with faults of their own

They fail the same way with two players, or would. The scripts were not changed.

| Passcode | Card | Line | Fault |
|---|---|---|---|
| 79997591 | Doble Passe | 25 | direct attack: the attack target is used without checking that there is one |
| 84899094 | World Chalice Guardragon | 37 | a targeting effect that has no targets yet: their list is used without a check |
| 59385322 | Core Blaster | 50 | the previous equip target is used without checking that there is one |
| 96378317 | Tri-Brigade Rendezvous | 37 | the filter for a new target is called without the effect it needs |
| 20714553 | Endymion, the Crescent Magistus | 76 | `chck` instead of `chkc` in the check of a new target |
| 93172951 | Clown Crew Meteor | 75 | the target is used without checking that there is one |
| 3743515 | Steamed Sabersaurus | 60 | direct attack: the monster is used without checking that there is one |
| 60921537 | Dogmatikamacabre | 26 | calls `Group.NewGroup`, which does not exist |
| 70913714 | Old Entity Hastorr | 76 | the previous equip target is used without checking that there is one |
| 21208154 | The Wicked Avatar | 98 | uses an effect that was already deleted |
| 14291024 | Gradius' Option | 69 | nothing selected: the card is used without a check |
| 45508030 | Possessed Destiny | 37 | `IsCanBeSpecialSummoned` has the player twice, so its other values are in the wrong place |
| 58242947 | Junk Collector | 45 | the copied Trap runs without its target; so does any Trap that expects one, such as Lost Wind |

`proc_equip.lua:63` (all Equip Spells) has the same problem: the target is used without checking that there is one.

## Known limits

- Cards that would need a script of their own to be exact with more than two players: Dice Dungeon, Number 67: Pair-a-Dice
  Smasher, House Duston, Stand-Off, Black Garden, Megamorph, Unstable Evolution, Trickstar Light Stage, Darklord Nergal.
- Black Dragon Ninja: if it banished monsters of several opponents, only those of one chosen opponent come back.
- Effects that copy another effect use the rule of the copying card, not of the copied one.
- Totem Dragon and Kewl Tune Track Maker can search for materials for minutes with many cards on the table; with 2 players too.

## Running it again after a card update

```bash
cd tests/domain
python3 build_core.py
python3 ground.py run l1.jsonl --cards new_cards.txt && python3 ground.py report l1.jsonl
python3 scopes.py run l2.jsonl --cards new_cards.txt && python3 scopes.py report l2.jsonl
```

`GROUND_THIN=1` uses fewer cards, for the few whose searches for materials take too long.

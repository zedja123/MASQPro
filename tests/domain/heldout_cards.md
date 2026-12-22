# Separate card set for the multiplayer engine trial

Chosen on 2026-12-22, before writing the tool that classifies cards and before running any of these
cards with more than two players. They stand in for future cards: no rule may be written for one of
them. If a rule has to change because of a card here, that card counts as a failure of the first
attempt in the report, even if it passes afterwards.

Expected results follow the table "How your opponent is read" of the approved design (rulebook 1.4).

| Card | Passcode | Expected with 4 players |
|---|---|---|
| Harpie's Feather Duster | 18144506 | Choose an opponent on activation; only their Spells/Traps |
| Lightning Vortex | 69162969 | Choose an opponent on activation; only their face-up monsters |
| Fissure | 66788016 | Choose an opponent on activation; lowest ATK among theirs |
| Ookazi | 19523799 | Choose an opponent on activation; 800 damage to them only |
| Just Desserts | 24068492 | Choose an opponent on activation; damage counts their monsters only |
| Change of Heart | 4031928 | Take control of one monster of any one opponent until the End Phase |
| Snatch Steal | 45986603 | Equipped monster's former opponent gains 1000 LP, not everyone |
| Time Seal | 35316708 | Choose an opponent; only they skip their Draw Phase |
| Swords of Revealing Light | 72302403 | Continuous: no opponent can attack |
| Burden of the Mighty | 44947065 | Continuous: monsters of every opponent lose ATK |
| Magic Cylinder | 62279055 | The attacking player takes the damage |
| Sakuretsu Armor | 56120475 | The attacking monster, whoever attacks |
| Solemn Judgment | 41420027 | Can negate the summon of any player; pays half LP |
| Ash Blossom & Joyous Spring | 14558127 | Can answer any player |
| Maxx "C" | 23434538 | Draws for the Special Summons of every opponent |
| Droll & Lock Bird | 94145021 | Can answer any opponent's search; locks every player |
| Reasoning | 58577036 | Choose which opponent declares the Level, on resolution |
| Question | 38723936 | Choose which opponent guesses, on resolution |
| Hand Destruction | 74519184 | Each player sends 2 and draws 2 |
| Card Destruction | 72892473 | Every player discards their hand and draws the same number |
| Morphing Jar | 33508719 | Every player discards their hand and draws 5 |
| Gorz the Emissary of Darkness | 44330098 | Works for damage by any opponent |
| Gameciel, the Sea Turtle Kaiju | 55063751 | Tribute a monster of any one opponent, summon to that opponent's field |
| Exchange | 5556668 | Each player takes a card from the hand of the next player |

## Result of the first attempt (tool and rules of commit a576dd0)

17 of 24 as expected. The other 7:

| Card | What happened | Fix, for every card |
|---|---|---|
| Time Seal | The effect ended in the turn of another opponent | "Opponent's turn" in a duration means the turn of the chosen opponent |
| Maxx "C" | Asked for an opponent, although it is about all of them | The tool no longer reads functions that run later as part of the operation |
| Hand Destruction | Asked for an opponent | The tool reads "turn player and the other player" as both players |
| Card Destruction | Each opponent drew the sum of the cards of all opponents | Effects that do the same for both players run once for each player |
| Gameciel | Summoned to the field of the next player, not of the chosen one | The player chooses the opponent whose field gets the monster |
| Droll & Lock Bird | Can't answer players 3 and 4 | None yet: the script keeps a player number inside the value of an event (about 12 scripts do this) |
| Snatch Steal | Each opponent gains 1000 LP in their own Standby Phase | None: this is what the text says, "each of your opponent's Standby Phases". The expected result above was a guess, not a ruling |

After those fixes: 22 of 24.

## Second set

Drawn at random (seed 20261222) from the 2,536 official cards whose text mentions an opponent or each
player and is shorter than 330 characters; the first 12, none left out. Written before running any of
them, with the rules as they were after the first set.

| Card | Passcode | Expected with 4 players |
|---|---|---|
| Edge Hammer | 84361420 | Choose an opponent on activation; one of their monsters; damage to them only |
| Weather Report | 72053645 | Choose an opponent on activation; only their Swords of Revealing Light |
| Kachi Kochi Dragon | 69069911 | Second attack after destroying a monster of any opponent |
| Ancient Gear Beast | 10509340 | No opponent can activate Spells/Traps when it attacks |
| X-Saber Pashuul | 23093604 | 1000 damage in the Standby Phase of every opponent |
| Winda, Priestess of Gusto | 54455435 | Works for the attack of any opponent |
| Flip Flop Frog | 81278754 | Choose an opponent on activation; only their monsters |
| Sky Cavalry Centaurea | 36776089 | Returns the battled monster, of any opponent |
| Gaia Soul the Combustible Collective | 51355346 | Piercing damage to the attacked player only |
| Poseidra, the Atlantean Dragon | 47826112 | Spells/Traps of every field; the monsters of one opponent, chosen on activation, lose ATK |
| Dragon's Fighting Spirit | 95697223 | Choose an opponent on activation; counts their monsters only |
| Dark End Dragon | 88643579 | One monster of any one opponent |

Result: 11 of 12 at the first attempt. Poseidra asked for an opponent when paying its cost, which
has nothing to do with them; fixed for every card (a cost never makes an effect ask). Then 12 of 12.

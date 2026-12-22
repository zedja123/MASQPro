# Multiplayer Domain, stage 1: result of the engine trial

Date: 2026-12-22. Rules: Domain rulebook 1.4 and `multiplayer_rules.md`. Everything was tested without a
screen; server and client are not part of this stage. The limits below are as they were then; see
`multiplayer_stage2.md` for the current state.

## Result: passed

| Criterion | Result |
|---|---|
| Two-player duels unchanged | 20 of 20 recorded duels identical, 44 of 44 Domain tests |
| Seats, turns, chains, zones, direct attacks with 3 and 4 players | 10 of 10 |
| The 24 cards traced from the rulebook | 24 of 24 |
| First separate set (24 cards chosen beforehand) | 17 at the first attempt, 23 after general fixes (one expected result was corrected) |
| Second separate set (12 cards drawn at random, after those fixes) | 11 at the first attempt, 12 after one more general fix |
| Random duels with 3 and 4 players | last run: 900 duels, 1 with a script error |
| Engine functions missing from the translation file | none (`tests/domain/seat_functions.py`) |

No card script was changed and no rule names a card by hand. The details of both sets are in
`tests/domain/heldout_cards.md`.

## How it works

- `ocgcore/seats.lua`: translation, loaded only with more than two players.
- `tools/seat_rules.py`: reads card texts and scripts, writes `ocgcore/seat_rules.lua`. Only 682 of 13,541
  scripts need a rule; the rest work from how the script uses "my opponent".
- Rules: opponent declared on activation; everyone; around the table (Creature Swap); battled opponent;
  one counter for the whole duel.

## Known limits

- About 12 scripts keep a player number inside another value (Droll & Lock Bird). They can miss players
  3 and 4. The tool lists them.
- Random duels find errors, not wrong rulings. Only the cards above were checked for the right result.
- In Creature Swap the cards move in pairs, one after the other, so a card can count as changing control
  twice. The final positions are right.
- A Normal Summon to the field of an opponent uses the next player instead of asking. Special Summons ask.
- Losing players are not removed yet: the duel only ends when one player is left (stage 2).

## Left for stage 2

Elimination, the known limits above, the texts and scripts that don't agree (listed by the tool), and
replays and saved messages with four seats.

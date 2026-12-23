# Card texts for Domain with 3 and 4 players

`domain_text.py` rewrites the player words of official card texts, such as "your opponent". Rules write the texts they
know; `edits.json` holds the ones written by reading the card, with the reason. It never changes the official database.

- Wording: approved by Miguel on 2026-12-23, see the top of `domain_text.py`.
- `trial.txt`: the 100 cards of the trial. Nothing else has been reviewed.
- The client doesn't show these texts yet.

```bash
python3 tools/domain_text/domain_text.py check --cdb cards.cdb --cards tools/domain_text/trial.txt --rules ocgcore/seat_rules.lua
python3 tools/domain_text/domain_text.py build --cdb cards.cdb --cards tools/domain_text/trial.txt --out domain-texts.cdb
```

`check` reports leftover "your opponent", changes beyond player words, "that opponent" without an opponent before it,
and choices made at another time than in the rules of the engine. A finding is something to read, not always an error.

## Durations

| Printed | Written |
|---|---|
| "your opponent's next turn", and the effect already involves an opponent | "that opponent's next turn" |
| nobody is involved | "the next opponent's turn" |
| the same, usable in an opponent's turn, and "next" isn't printed | "... (or this turn, if it is an opponent's)" |
| "your opponent's 3rd End Phase" | "the 3rd End Phase of the next opponent to take a turn" |

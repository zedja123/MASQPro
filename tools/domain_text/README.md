# Card texts for Domain with 3 and 4 players

Rewrites the player words of official card texts, such as "your opponent". It never changes the official database.

- `rules.py`: writes a text sentence by sentence and files the card under groups of similar effects ("later part",
  "protection (every opponent)" ...). All 6,937 cards that mention other players get a text; about 6,150 change.
- `edits.json`: cards read one by one, with the reason. `"on": "rules"` means the edits correct the text of `rules.py`,
  otherwise they start from the official one.
- `domain_text.py`: shows, checks and builds the texts, and lists the groups.
- Wording: approved by Miguel on 2026-12-23, see the top of `domain_text.py`.
- `trial.txt`: the 100 cards of the trial, reviewed by Miguel. The other texts were read, not reviewed.
- The client shows these texts in 3 and 4-player duels (`Game::ShowCardInfo`). They are built into the program:
  `gframe/domain_texts_data.inl`. A card whose official text has changed since keeps its official text.

```bash
python3 tools/domain_text/domain_text.py check --cdb cards.cdb --cards all --rules ocgcore/seat_rules.lua
python3 tools/domain_text/domain_text.py build --cdb cards.cdb --cards all --out domain-texts.cdb
python3 tools/domain_text/domain_text.py build --cdb cards.cdb --cards all --out gframe/domain_texts_data.inl
python3 tools/domain_text/domain_text.py groups --cdb cards.cdb
```

Write `gframe/domain_texts_data.inl` again after every change of the texts. `tests/domain/client/domain_texts_test.cpp`
compares it with the texts of this tool.

`check` reports leftover "your opponent", changes beyond player words, "that opponent" without an opponent before it,
and choices made at another time than in the rules of the engine. A finding is something to read, not always an error.

## Durations

| Printed | Written |
|---|---|
| "your opponent's next turn", and the effect already involves an opponent | "that opponent's next turn" |
| nobody is involved | "the next opponent's turn" |
| the same, usable in an opponent's turn, and "next" isn't printed | "... (or this turn, if it is an opponent's)" |
| "your opponent's 3rd End Phase" | "the 3rd End Phase of the next opponent to take a turn" |

## Who is meant when the text doesn't say

| Printed | Written |
|---|---|
| protection "from your opponent's effects", "cannot activate in response" | "your opponents", also after an activated effect (manual p. 18) |
| the condition is a battle and names no opponent | "that opponent": the one it battled (manual p. 16) |
| battle damage you would have taken | "that opponent" takes it: the one it battled |
| "this card's column", "in the same column" | "the opponent in front of you" (manual p. 11) |
| "each player ... their opponent's hand / GY" | "the next player's" (manual p. 14) |
| "your opponent wins the Duel" | "you lose the Duel" (manual, Relay Soul) |

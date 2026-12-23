# Multiplayer Domain: every official script tested against the rulebook

Date: @DATE@. Rules: Domain rulebook 1.4 and `multiplayer_rules.md`. Tools in `tests/domain/`:

| File | What it does |
|---|---|
| `ground.py`, `ground.lua` | Level 1: plays each card on tables made for it, until every function of its script ran |
| `scopes.py`, `card_text.py` | Level 2: compares whom each effect reached with what the card text says |
| `seat_cards.py ground` | Exact tests of the faults found this way |

## Results
@RESULTS@

## What the levels prove, and what they don't

- **Level 1**: the script runs without a crash, a script error or an endless loop. It says nothing about rulings.
- **Level 2**: the effect reached the right players ("your opponent", "each player", "on the field"). It doesn't check
  amounts, order or timing. Text it can't read is counted as "not checked", never as passed.
- The checks were proved by switching rules off on purpose: @MUTATION@

## Faults found and fixed, all as general rules

@FAULTS@

## Official scripts with faults of their own

They fail the same way with two players, or would. The scripts were not changed.

@OFFICIAL@

## Known limits

@LIMITS@

## Running it again after a card update

```bash
cd tests/domain
python3 build_core.py
python3 ground.py run l1.jsonl --cards new_cards.txt && python3 ground.py report l1.jsonl
python3 scopes.py run l2.jsonl --cards new_cards.txt && python3 scopes.py report l2.jsonl
```

`GROUND_THIN=1` uses fewer cards, for the few whose searches for materials take too long.

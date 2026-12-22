# Domain Format v1.4: multiplayer rules digest

Transcribed from the rulebook PDF (pages 11-20). `domain_rules.md` covers deck building and the Deck
Master Zone; this file covers what only matters with 3+ players. The PDF itself is not in the repository.

## Table and turns
- Players sit around a table. Only the player in front of you (if any) counts for shared Extra Monster
  Zones, Link Arrows, columns (Mekk-Knight Purple Nightfall counts only those). When a player leaves,
  nobody moves: fields never turn to face a new opponent.
- 5 cards each. Everyone draws on their first turn (only a 2-player game skips the first player's draw).
- Turns go clockwise. The player going last in the rotation gets the first Battle Phase of the game.
- Chain responses follow turn order: A activates, then B, C, D may respond; if C activates, D is next,
  then A, then B. When nobody else activates, the chain resolves.

## Removing a player
- Their unresolved chain links are removed without resolving (Secret Barrel reduces A to 0 LP while A's
  Compulsory Evacuation Device is on the chain: it does not resolve).
- Cards they own leave the game, wherever they are, except Tokens (a Token they gave stays).
- Cards they control but others own go back to the owner's corresponding zone, or to the GY if there is no
  room. This cannot be responded to.
- "You still go through that player's turn as if they were only passing priority and moving to their next phases"
  (page 13); others can activate effects in it. The example is a player who loses during their own Battle Phase:
  Main Phase 2, End Phase, then the next player's turn. The page does not say whether
  their LATER turns also happen (the Team Battle order below skips them). Decided by Miguel, 2026-12-22: the
  current turn is finished this way and all later turns are skipped.
- Effects that already resolved keep applying (Eradicator Epidemic Virus). Lingering durations tied to their
  turn last as if they were still playing (Heat Wave).

## Team Battle (optional mode, out of scope for now)
- 8000 LP each; a team wins when only its members remain. Teammates still count as opponents for effects and
  attacks. Turns alternate teams (A1 B1 A2 B2...; if A1 is out: B1 A2 B2 A2 B1 A2). The last player of the
  last team gets the first Battle Phase.

## Card wording
- "Neither player" = no player (Archlord Kristya).
- "Each/both players" = all players (Dark World Dealings, Zaborg the Mega Monarch). When resources pass
  between players, each acts on the next player in turn order: Dragged Down into the Grave (A picks from
  B's hand, B from C's, C from D's, D from A's), Creature Swap (A gives to B, B to C, C to D, D to A),
  Exchange, Gift Exchange.
- "Each field / both GYs" = all of them (Ret-time Reviver Emit-ter needs a monster on every field; Tribute
  Burial; Fossil Fusion's protection). If a number of cards is targeted or summoned across fields, one must be
  on the activator's field and the other on a chosen opponent's (Interrupted Kaiju Slumber, Centur-Ion
  Primera Primus).
- "All / any on the field" = every player's field (Dark Hole, Heavy Storm, Torrential Tribute; Masterflare
  Hyperion and Doomking Balerdroch can pick any player's card, their own included).

## "Your opponent"
- Condition that does not affect an opponent: one opponent meeting it is enough (Cyber Dragon, Odd-Eyes Advent).
- Condition of a card that then applies a continuous or trigger-like effect: uses those rules (Appropriate: any
  opponent's draw outside their Draw Phase; Minor Goblin Official: activate when an opponent has 3000 LP or
  less, then each opponent takes 500 in their own Standby Phase).
- Only a decision by the opponent is needed: "an opponent", chosen on resolution (Intimidating Ore - Summonite,
  Painful Choice).
- The activation needs an opponent's action or resource and affects them: "that opponent". If several
  qualify, declare which on activation. Mirror Force = the attacker (they need not attack you); Nibiru = the
  player who summoned 5+, but it Tributes monsters on all fields; Lazion = an opponent it battled, your choice if
  several. Attacking your own monster through a redirect (Attack Guidance Armor) still counts as battling the
  original target; Blue-Eyes Chaos MAX then still damages that player.
- Otherwise the effect gains "Target an opponent" and affects only them (Raigeki, Trishula; Dangerous Machine
  Type-6 targets each time, before the roll).
- Continuous effects apply to all players or all opponents (Skill Drain, Destiny HERO - Plasma, Ultimate
  Conductor Tyranno, Diffusion Wave-Motion, Rune-Eyes Pendulum Dragon, Dark Magic Expanded, Borreload Dragon). With
  a condition, to each opponent meeting it (Aromage Bergamot, Psychic End Punisher).
- "Your opponent wins the Duel" = "you lose the Duel" (Relay Soul).

## Named cards
- Evilswarm Exciton Knight: in your Main Phase choose (not target) an opponent with more cards; in an opponent's
  Battle Phase it must be that opponent. All other cards on all fields are destroyed; that opponent takes no damage.
- Book of Eclipse: flips all fields; in the End Phase choose one opponent (with face-down monsters if possible) to
  flip up and draw. Others stay face-down.
- Arcana Triumph Joker: 500 ATK per card in all hands; its Ignition Effect targets one opponent.
- Ojama King: the 3 zones must be the same opponent's. Similar: Guardian Chimera, Trishula, Chengying.
- Mystic Mine: each opponent with more monsters than you is locked; if at least one opponent has fewer than
  you, you are locked; it destroys itself when all players control the same number.
- Bystial Dis Pater: targets any player's banishment; second effect: your Deck = destroy the monster, the
  activating opponent's Deck = negate, any other Deck = nothing.

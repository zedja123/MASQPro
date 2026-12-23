# Multiplayer Domain, stage 4: client

Date: 2026-12-23. Rules and engine: `multiplayer_rules.md`, `multiplayer_stage2.md`. Server: `docs/multiplayer.md` in
Multirole. Online tests with real players are stage 5.

## What the client does

- **Table**: your board and one opponent at full size, the others small on the right. Clicking a board, or having to
  select on it, shows it at full size. LP, hand size and whose turn it is are always visible for everyone.
- **Rooms**: hosted on a Multirole server only, with a Domain list; 2, 3 or 4 players, single duels, free-for-all.
  LAN games stay with two players.
- **Choosing an opponent**: a window with the players that the effect can apply to. Everyone sees who was chosen
  (`HINT_OPPONENT`, 206).
- **Leaving**: surrender, time-out and disconnection only remove that player. Their board stays empty and grey; they may
  watch, with public information only.
- **Card texts**: the panel shows the Domain text of the card (`tools/domain_text`), in English, and says so below it.
  The deck editor and two-player duels show the official text.
- **Replays and spectators**: replays show every hand; the seat at the bottom can be changed.

## How it is built

- The server's seats are 0, 1, 6 and 7. `LocalPlayer(seat)` gives the *view* (0 is the bottom of the screen, up to
  `MAX_VIEWS`) and `CorePlayer(view)` the seat. With two players both are what they always were.
- `dInfo.front_view` is the opponent at full size. `dField.next_front_view` asks for a change; the drawing thread does it.
- `gframe/table_view.cpp` draws the small boards. Strings 7120 to 7127.
- `seats.lua` and `seat_rules.lua` have to be served with the scripts.
- The protocol version stays the same, so other servers still accept the client.

## Results

| Check | Result |
|---|---|
| Client's table against the engine (`tests/domain/client/table_test.py`) | 37 replays, 120 tables seen from every seat, 0 differences |
| Two-player Deck Master test of the client | passes |
| On screen, on Linux with a Multirole server and automatic opponents | hosting, lobby, spectating 4 players, a whole 3-player duel, replay, a two-player duel |
| Two-player random duels, engine before and after | 410, 0 different (60 of them on the final version) |
| Card tests with 3 and 4 players | 188 of 188 (`seat_cards.py`) |
| Server test | 36 runs, 0 problems |

`table_test.py` needs replays of `test/multiplayer/server_test.py` (Multirole).

## Engine changes of this stage

- "Destroyed by an opponent's card", "each time your opponent takes damage", when the script only says "it wasn't me"
  (`rp~=tp`, `ep~=tp`): the opponent is who did it. The engine runs the condition again as if the player had done it;
  if it then fails, it was about that opponent (`effect::opponent_in_condition`). Star Mine, Trickstar Black Catbat and
  every script written like them.
- "If there are 2 cards in the Field Zones" is 2 or more (ruling of 2026-12-23, rule `two_or_more`): both Vaylantz Worlds
  and Jungle Dweller, whose scripts compare the number with 2.
- Rules: a message to the opponent on activation doesn't declare them, so Duel Academy asks on activation. "The target
  changed hands" doesn't involve an opponent, so Rank-Up-Magic Zexal Force asks nobody. 20 cards changed.
- Comparing the Domain card texts with the engine showed 13 more cards that didn't follow the recorded rulings. The rules
  that fix them also cover 9 similar cards:
  - `look_ahead`: a target function that only looks at the opponent's cards doesn't choose one when the opponent first
    appears after "then" (Storm, Runick Tip, Runick Slumber, Alpha, Dogmatikamacabre, Shaddoll Schism). The engine keeps
    the choice open (`seat_rule::LATER`). Centur-Ion Primera Primus, "(1 on each field)", is chosen at the same point.
  - The opponent the effect is about from the start is asked on activation (Endless Decay, Contact with the Aquamirror,
    Dream Mirror Hypnagogia).
  - `add_up`, `lp_difference`: differences with each opponent add up (Cursed Bride Doll, Generation Next).
- Rulings 15 to 22 (2026-12-23):
  - Battle effects are about the opponent battled, also when the player attacks (`field::battled_opponent`). "When a monster
    declares an attack" can be a battle between others, so an opponent is chosen (rule `anyone`, `seat_rule::ANYONE`).
  - Protections for the turn hold against every opponent (`without_protections` in `tools/seat_rules.py`): Dust Storm of
    Gusto, Hippo Carnival, Ancient Gear Gadget and similar cards ask nobody.
  - "Each time ...", also when the script activates it by itself, affects every opponent (rule `each_opponent`): Forced
    Requisition, Light Spiral, Genex Solar, Grave Ohja, Exxod, Witch Doctor of Sparta.
  - "Your opponent's first ... that resolves each turn" is counted once for each opponent (`resolving`): Magician's Left and
    Right Hand, Goddess Bow, Angelica's Angelic Ring, Grand Spiritual Art - Ichirin.
  - Yu-Jo Friendship asks one opponent; Mystical Refpanel any other player, the one who uses it included
    (`MSG_SELECT_OPPONENT` can list the player who answers); Performage Trapeze High Magician asks for each damage.
  - Hero Spirit is about the opponent who destroyed the "Elemental HERO" monster in battle this turn.
  - Small Scuffle is with the player in front (one column). House Duston Summons to every field, the same number to each.
  - Icejade Gymir Aegirine banishes cards of the player whose activation it answers, and asks nobody.
  - Summon Reactor ・SK counts the first Summon on the side of each opponent (ruling 23).
- "Each player ... their opponent's GY" is the GY of the next player (manual p. 14): Soul Demolition
  (`around_targets`) and Exchange of Despair and Hope (`around`). Dice Jar compares all rolls (`highest_roll`).
- "Its controller's opponent" (Angel of Blue Tears, Ebisu Shinsen Matsuri) is one opponent of that player, chosen by the
  player of the effect when the monster is targeted (`chooses_their_opponent`, `their_opponent`).

## Not tested

- Windows, macOS and Android on screen (the automatic builds cover compiling only), sound, and touch screens.
- Real people on real connections, and a direct attack with several opponents without monsters, on screen.
- Siding and matches: these rooms are single duels.

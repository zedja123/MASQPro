#!/usr/bin/env python3
"""A player who lost leaves the duel and the others go on (3 and 4 seats, official scripts unchanged).

  python3 tests/domain/seat_elimination.py [test ...]
"""
import sys
import traceback

from seats import MSG, i32
from random_duels import LOCATION_DECK_MASTER
from seat_cards import SEATS, Play, monsters, one_each, scene, stage
from seat_scenarios import FILLER, JAR, MSG_DRAW, WARWOLF, Script, eq, finish, table

OOKAZI, TREMENDOUS_FIRE, POT, JUST_DESSERTS = 19523799, 46918794, 55144522, 24068492
CHANGE_OF_HEART, SNATCH_STEAL, BLACK_PENDANT = 4031928, 45986603, 65169794
OJAMA_TRIO, HEAT_WAVE, DARK_HOLE = 29843091, 45141013, 53129443
EFFECT_MONSTER = 71413901   # Breaker the Magical Warrior, Level 4
TESTS = []


def test(f):
	TESTS.append(f)
	return f


def weak(**lp):
	"""weak(s1=800): LP of single seats"""
	return " ".join(f"Debug.SetPlayerInfo({s[1:]},{v},0,1)" for s, v in lp.items())


def turn_order(d):
	return [m.player for m in d.messages if m.type == MSG["NEW_TURN"]]



def pick_card_of(seat):
	from seats import resp_cards
	return lambda duel, m: resp_cards([next(i for i, c in enumerate(m.data["cards"]) if c["con"] == seat)])


def draws(d, seat):
	return sum(m.raw[0] == seat for m in d.messages if m.type == MSG_DRAW)


def not_asked_after(d, *seats):
	from seats import PROMPTS
	out = set()
	for m in d.messages:
		if m.name == "ELIMINATED":
			out.add(m.raw[0])
		elif m.type in PROMPTS:
			assert m.player not in out, f"{m.name} for seat {m.player}, who is out"
	eq(out, set(seats), "eliminated")


def empty(d, seat):
	for loc in ("mzone", "szone", "hand", "deck", "grave", "removed", "extra"):
		eq([c for c in d.cards(seat, loc) if c[1] is not None], [], f"{loc} of seat {seat}")


def until_turn(n):
	return lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) >= n


@test
def later_turns_are_skipped():
	d = scene((OOKAZI, 0, "hand"), (WARWOLF, 6, "mzone"), (JAR, 6, "szone", 0, 8))
	d.lua(weak(s6=800), "lp.lua")
	d.start()
	d.run(Play([OOKAZI], opponent=6), until=until_turn(6))
	finish(d)
	eq(turn_order(d), [0, 1, 7, 0, 1, 7], "turns")
	not_asked_after(d, 6)
	empty(d, 6)


@test
def current_turn_is_finished():
	d = scene((TREMENDOUS_FIRE, 0, "hand"), (WARWOLF, 0, "mzone"))
	d.lua(weak(s0=500), "lp.lua")
	d.start()
	d.run(Play([TREMENDOUS_FIRE], opponent=6), until=until_turn(5))
	finish(d)
	eq(turn_order(d), [0, 1, 6, 7, 1], "turns")
	eq(d.lp()[6], 7000, "LP of the opponent")
	phases = []
	for m in d.messages:
		if m.name == "NEW_TURN" and m.player == 1:
			break
		if m.name == "NEW_PHASE":
			phases.append(int.from_bytes(m.raw[:2], "little"))
	eq(phases[-1], 0x200, "last phase of the turn")
	not_asked_after(d, 0)


@test
def last_link_of_the_chain_removes_the_first():
	d = scene((POT, 0, "hand"), (WARWOLF, 0, "mzone"), (JUST_DESSERTS, 1, "szone", 0, 8))
	d.lua(weak(s0=500), "lp.lua")
	d.start()
	d.run(Play([POT], {1: JUST_DESSERTS}, opponent=0), until=until_turn(2))
	finish(d)
	eq(draws(d, 0), 1, "draws of the player who lost")
	not_asked_after(d, 0)


@test
def only_the_links_of_that_player_are_removed():
	d = scene((DARK_HOLE, 0, "hand"), *one_each(), (JAR, 1, "szone", 0, 8), (JUST_DESSERTS, 6, "szone", 0, 8))
	d.lua(weak(s1=500), "lp.lua")
	p = Play([DARK_HOLE], {1: JAR, 6: JUST_DESSERTS}, opponent=1)
	stage(d, p)
	eq(draws(d, 1), 0, "draws of the player who lost")
	eq(monsters(d), {0: 0, 1: 0, 6: 0, 7: 0}, "monsters")
	eq({s: len(d.cards(s, "grave")) for s in SEATS}, {0: 2, 1: 0, 6: 2, 7: 1}, "Graveyards")


@test
def borrowed_monster_goes_back():
	d = scene((CHANGE_OF_HEART, 0, "hand"), (TREMENDOUS_FIRE, 0, "hand"), *one_each(seats=(1, 6, 7)))
	d.lua(weak(s0=500), "lp.lua")
	d.start()
	d.run(Play([CHANGE_OF_HEART, TREMENDOUS_FIRE], opponent=6, select_card=pick_card_of(6)), until=until_turn(3))
	finish(d)
	eq(monsters(d), {0: 0, 1: 1, 6: 1, 7: 1}, "monsters")
	eq(d.cards(6, "mzone")[0][3], 6, "owner")


@test
def lent_monster_leaves():
	d = scene((CHANGE_OF_HEART, 0, "hand"), (OOKAZI, 0, "hand"), *one_each(seats=(1, 6, 7)))
	d.lua(weak(s6=800), "lp.lua")
	stage(d, Play([CHANGE_OF_HEART, OOKAZI], opponent=6, select_card=pick_card_of(6)))
	eq(monsters(d), {0: 0, 1: 1, 6: 0, 7: 1}, "monsters")
	eq([len(d.cards(s, "grave")) for s in SEATS], [2, 0, 0, 0], "Graveyards")


@test
def tokens_stay_and_a_full_field_sends_to_the_graveyard():
	d = scene((CHANGE_OF_HEART, 0, "hand"), (TREMENDOUS_FIRE, 0, "hand"), (OJAMA_TRIO, 0, "szone", 0, 8),
	          *[(WARWOLF, 6, "mzone", i) for i in range(3)])
	d.lua(weak(s0=500), "lp.lua")
	d.start()
	d.run(Play([CHANGE_OF_HEART, OJAMA_TRIO, TREMENDOUS_FIRE], opponent=6, select_card=pick_card_of(6)), until=until_turn(2))
	finish(d)
	eq(monsters(d), {0: 0, 1: 0, 6: 5, 7: 0}, "monsters")
	eq({c[3] for c in d.cards(6, "mzone")}, {6}, "owners")
	eq(d.codes(6, "grave"), [WARWOLF], "Graveyard")


@test
def control_by_an_equip_card_ends():
	d = scene((SNATCH_STEAL, 0, "hand"), (TREMENDOUS_FIRE, 0, "hand"), *one_each(seats=(1, 6, 7)))
	d.lua(weak(s0=500), "lp.lua")
	d.start()
	d.run(Play([SNATCH_STEAL, TREMENDOUS_FIRE], opponent=6, select_card=pick_card_of(6)), until=until_turn(3))
	finish(d)
	eq(monsters(d), {0: 0, 1: 1, 6: 1, 7: 1}, "monsters")


@test
def equip_card_loses_its_target():
	d = scene((BLACK_PENDANT, 0, "hand"), (OOKAZI, 0, "hand"), *one_each(seats=(1, 6, 7)))
	d.lua(weak(s6=800), "lp.lua")
	stage(d, Play([BLACK_PENDANT, OOKAZI], opponent=6, select_card=pick_card_of(6)))
	eq(sorted(d.codes(0, "grave")), sorted([BLACK_PENDANT, OOKAZI]), "Graveyard")


@test
def effect_lasts_until_the_turn_they_would_have_had():
	d = scene((HEAT_WAVE, 0, "hand"), (TREMENDOUS_FIRE, 0, "hand"), *[(EFFECT_MONSTER, s, "hand") for s in (1, 6, 7)])
	d.lua(weak(s0=500), "lp.lua")
	seen = []

	def idle(duel, m):
		if m.player:
			seen.append((m.player, EFFECT_MONSTER in [c["code"] for c in m.data["summon"]]))
	d.start()
	d.run(Play([HEAT_WAVE, TREMENDOUS_FIRE], opponent=6, select_idlecmd=idle), until=until_turn(6))
	finish(d)
	first, second = seen[:3], [x for x in seen[3:] if x[0] == 1]
	eq(first, [(1, False), (6, False), (7, False)], "Normal Summon before the skipped turn")
	eq(second[0], (1, True), "Normal Summon after it")


@test
def attack_choices_without_the_player_who_lost():
	d = scene((OOKAZI, 1, "hand"), (WARWOLF, 0, "mzone"))
	d.lua(weak(s6=800), "lp.lua")
	d.start()
	first = Play([OOKAZI], turn=1, opponent=6)
	d.run(first, until=lambda duel, m: first.done)
	p = Play([], turn=0, battle=True, attack=WARWOLF, opponent=7)
	d.run(p, until=until_turn(6))
	eq(p.asked[0][1], [1, 7], "choices")
	finish(d)


@test
def battle_goes_on_after_a_direct_attack_that_ends_a_player():
	d = scene((WARWOLF, 7, "mzone", 0), (WARWOLF, 7, "mzone", 1))
	d.lua(weak(s1=2000), "lp.lua")
	d.start()
	left = [1, 6]

	def battle(duel, m):
		from seats import resp_idle
		if m.player == 7 and left and m.data["attack"]:
			return resp_idle(1, 0)
	p = Play([], turn=7, battle=True, select_battlecmd=battle, select_opponent=lambda duel, m: i32(m.data["seats"].index(left.pop(0))))
	d.run(p, until=until_turn(5))
	finish(d)
	eq(d.eliminated().keys(), {1}, "eliminated")
	eq(d.lp()[6], 6000, "LP of the second player attacked")


@test
def attack_is_replayed_when_its_target_player_leaves():
	d = scene((WARWOLF, 7, "mzone", 0), (JUST_DESSERTS, 0, "szone", 0, 8), (WARWOLF, 6, "mzone", 0))
	d.lua(weak(s6=500), "lp.lua")
	d.start()
	p = Play([], {0: JUST_DESSERTS}, turn=7, battle=True, attack=WARWOLF, opponent=6)
	d.run(p, until=until_turn(5))
	finish(d)
	eq(d.eliminated().keys(), {6}, "eliminated")
	# the attack goes on against another player: a replay, as for a monster that left the field
	eq(p.asked[1:], [(7, [0, 1])], "asked again")
	eq({s: v for s, v in d.lp().items() if s != 6}, {0: 6000, 1: 8000, 7: 8000}, "LP")


@test
def mandatory_effect_of_a_card_that_left():
	# its attack makes its player lose; its effect at the end of the Damage Step was already waiting
	d = scene((91559748, 7, "mzone", 0), (WARWOLF, 6, "mzone", 0))
	d.lua(weak(s7=10), "lp.lua")
	d.start()
	d.run(Play([], turn=7, battle=True, attack=91559748, opponent=6, yes=False), max_prompts=80, until=until_turn(5))
	finish(d)
	eq(turn_order(d), [0, 1, 6, 7, 0], "turns")
	not_asked_after(d, 7)


@test
def direct_attack_is_replayed_when_the_player_leaves():
	d = scene((WARWOLF, 7, "mzone", 0))
	d.start()
	left = []

	class P(Play):
		def on_select_chain(self, duel, m):
			return super().on_select_chain(duel, m)

		def on_select_opponent(self, duel, m):
			self.asked.append((m.player, m.data["seats"]))
			if not left:
				left.append(6)
				self.leaving = True
				return i32(m.data["seats"].index(6))
			return i32(m.data["seats"].index(1))
	d.add(JAR, 0, "szone", 0, pos=8)
	p = P([], turn=7, battle=True, attack=WARWOLF)

	def leave(duel, m):
		if left and not duel.eliminated() and m.name == "SELECT_CHAIN" and m.player == 0:
			duel.leave(6)
	p.handlers["select_chain"] = leave
	d.run(p, until=until_turn(5))
	finish(d)
	eq(d.eliminated().keys(), {6}, "eliminated")
	eq([x[1] for x in p.asked], [[0, 1, 6], [0, 1]], "choices")
	eq(d.lp()[1], 6000, "LP")


@test
def first_battle_phase_after_an_early_loss():
	d = scene((OOKAZI, 0, "hand"))
	d.lua(weak(s7=800), "lp.lua")
	d.start()
	seen = []

	def idle(duel, m):
		if m.data["bp"]:
			seen.append(m.player)
	d.run(Play([OOKAZI], opponent=7, select_idlecmd=idle), until=until_turn(5))
	finish(d)
	# the last of those still in the duel can attack in their first turn
	eq(seen[0], 6, "first Battle Phase")


@test
def deck_master_leaves():
	d = scene((OOKAZI, 0, "hand"), (OOKAZI, 0, "hand"))
	for s in SEATS:
		d.add(WARWOLF, s, LOCATION_DECK_MASTER, pos=0x0A)
	d.lua(weak(s6=800, s7=800), "lp.lua")
	d.start()
	order = [7, 6]
	p = Play([OOKAZI] * 2, select_opponent=lambda duel, m: i32(m.data["seats"].index(order.pop(0))))
	d.run(p, until=until_turn(6))
	finish(d)
	eq(set(d.eliminated()), {6, 7}, "eliminated")
	not_asked_after(d, 6, 7)


@test
def deck_master_on_the_field_leaves():
	d = scene((OOKAZI, 1, "hand"))
	for s in SEATS:
		d.add(WARWOLF, s, LOCATION_DECK_MASTER, pos=0x0A)
	d.lua(weak(s0=800), "lp.lua")
	d.start()
	p = Play([WARWOLF])
	d.run(p, until=lambda duel, m: p.done)
	eq(monsters(d)[0], 1, "Deck Master summoned")
	d.run(Play([OOKAZI], turn=1, opponent=0), until=until_turn(6))
	finish(d)
	eq(set(d.eliminated()), {0}, "eliminated")
	eq(monsters(d), {0: 0, 1: 0, 6: 0, 7: 0}, "monsters")
	not_asked_after(d, 0)


@test
def leaving_in_the_own_turn():
	d = table()
	d.start()
	d.run(Script(), until=lambda duel, m: m.name == "SELECT_IDLECMD")
	eq(d.leave(0, 3), 3, "players left")
	d.respond(b"")
	d.run(Script(), until=until_turn(4))
	finish(d)
	eq(d.eliminated(), {0: 3}, "eliminated")
	eq(turn_order(d), [0, 1, 6, 7], "turns")
	not_asked_after(d, 0)


@test
def leaving_while_another_player_decides():
	d = table()
	d.start()
	d.run(Script(), until=lambda duel, m: m.name == "SELECT_IDLECMD")
	d.leave(6)
	d.respond(Script().respond(d, d.pending))
	d.run(Script(), until=until_turn(4))
	finish(d)
	eq(turn_order(d), [0, 1, 7, 0], "turns")
	empty(d, 6)


@test
def last_player_wins():
	d = scene(*[(OOKAZI, 0, "hand") for _ in range(3)])
	d.lua(weak(s1=800, s6=800, s7=800), "lp.lua")
	d.start()
	order = [1, 7, 6]
	d.run(Play([OOKAZI] * 3, select_opponent=lambda duel, m: i32(m.data["seats"].index(order.pop(0)) if len(m.data["seats"]) > 1 else 0)))
	assert d.ended, "the duel goes on"
	eq(d.winner, 0, "winner")
	finish(d)


@test
def last_players_lose_together():
	d = scene((OOKAZI, 0, "hand"), (TREMENDOUS_FIRE, 0, "hand"), players=3)
	d.lua(weak(s0=500, s1=800, s6=1000), "lp.lua")
	d.start()
	d.run(Play([OOKAZI, TREMENDOUS_FIRE], opponent=1))
	assert d.ended, "the duel goes on"
	eq(d.winner, 2, "winner (2 is a draw)")
	finish(d)


@test
def three_players():
	d = scene((OOKAZI, 0, "hand"), players=3)
	d.lua(weak(s1=800), "lp.lua")
	d.start()
	d.run(Play([OOKAZI], opponent=1), until=until_turn(5))
	finish(d)
	eq(turn_order(d), [0, 6, 0, 6, 0], "turns")


def main():
	names, failed = sys.argv[1:], 0
	for f in TESTS:
		if names and f.__name__ not in names:
			continue
		try:
			f()
			print("PASS ", f.__name__)
		except Exception as e:  # noqa: BLE001
			failed += 1
			print("FAIL ", f.__name__, "|", e if isinstance(e, AssertionError) else traceback.format_exc())
	print("failed:", failed)
	return 1 if failed else 0


if __name__ == "__main__":
	sys.exit(main())

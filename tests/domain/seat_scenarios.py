#!/usr/bin/env python3
"""Tests of the multiplayer Domain engine (3 and 4 seats). See seats.py for the environment.

  python3 tests/domain/seat_scenarios.py [test ...]
"""
import sys
import traceback

from seats import MSG, Policy, SeatDuel, i32, resp_idle

FILLER = 89631139     # Blue-Eyes White Dragon
WARWOLF = 69247929    # Gene-Warped Warwolf, Level 4 Normal, 2000 ATK
JAR = 83968380        # Jar of Greed
MSG_DRAW = 90
TESTS = []


def test(f):
	TESTS.append(f)
	return f


def eq(got, want, what):
	assert got == want, f"{what}: got {got}, expected {want}"


class Script(Policy):
	"""Answers prompts with the first matching handler {(prompt, player): function}; logs prompts."""
	yes = False

	def __init__(self, **handlers):
		self.handlers, self.log = handlers, []

	def respond(self, duel, m):
		self.log.append((m.name, m.player))
		h = self.handlers.get(m.name.lower())
		r = h(duel, m) if h else None
		return r if r is not None else super().respond(duel, m)


def table(players=4, **kw):
	d = SeatDuel(players, **kw)
	for s in d.seats:
		for _ in range(20):
			d.add(FILLER, s)
	return d


def finish(d, allow=()):
	bad = [e for e in d.errors if not any(a in e for a in allow)]
	assert not bad, "script errors: " + bad[0]
	assert not d.retries, f"{d.retries} rejected answers {d.retry_log[:2]}"


def turns(players, first_battle):
	d = table(players)
	battle = []

	def idle(duel, m):
		if m.data["bp"]:
			battle.append((sum(x.type == MSG["NEW_TURN"] for x in duel.messages), m.player))
	d.start()
	d.run(Script(select_idlecmd=idle), until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > players * 2)
	order = [m.player for m in d.messages if m.type == MSG["NEW_TURN"]]
	eq(order[:players * 2], list(d.seats) * 2, "turn order")
	draws = [m.raw[0] for m in d.messages if m.type == MSG_DRAW]
	eq(draws[:players * 2], list(d.seats) * 2, "draws")
	# nobody attacks here: a monster is not needed for the Battle Phase to be offered
	eq(battle[0], (first_battle, d.seats[first_battle - 1]), "first Battle Phase")
	finish(d)


@test
def turns_4_players():
	turns(4, 4)


@test
def turns_3_players():
	turns(3, 3)


def chain(players, responders):
	"""Seat 0 activates; `responders` activate when first asked. Returns who was asked, in order."""
	d = table(players)
	for s in d.seats:
		d.add(JAR, s, "szone", 0, pos=0x8)
	used, left, asked = [], list(responders), []

	def idle(duel, m):
		if m.data["activate"] and not used:
			used.append(m.player)
			return resp_idle(5, 0)

	def respond(duel, m):
		if used and not any(x.type == MSG["CHAIN_SOLVED"] for x in duel.messages):
			asked.append(m.player)
		if used and left and m.player == left[0]:
			left.pop(0)
			used.append(m.player)
			return i32(0)
	p = Script(select_idlecmd=idle, select_chain=respond)
	d.start()
	d.run(p, max_prompts=60, until=lambda duel, m: m.name == "SELECT_IDLECMD" and bool(used))
	eq(used, [0] + list(responders), "activations")
	solved = [m.raw[0] for m in d.messages if m.type == MSG["CHAIN_SOLVED"]]
	eq(solved, list(range(len(used), 0, -1)), "resolution order")
	for s in d.seats:
		eq(len(d.cards(s, "hand")), (1 if s == 0 else 0) + used.count(s), f"hand of seat {s}")
	finish(d)
	return asked


@test
def chain_order_nobody_responds():
	# the chain resolves once everyone, the activating player included, has passed in a row
	eq(chain(4, []), [1, 6, 7, 0], "asked")


@test
def chain_order_third_player_responds():
	# rulebook page 11: if C activates, D is next, then A, then B
	eq(chain(4, [6]), [1, 6, 7, 0, 1, 6], "asked")


@test
def chain_order_all_respond():
	eq(chain(4, [1, 6, 7]), [1, 6, 7, 0, 1, 6, 7], "asked")


@test
def chain_order_3_players():
	eq(chain(3, [6]), [1, 6, 0, 1, 6], "asked")


@test
def extra_monster_zone_is_shared_with_the_seat_in_front():
	d = table(4)
	d.add(FILLER, 0, "mzone", 5)
	d.start()
	free = {(s, z): d.lua(f"Debug.Message(Duel.CheckLocation({s},LOCATION_MZONE,{z}))", "z.lua")[-1] == "true"
	        for s in (6, 7) for z in (5, 6)}
	eq(free, {(7, 5): True, (7, 6): False, (6, 5): True, (6, 6): True}, "free zones")
	finish(d)


@test
def third_player_shares_nothing_when_nobody_is_in_front():
	d = table(3)
	d.add(FILLER, 0, "mzone", 5)
	d.add(FILLER, 6, "mzone", 5)
	d.start()
	free = d.lua("Debug.Message(Duel.CheckLocation(0,LOCATION_MZONE,6))", "z.lua")[-1]
	eq(free, "true", "zone 6 of seat 0")
	finish(d)


def attack(target_seat, monsters):
	"""Turn 4: seat 7 attacks. Seats in `monsters` control a 3000 ATK monster."""
	d = table(4)
	d.add(FILLER, 7, "mzone", 0)
	for s in monsters:
		d.add(WARWOLF, s, "mzone", 0)
	asked = []

	def idle(duel, m):
		return resp_idle(6) if m.player == 7 and m.data["bp"] else None

	def battle(duel, m):
		if m.data["attack"]:
			return resp_idle(1, 0)

	def opponent(duel, m):
		asked.append(m.data["seats"])
		return i32(m.data["seats"].index(target_seat))
	p = Script(select_idlecmd=idle, select_battlecmd=battle, select_opponent=opponent,
	           select_yesno=lambda duel, m: i32(1))
	d.start()
	d.run(p, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > 4)
	finish(d)
	return d.lp(), asked


@test
def direct_attack_asks_which_player():
	lp, asked = attack(1, [])
	eq(asked, [[0, 1, 6]], "choices")
	eq(lp, {0: 8000, 1: 5000, 6: 8000, 7: 8000}, "LP")


@test
def direct_attack_only_on_players_without_monsters():
	lp, asked = attack(6, [0])
	eq(asked, [[1, 6]], "choices")
	eq(lp, {0: 8000, 1: 8000, 6: 5000, 7: 8000}, "LP")


def main():
	names = sys.argv[1:]
	failed = 0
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

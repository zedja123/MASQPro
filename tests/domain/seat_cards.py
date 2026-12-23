#!/usr/bin/env python3
"""Card tests of the multiplayer Domain engine: official scripts, unchanged, with 4 seats.

`rulebook` tests are the 24 cards traced from the rulebook; `heldout` tests are the separate set of
heldout_cards.md.

  python3 tests/domain/seat_cards.py [rulebook|heldout|test ...]
"""
import ctypes as C
import struct
import sys
import traceback

from seats import LOC, MSG, QueryInfo, SeatDuel, i32, lib, resp_cards, resp_idle
from seat_scenarios import FILLER, JAR, WARWOLF, Script, eq, finish, table

SEATS = (0, 1, 6, 7)
WARRIOR = 91152256    # Celtic Guardian
MSG_CONFIRM_CARDS, MSG_CHAIN_SOLVING, MSG_DAMAGE, MSG_ATTACK, MSG_TOSS_DICE = 31, 72, 91, 110, 131
TESTS = []
KNOWN = {}


def rulebook(f):
	TESTS.append(("rulebook", f))
	return f


def heldout(f):
	TESTS.append(("heldout", f))
	return f


class Play(Script):
	"""Seat `turn` uses `actions` (passcodes) in order in its Main Phase; `answers` {seat: passcode}
	respond in a chain when they can. `opponent` is the seat picked when asked for an opponent."""

	def __init__(self, actions=(), answers=None, opponent=None, turn=0, yes=True, battle=False, attack=None, **handlers):
		super().__init__(**handlers)
		self.actions, self.answers, self.opponent, self.turn = list(actions), dict(answers or {}), opponent, turn
		self.yes, self.battle, self.attack = yes, battle, attack
		self.asked, self.used, self.done, self.picks = [], [], False, []

	def on_select_idlecmd(self, duel, m):
		if m.player != self.turn or (self.battle and not m.data["bp"] and not self.actions):
			return resp_idle(7) if m.data["ep"] else resp_idle(6)
		if self.actions:
			for kind, key in ((5, "activate"), (1, "spsummon"), (0, "summon")):
				for i, c in enumerate(m.data[key]):
					if c["code"] == self.actions[0]:
						self.used.append(self.actions.pop(0))
						return resp_idle(kind, i)
			raise AssertionError(f"{self.actions[0]} can't be used: {[c['code'] for c in m.data['activate']]}")
		if self.battle:
			self.battle = False
			return resp_idle(6)
		self.done = True
		return resp_idle(7)

	def on_select_battlecmd(self, duel, m):
		if m.player == self.turn and self.attack:
			for i, c in enumerate(m.data["attack"]):
				if c["code"] == self.attack:
					self.attack = None
					return resp_idle(1, i)
		return resp_idle(2) if m.data["m2"] else resp_idle(3)

	def on_select_chain(self, duel, m):
		want = self.answers.get(m.player)
		for i, c in enumerate(m.data["chains"]):
			if c["code"] == want:
				self.used.append(self.answers.pop(m.player))
				return i32(i)
		return super().on_select_chain(duel, m)

	def on_select_opponent(self, duel, m):
		self.asked.append((m.player, m.data["seats"]))
		return i32(m.data["seats"].index(self.opponent) if self.opponent in m.data["seats"] else 0)

	def on_select_card(self, duel, m):
		self.picks.append((m.player, [(c["code"], c["con"], c["loc"]) for c in m.data["cards"]]))
		return super().on_select_card(duel, m)


def scene(*cards, players=4):
	"""cards: (passcode, seat, location[, zone[, position]])"""
	d = table(players)
	for code, seat, loc, *rest in cards:
		d.add(code, seat, loc, rest[0] if rest else 0, pos=rest[1] if len(rest) > 1 else None)
	return d


def play(d, p, prompts=80, allow=()):
	d.start()
	d.run(p, max_prompts=prompts, until=lambda duel, m: p.done)
	finish(d, allow)
	assert not p.actions and not p.answers, f"not used: {p.actions} {p.answers}"
	return p


def monsters(d):
	return {s: len(d.cards(s, "mzone")) for s in SEATS}


def one_each(code=WARWOLF, seats=SEATS):
	return [(code, s, "mzone", 0) for s in seats]


@rulebook
def raigeki_asks_which_opponent():
	d = scene((12580477, 0, "hand"), *one_each(seats=(0, 1, 6)))
	p = play(d, Play([12580477], opponent=6))
	eq(p.asked, [(0, [1, 6])], "asked")
	eq(monsters(d), {0: 1, 1: 1, 6: 0, 7: 0}, "monsters")


@rulebook
def dark_hole_everyone():
	d = scene((53129443, 0, "hand"), *one_each())
	p = play(d, Play([53129443]))
	eq(p.asked, [], "asked")
	eq(monsters(d), {0: 0, 1: 0, 6: 0, 7: 0}, "monsters")


@rulebook
def heavy_storm_everyone():
	d = scene((19613556, 0, "hand"), *[(83968380, s, "szone", 0, 8) for s in SEATS])
	p = play(d, Play([19613556]))
	eq(p.asked, [], "asked")
	eq([len(d.cards(s, "szone")) for s in SEATS], [0] * 4, "Spells and Traps")


@rulebook
def torrential_tribute_everyone():
	d = scene((WARWOLF, 0, "hand"), (53582587, 6, "szone", 0, 8), *one_each(seats=(1, 6, 7)))
	p = play(d, Play([WARWOLF], {6: 53582587}))
	eq(p.asked, [], "asked")
	eq(monsters(d), {0: 0, 1: 0, 6: 0, 7: 0}, "monsters")


def battle_scene(attacker_seat, *cards, **kw):
	d = scene(*cards)
	p = Play([], turn=attacker_seat, battle=True, **kw)
	return d, p


@rulebook
def mirror_force_hits_the_attacking_player():
	d, p = battle_scene(7, (44095762, 1, "szone", 0, 8), *one_each(), attack=WARWOLF, answers={1: 44095762}, opponent=1)
	play(d, p, 200)
	eq(monsters(d), {0: 1, 1: 1, 6: 1, 7: 0}, "monsters")


@rulebook
def nibiru_token_goes_to_the_player_who_summoned():
	summons = [(WARWOLF, 0, "hand")] * 1
	d = scene((27204311, 6, "hand"), (WARWOLF, 1, "mzone"), *summons)
	d.start()
	d.lua("""local ge=Effect.GlobalEffect() ge:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS)
	ge:SetCode(EVENT_SUMMON_SUCCESS) ge:SetOperation(function(e,tp,eg,ep) for i=1,4 do Duel.RegisterFlagEffect(ep,27204311,RESET_PHASE|PHASE_END,0,1) end end)
	Duel.RegisterEffect(ge,0)""", "count.lua")
	p = Play([WARWOLF], {6: 27204311})
	d.run(p, max_prompts=80, until=lambda duel, m: p.done)
	finish(d)
	eq(p.asked, [], "asked")
	eq({s: d.codes(s, "mzone") for s in SEATS}, {0: [27204312], 1: [], 6: [27204311], 7: []}, "monsters")


@rulebook
def lazion_returns_the_graveyard_of_the_opponent_it_battled():
	d, p = battle_scene(7, (92435533, 7, "hand"), (WARWOLF, 1, "mzone"), *[(FILLER, s, "grave") for s in SEATS],
	                    attack=92435533, opponent=1)
	p.actions = [92435533]
	play(d, p, 200)
	eq({s: len(d.cards(s, "grave")) for s in SEATS}, {0: 1, 1: 0, 6: 1, 7: 1}, "Graveyards")


@rulebook
def trishula_banishes_from_one_opponent():
	tuner, other = 97268402, WARWOLF
	d = scene((tuner, 0, "mzone", 0), (other, 0, "mzone", 1), (other, 0, "mzone", 2), (52687916, 0, "extra"),
	          *[(FILLER, s, "grave") for s in (1, 6, 7)], *one_each(seats=(1, 6, 7)), *[(FILLER, s, "hand") for s in (1, 6, 7)])
	d.start()
	d.lua("for c in Duel.GetFieldGroup(0,LOCATION_MZONE,0):Iter() do local e=Effect.CreateEffect(c) e:SetType(EFFECT_TYPE_SINGLE)"
	      " e:SetCode(EFFECT_CHANGE_LEVEL) e:SetValue(3) c:RegisterEffect(e) end", "levels.lua")
	p = Play([52687916], opponent=6)
	d.run(p, max_prompts=80, until=lambda duel, m: p.done)
	finish(d)
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq({s: len(d.cards(s, "removed")) for s in SEATS}, {0: 0, 1: 0, 6: 3, 7: 0}, "banished")


@rulebook
def dangerous_machine_targets_an_opponent_before_the_roll():
	d = scene((76895648, 0, "szone"), *[(FILLER, s, "hand") for s in SEATS])
	p = Play([], turn=0, opponent=6)
	d.start()
	d.lua("local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_TOSS_DICE_NEGATE)"
	      " e:SetOperation(function() Duel.SetDiceResult(4) end) Duel.RegisterEffect(e,0)", "dice.lua")
	d.run(p, max_prompts=30, until=lambda duel, m: p.done)
	finish(d)
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	order = [m.type for m in d.messages if m.type in (MSG["SELECT_OPPONENT"], MSG_TOSS_DICE)]
	eq(order, [MSG["SELECT_OPPONENT"], MSG_TOSS_DICE], "order")
	eq({s: len(d.cards(s, "hand")) for s in SEATS}, {0: 2, 1: 1, 6: 2, 7: 1}, "hands")


@rulebook
def cyber_dragon_one_opponent_is_enough():
	d = scene((70095154, 0, "hand"), (WARWOLF, 6, "mzone"))
	p = play(d, Play([70095154]))
	eq(p.asked, [], "asked")
	eq(d.codes(0, "mzone"), [70095154], "summoned")


@rulebook
def odd_eyes_advent_needs_two_monsters_of_the_same_opponent():
	ritual, extra = 23851033, 53262004
	for zones, usable in (((1, 1), True), ((1, 6), False)):
		d = scene((16494704, 0, "hand"), (ritual, 0, "hand"), (extra, 0, "extra"),
		          *[(WARWOLF, s, "mzone", i) for i, s in enumerate(zones)])
		seen = []
		p = Play([])
		p.handlers["select_idlecmd"] = lambda duel, m: seen.append([c["code"] for c in m.data["activate"]])
		d.start()
		d.run(p, max_prompts=10, until=lambda duel, m: bool(seen))
		eq(16494704 in seen[0], usable, f"usable with monsters at {zones}")


@rulebook
def summonite_opponent_chosen_on_resolution():
	d = scene((91592030, 0, "szone", 0, 8), *[(WARWOLF, 0, "grave")] * 3)
	p = play(d, Play([91592030], opponent=7))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq([m.player for m in d.messages if m.type == MSG["SELECT_OPTION"]], [7], "who decides")
	names = [m.type for m in d.messages if m.type in (MSG_CHAIN_SOLVING, MSG["SELECT_OPPONENT"])]
	eq(names, [MSG_CHAIN_SOLVING, MSG["SELECT_OPPONENT"]], "chosen on resolution")


@rulebook
def painful_choice_opponent_chosen_on_resolution():
	d = scene((74191942, 0, "hand"))
	p = play(d, Play([74191942], opponent=6))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(p.picks[-1][0], 6, "who picks")
	eq(sorted(m.raw[0] for m in d.messages if m.type == MSG_CONFIRM_CARDS), [1, 6, 7], "shown to")
	eq((len(d.cards(0, "hand")), len(d.cards(0, "grave"))), (2, 5), "hand and Graveyard")


@rulebook
def dragged_down_goes_around_the_table():
	marks = {0: 46986414, 1: 74677422, 6: 71625222, 7: 40640057}
	d = scene((16435215, 0, "hand"), *[(c, s, "hand") for s, c in marks.items()])
	p = Play([16435215])

	def pick(duel, m):
		codes = [c["code"] for c in m.data["cards"]]
		p.picks.append((m.player, m.data["cards"][0]["con"]))
		own = [i for i, c in enumerate(codes) if c in marks.values()]
		return resp_cards([own[0]])
	p.handlers["select_card"] = pick
	play(d, p)
	eq(sorted(p.picks), [(0, 1), (1, 6), (6, 7), (7, 0)], "who picks from whom")
	eq({s: d.codes(s, "grave") for s in SEATS}, {0: [marks[0], 16435215], 1: [marks[1]], 6: [marks[6]], 7: [marks[7]]}, "Graveyards")
	eq({s: len(d.cards(s, "hand")) for s in SEATS}, {0: 2, 1: 1, 6: 1, 7: 1}, "hands")


@rulebook
def creature_swap_goes_around_the_table():
	marks = {0: 46986414, 1: 74677422, 6: 71625222, 7: 40640057}
	d = scene((31036355, 0, "hand"), *[(c, s, "mzone") for s, c in marks.items()])
	p = play(d, Play([31036355]))
	eq(p.asked, [], "asked")
	eq({s: d.codes(s, "mzone") for s in SEATS}, {1: [marks[0]], 6: [marks[1]], 7: [marks[6]], 0: [marks[7]]}, "monsters")


@rulebook
def creature_swap_is_one_change_of_control():
	d = scene((31036355, 0, "hand"), *one_each())
	d.start()
	d.lua("""local ge=Effect.GlobalEffect() ge:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS)
	ge:SetCode(EVENT_CONTROL_CHANGED) ge:SetOperation(function(e,tp,eg) Debug.Message('changed '..#eg) end)
	Duel.RegisterEffect(ge,0)""")
	p = Play([31036355])
	d.run(p, until=lambda duel, m: p.done)
	finish(d)
	eq(d.script_log, ["changed 4"], "changes of control")
	eq({c[3] for s in SEATS for c in d.cards(s, "mzone")}, set(SEATS), "owners")


@rulebook
def creature_swap_needs_a_monster_on_every_field():
	d = scene((31036355, 0, "hand"), *one_each(seats=(0, 1, 6)))
	seen = []
	p = Play([])
	p.handlers["select_idlecmd"] = lambda duel, m: seen.append([c["code"] for c in m.data["activate"]])
	d.start()
	d.run(p, max_prompts=10, until=lambda duel, m: bool(seen))
	eq(31036355 in seen[0], False, "usable")


@rulebook
def kaiju_slumber_one_for_you_one_for_a_chosen_opponent():
	d = scene((99330325, 0, "hand"), (55063751, 0, "deck"), (28674152, 0, "deck"), (FILLER, 0, "deck"), *one_each())
	p = play(d, Play([99330325], opponent=6))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(monsters(d), {0: 1, 1: 0, 6: 1, 7: 0}, "monsters")


def disabled(d, seat):
	d.lua(f"for c in Duel.GetFieldGroup({seat},LOCATION_MZONE,0):Iter() do Debug.Message(tostring(c:IsDisabled())) end")
	return d.script_log[-1] == "true"


@rulebook
def skill_drain_every_field():
	d = scene((82732705, 6, "szone", 0, 1), *one_each(code=70095154))
	play(d, Play([]))
	eq([disabled(d, s) for s in SEATS], [True] * 4, "negated")


@rulebook
def plasma_all_opponents():
	d = scene((83965310, 6, "mzone"), *one_each(code=70095154, seats=(0, 1, 7)))
	play(d, Play([]))
	eq([disabled(d, s) for s in SEATS], [True, True, False, True], "negated")


@rulebook
def tyranno_attacks_every_monster_of_every_opponent():
	d = scene((18940556, 7, "mzone"), *one_each(seats=(0, 1, 6)), (WARWOLF, 0, "mzone", 1))
	p = Play([], turn=7, battle=True)

	def battle(duel, m):
		return resp_idle(1, 0) if m.data["attack"] else None
	p.handlers["select_battlecmd"] = battle
	play(d, p, 300)
	eq(monsters(d), {0: 0, 1: 0, 6: 0, 7: 1}, "monsters")
	eq(d.lp()[7], 8000, "LP")


@rulebook
def relay_soul_its_user_loses():
	d = scene((42776960, 0, "szone", 0, 8), (WARWOLF, 0, "hand"), (53129443, 0, "hand"))
	d.start()
	p = Play([42776960, 53129443])
	d.run(p, max_prompts=80, until=lambda duel, m: p.done)
	finish(d)
	eq(d.lost(), [0], "lost")


@rulebook
def kristya_nobody_special_summons():
	d = scene((59509952, 6, "mzone"), (70095154, 0, "hand"), (WARWOLF, 1, "mzone"))
	seen = []
	p = Play([])
	p.handlers["select_idlecmd"] = lambda duel, m: seen.append([c["code"] for c in m.data["spsummon"]])
	d.start()
	d.run(p, max_prompts=10, until=lambda duel, m: bool(seen))
	eq(seen[0], [], "Special Summons")


@rulebook
def dark_world_dealings_every_player():
	d = scene((74117290, 0, "hand"))
	p = play(d, Play([74117290]))
	eq(p.asked, [], "asked")
	eq({s: (len(d.cards(s, "hand")), len(d.cards(s, "grave"))) for s in SEATS}, {0: (1, 2), 1: (0, 1), 6: (0, 1), 7: (0, 1)}, "hand, Graveyard")


@rulebook
def hyperion_targets_any_field():
	d = scene((63101468, 0, "mzone"), (55794644, 0, "grave"), *[(JAR, s, "szone", 0, 8) for s in SEATS], (74117290, 1, "szone", 1, 8))
	p = Play([], {1: JAR, 0: 63101468})
	play(d, p)
	eq(sorted({c[1] for c in p.picks[-1][1]}), [0, 1, 6, 7], "fields offered")


@rulebook
def exciton_knight_chosen_opponent_takes_no_damage():
	d = scene((46772449, 0, "mzone"), *[(FILLER, s, "hand") for s in (1, 1, 6, 6, 6)], *one_each(seats=(1, 6, 7)))
	d.start()
	d.lua(attach(46772449))
	p = Play([46772449], opponent=6)
	d.run(p, max_prompts=80, until=lambda duel, m: p.done)
	finish(d)
	eq(p.asked, [(0, [1, 6])], "asked")
	eq(monsters(d), {0: 1, 1: 0, 6: 0, 7: 0}, "monsters")
	d.lua("for _,s in ipairs{1,6,7} do Debug.Message(tostring(Duel.IsPlayerAffectedByEffect(s,EFFECT_NO_EFFECT_DAMAGE)~=nil)) end")
	eq(d.script_log[-3:], ["false", "true", "false"], "no damage")


@rulebook
def psychic_end_punisher_by_opponent():
	# unaffected by the opponents whose LP are not lower than yours
	for seat, survives in ((1, False), (6, True)):
		d = scene((60465049, 0, "extra"), (97268402, 0, "mzone", 0), (WARWOLF, 0, "mzone", 1), (12580477, seat, "hand"))
		d.start()
		d.lua("local n=1 for c in Duel.GetFieldGroup(0,LOCATION_MZONE,0):Iter() do local e=Effect.CreateEffect(c) e:SetType(EFFECT_TYPE_SINGLE)"
		      " e:SetCode(EFFECT_CHANGE_LEVEL) e:SetValue(c:IsCode(97268402) and 1 or 10) c:RegisterEffect(e) end"
		      " Duel.SetLP(0,4000) Duel.SetLP(1,3000) Duel.SetLP(6,5000) Duel.SetLP(7,4000)")
		p = Play([60465049])
		d.run(p, max_prompts=60, until=lambda duel, m: p.done)
		p = Play([12580477], turn=seat, opponent=0)
		d.run(p, max_prompts=80, until=lambda duel, m: p.done)
		finish(d)
		eq(p.used, [12580477], "used")
		eq(len(d.cards(0, "mzone")), int(survives), f"after Raigeki of seat {seat}")


def stage(d, *plays, prompts=250, lua=None):
	"""Runs several Play policies one after the other, each until its seat is done."""
	d.start()
	if lua:
		d.lua(lua)
	for p in plays:
		d.run(p, max_prompts=prompts, until=lambda duel, m: p.done)
		assert p.done, f"the turn of seat {p.turn} didn't end"
		assert not p.actions and not p.answers, f"not used: {p.actions} {p.answers}"
	finish(d)
	return plays[-1]


def offered(d, *plays, key="activate", lua=None):
	"""Passcodes that seat plays[-1].turn can use in its Main Phase."""
	seen = []
	d.start()
	if lua:
		d.lua(lua)
	for p in plays[:-1]:
		d.run(p, max_prompts=250, until=lambda duel, m: p.done)
	last = plays[-1]

	def look(duel, m):
		if m.player == last.turn:
			seen.append([c["code"] for c in m.data[key]])
	last.handlers["select_idlecmd"] = look
	d.run(last, max_prompts=80, until=lambda duel, m: bool(seen))
	return seen[0]


def spells(d):
	return {s: len(d.cards(s, "szone")) for s in SEATS}


@heldout
def feather_duster():
	d = scene((18144506, 0, "hand"), *[(JAR, s, "szone", i, 8) for s in SEATS for i in (0, 1)])
	p = play(d, Play([18144506], opponent=7))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(spells(d), {0: 2, 1: 2, 6: 2, 7: 0}, "Spells and Traps")


@heldout
def lightning_vortex():
	d = scene((69162969, 0, "hand"), (FILLER, 0, "hand"), *one_each(), (WARWOLF, 6, "mzone", 1, 8))
	p = play(d, Play([69162969], opponent=6))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(monsters(d), {0: 1, 1: 1, 6: 1, 7: 1}, "monsters")


@heldout
def fissure():
	d = scene((66788016, 0, "hand"), (40640057, 1, "mzone"), (WARWOLF, 6, "mzone", 0), (FILLER, 6, "mzone", 1))
	p = play(d, Play([66788016], opponent=6))
	eq(p.asked, [(0, [1, 6])], "asked")
	eq({s: d.codes(s, "mzone") for s in (1, 6)}, {1: [40640057], 6: [FILLER]}, "monsters")


@heldout
def ookazi():
	d = scene((19523799, 0, "hand"))
	p = play(d, Play([19523799], opponent=6))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(d.lp(), {0: 8000, 1: 8000, 6: 7200, 7: 8000}, "LP")


@heldout
def just_desserts():
	d = scene((24068492, 0, "szone", 0, 8), (WARWOLF, 1, "mzone"), (WARWOLF, 6, "mzone", 0), (WARWOLF, 6, "mzone", 1))
	p = play(d, Play([24068492], opponent=6))
	eq(p.asked, [(0, [1, 6])], "asked")
	eq(d.lp(), {0: 8000, 1: 8000, 6: 7000, 7: 8000}, "LP")


@heldout
def change_of_heart():
	d = scene((4031928, 0, "hand"), *one_each(seats=(1, 6, 7)))
	stage(d, Play([4031928], opponent=7))
	eq(monsters(d), {0: 1, 1: 1, 6: 1, 7: 0}, "monsters")
	d.run(Play([], turn=1), max_prompts=60, until=lambda duel, m: m.name == "SELECT_IDLECMD" and m.player == 1)
	eq(monsters(d), {0: 0, 1: 1, 6: 1, 7: 1}, "monsters after the turn")


@heldout
def snatch_steal():
	d = scene((45986603, 0, "hand"), *one_each(seats=(1, 6, 7)))
	def pick(duel, m):
		return resp_cards([next(i for i, c in enumerate(m.data["cards"]) if c["con"] == 6)])
	first = Play([45986603], opponent=6)
	first.handlers["select_card"] = pick
	stage(d, first, Play([], turn=1), Play([], turn=6), Play([], turn=7))
	eq(monsters(d), {0: 1, 1: 1, 6: 0, 7: 1}, "monsters")
	# "during each of your opponent's Standby Phases": each opponent in their own turn (see heldout_cards.md)
	eq(d.lp(), {0: 8000, 1: 9000, 6: 9000, 7: 9000}, "LP")


@heldout
def time_seal():
	d = scene((35316708, 0, "szone", 0, 8))
	p = stage(d, Play([35316708], opponent=6), Play([], turn=1), Play([], turn=6), Play([], turn=7))
	eq({s: len(d.cards(s, "hand")) for s in SEATS}, {0: 1, 1: 1, 6: 0, 7: 1}, "hands")


@heldout
def swords_of_revealing_light():
	d = scene((72302403, 1, "hand"), *one_each())
	attacks = []
	last = Play([], turn=7, battle=True)
	last.handlers["select_battlecmd"] = lambda duel, m: attacks.append(len(m.data["attack"]))
	stage(d, Play([]), Play([72302403], turn=1), Play([], turn=6), last)
	eq(attacks, [0], "attacks of seat 7")


@heldout
def heat_wave_until_the_own_turn():
	# "until your next Draw Phase", written as "until the end of the next turn"
	d = scene((45141013, 0, "hand"), *[(71413901, s, "hand") for s in SEATS])
	seen = []

	def look(duel, m):
		if len(seen) < 5 and duel.turn > len(seen):
			seen.append(71413901 in [c["code"] for c in m.data["summon"]])
	p = Play([45141013])
	d.turn = 0
	stage(d, p)
	for s in (1, 6, 7, 0):
		d.turn += 1
		q = Play([], turn=s)
		q.handlers["select_idlecmd"] = look
		d.run(q, max_prompts=100, until=lambda duel, m: q.done)
	eq(seen, [False, False, False, True], "Normal Summon in the turns of the others and the own next turn")
	finish(d)


@heldout
def burden_of_the_mighty():
	d = scene((44947065, 6, "szone", 0, 1), *one_each())
	play(d, Play([]))
	d.lua("for _,s in ipairs{0,1,6,7} do Debug.Message(Duel.GetFieldGroup(s,LOCATION_MZONE,0):GetFirst():GetAttack()) end")
	eq(d.script_log[-4:], ["1600", "1600", "2000", "1600"], "ATK")


@heldout
def magic_cylinder():
	d, p = battle_scene(7, (62279055, 1, "szone", 0, 8), *one_each(), attack=WARWOLF, answers={1: 62279055}, opponent=1)
	stage(d, p)
	eq(d.lp(), {0: 8000, 1: 8000, 6: 8000, 7: 6000}, "LP")


@heldout
def sakuretsu_armor():
	d, p = battle_scene(7, (56120475, 6, "szone", 0, 8), *one_each(seats=(6, 7)), attack=WARWOLF, answers={6: 56120475})
	p.handlers["select_card"] = lambda duel, m: None
	stage(d, p)
	eq(monsters(d), {0: 0, 1: 0, 6: 1, 7: 0}, "monsters")


@heldout
def solemn_judgment():
	d = scene((WARWOLF, 0, "hand"), (41420027, 6, "szone", 0, 8))
	stage(d, Play([WARWOLF], {6: 41420027}))
	eq(monsters(d), {0: 0, 1: 0, 6: 0, 7: 0}, "monsters")
	eq(d.lp(), {0: 8000, 1: 8000, 6: 4000, 7: 8000}, "LP")


@heldout
def ash_blossom():
	d = scene((55144522, 0, "hand"), (14558127, 7, "hand"))
	stage(d, Play([55144522], {7: 14558127}))
	eq(len(d.cards(0, "hand")), 1, "cards drawn by Pot of Greed")


@heldout
def maxx_c():
	d = scene((23434538, 6, "hand"), (70095154, 0, "hand"), (55144522, 0, "hand"), *one_each(seats=(1,)))
	stage(d, Play([55144522, 70095154], {6: 23434538}))
	eq(len(d.cards(6, "hand")), 1, "draws for the turn player")
	d = scene((23434538, 6, "hand"), (70095154, 1, "hand"), (55144522, 1, "hand"), *one_each(seats=(0,)))
	d.start()
	p = Play([55144522, 70095154], {6: 23434538}, turn=1)
	p.handlers["select_chain"] = lambda duel, m: None if p.used else i32(-1)
	d.run(p, max_prompts=80, until=lambda duel, m: p.done)
	finish(d)
	eq(len(d.cards(6, "hand")), 1, "draws for another opponent")
	eq(p.asked, [], "asked")


@heldout
def droll_and_lock_bird():
	d = scene((32807846, 0, "hand"), (94145021, 7, "hand"), (55144522, 0, "hand"), (WARRIOR, 0, "deck"), (FILLER, 0, "deck"))
	stage(d, Play([32807846], {7: 94145021}))
	d.lua("for _,s in ipairs{0,1,6,7} do Debug.Message(tostring(Duel.IsPlayerCanDraw(s,1))) end")
	eq(d.script_log[-4:], ["false"] * 4, "can draw")


@heldout
def droll_and_lock_bird_not_for_the_one_who_added():
	d = scene((32807846, 0, "hand"), (94145021, 0, "hand"), (94145021, 6, "hand"), (WARRIOR, 0, "deck"), (FILLER, 0, "deck"))
	stage(d, Play([32807846]))
	offers = {m.player for m in d.messages if m.type == MSG["SELECT_CHAIN"] and any(c["code"] == 94145021 for c in m.data["chains"])}
	eq(offers, {6}, "who can use it")


@heldout
def morale_boost_player_three():
	d = scene((93671934, 7, "szone", 0, 1), (65169794, 6, "hand"), (WARWOLF, 6, "mzone"), (94192409, 1, "szone", 0, 8))
	d.start()
	p = Play([65169794], {1: 94192409}, turn=6, opponent=6)

	def pick(duel, m):
		i = [k for k, c in enumerate(m.data["cards"]) if c["con"] == 6]
		return resp_cards(i) if i and m.player == 1 else None
	p.handlers["select_card"] = pick
	hold = p.on_select_chain
	p.on_select_chain = lambda duel, m: hold(duel, m) if duel.lp()[6] == 9000 else i32(-1) if not m.data["forced"] else i32(0)
	d.run(p, max_prompts=250, until=lambda duel, m: p.done)
	finish(d)
	eq([m.raw for m in d.messages if m.name == "RECOVER"], [bytes([6]) + (1000).to_bytes(4, "little")], "LP gained")
	eq(d.lp()[6], 8000, "LP: +1000, -1000")


@heldout
def normal_summon_to_the_field_of_a_chosen_opponent():
	# The Winged Dragon of Ra - Sphere Mode: players 2 and 4 have three monsters to Tribute, player 3 doesn't
	d = scene((10000080, 0, "hand"), (WARWOLF, 6, "mzone", 0), *[(WARWOLF, s, "mzone", i) for s in (1, 7) for i in range(3)])
	p = play(d, Play([10000080], opponent=7))
	eq(p.asked, [(0, [1, 7])], "asked")
	eq({s: d.codes(s, "mzone") for s in SEATS}, {0: [], 1: [WARWOLF] * 3, 6: [WARWOLF], 7: [10000080]}, "monsters")


@heldout
def tremendous_fire_two_different_amounts():
	d = scene((46918794, 0, "hand"))
	play(d, Play([46918794], opponent=6))
	eq(d.lp(), {0: 7500, 1: 8000, 6: 7000, 7: 8000}, "LP")


@heldout
def ring_of_destruction_damages_its_user_and_that_opponent():
	d = scene((83555666, 0, "szone", 0, 8), *one_each())
	stage(d, Play([]), Play([], {0: 83555666}, turn=1, opponent=6, select_card=lambda duel, m: resp_cards([[c["con"] for c in m.data["cards"]].index(1)])))
	# usable in an opponent's turn: about that opponent
	eq(d.lp(), {0: 6000, 1: 6000, 6: 8000, 7: 8000}, "LP")


def flip(duel, m):
	return resp_idle(2, 0) if m.data["repos"] else None


@heldout
def cyber_jar_every_player():
	d = scene((34124316, 0, "mzone", 0, 8), *one_each(seats=(1, 6, 7)))
	for s in SEATS:
		for c in (FILLER, FILLER, WARWOLF, FILLER, WARWOLF, FILLER):
			d.add(c, s, "deck")
	d.start()
	p = Play([], select_idlecmd=flip)
	d.run(p, until=lambda duel, m: p.done)
	finish(d)
	eq({s: sorted(d.codes(s, "mzone")) for s in SEATS}, {s: [WARWOLF] * 2 for s in SEATS}, "monsters")
	eq({s: len(d.cards(s, "hand")) for s in SEATS}, {0: 4, 1: 3, 6: 3, 7: 3}, "hands")


@heldout
def morphing_jar_2_each_player_their_own_number():
	d = scene((79106360, 0, "mzone", 0, 8), (WARWOLF, 1, "mzone", 0), (WARWOLF, 1, "mzone", 1), (WARWOLF, 7, "mzone", 0))
	d.start()
	p = Play([], select_idlecmd=flip)
	d.run(p, until=lambda duel, m: p.done)
	finish(d)
	eq(monsters(d), {0: 1, 1: 2, 6: 0, 7: 1}, "monsters")


@heldout
def cracking_damages_every_owner():
	d = scene((32835363, 7, "szone", 0, 1), (53129443, 0, "hand"), *one_each(seats=(1, 6)))
	p = play(d, Play([53129443]))
	eq(d.lp(), {0: 8000, 1: 7200, 6: 7200, 7: 8000}, "LP")


@heldout
def black_garden_token_from_the_summoning_player():
	d = scene((71645242, 7, "fzone", 0, 1), (WARWOLF, 0, "hand"))
	p = play(d, Play([WARWOLF]))
	eq(sum(monsters(d).values()), 2, "monsters")
	eq(monsters(d)[0], 1, "monsters of the player who summoned")


@heldout
def ectoplasmer_the_turn_player_chooses_an_opponent():
	d = scene((97342942, 7, "szone", 0, 1), (WARWOLF, 1, "mzone"))
	p = stage(d, Play([]), Play([], turn=1, opponent=6))
	d.run(Play([], turn=1, opponent=6), until=lambda duel, m: m.name == "SELECT_IDLECMD" and m.player == 6)
	finish(d)
	eq(d.lp(), {0: 8000, 1: 8000, 6: 7000, 7: 8000}, "LP")


@heldout
def effects_that_only_check_the_opponent_dont_ask():
	# Naturia Stinkbug: "end the Battle Phase" is written as an action on the opponent
	d = scene((25866285, 6, "mzone", 0), (WARWOLF, 7, "mzone", 0))
	d.start()
	p = Play([], {6: 25866285}, turn=7, battle=True, attack=WARWOLF, opponent=6, yes=False)
	p.handlers["select_card"] = lambda duel, m: resp_cards([[c["code"] for c in m.data["cards"]].index(25866285)]) if any(c["code"] == 25866285 for c in m.data["cards"]) else None
	d.run(p, max_prompts=250, until=lambda duel, m: m.name == "SELECT_IDLECMD" and sum(x.name == "NEW_TURN" for x in duel.messages) == 5)
	finish(d)
	eq(p.answers, {}, "used")
	eq([a for a in p.asked if a[0] == 6], [], "asked")


@heldout
def contact_fusion_uses_only_cards_of_its_player():
	# the last parameter of the fusion functions is a player with flags above it
	d = scene((15661378, 0, "extra"), (WARWOLF, 0, "mzone", 0), (FILLER, 0, "mzone", 1), (34022970, 0, "mzone", 2), *one_each(seats=(1, 6, 7)))
	asked = []

	def materials(duel, m):
		asked.append((m.raw[1], m.raw[2]))
		return None
	p = play(d, Play([15661378], select_unselect_card=materials))
	eq(d.codes(0, "mzone"), [15661378], "field")
	eq(len(d.codes(0, "removed")), 3, "banished")
	eq(asked[0], (0, 1), "the first choice can be cancelled")
	eq(monsters(d), {0: 1, 1: 1, 6: 1, 7: 1}, "monsters")


@heldout
def armed_dragon_thunder_condition_checked_once():
	# its condition reads the chain, so it can only be checked while there is one
	d = scene((19153590, 1, "mzone", 0), *[(21546416, 1, "deck")] * 3, (WARWOLF, 1, "mzone", 1))
	d.start()
	p = Play([19153590, 21546416], turn=1)
	d.run(p, max_prompts=60, until=lambda duel, m: p.done and m.name == "SELECT_IDLECMD")
	finish(d)
	eq(sum(m.name == "CHAINING" and m.data["code"] == 21546416 for m in d.messages), 1, "activations")


def attack_targets(*cards):
	"""Monsters that WARWOLF of seat 7 can attack."""
	d = scene((WARWOLF, 7, "mzone", 0), *cards)
	d.start()
	seen = []
	p = Play([], turn=7, battle=True, attack=WARWOLF, yes=False)

	def pick(duel, m):
		seen.append(sorted((c["con"], c["code"]) for c in m.data["cards"]))
	p.handlers["select_card"] = pick
	d.run(p, max_prompts=80, until=lambda duel, m: bool(seen))
	finish(d)
	return seen[0]


@heldout
def lady_of_d_protects_only_the_dragons_of_its_player():
	eq(attack_targets((67511500, 0, "mzone", 0), (89631139, 0, "mzone", 1), (89631139, 6, "mzone", 1)),
	   [(0, 67511500), (6, 89631139)], "targets")


@heldout
def simorgh_sky_battle_without_winged_beasts_of_its_player():
	eq(attack_targets((57823578, 0, "szone", 0, 1), (50820852, 6, "mzone", 1), (WARWOLF, 1, "mzone", 1)),
	   sorted([(6, 50820852), (1, WARWOLF)]), "targets")


@heldout
def sinister_seeds_remembers_the_damaged_player():
	# "a monster you control was destroyed in face-up Attack Position by battle": a Token for each 500 damage taken
	d = scene((WARWOLF, 7, "mzone", 0), (732302, 1, "mzone", 0), (60406591, 1, "szone", 0, 8), (60406591, 6, "szone", 0, 8))
	d.start()
	p = Play([], {1: 60406591}, turn=7, battle=True, attack=WARWOLF, opponent=1, yes=False)
	d.run(p, max_prompts=120, until=lambda duel, m: p.done and m.name == "SELECT_BATTLECMD")
	finish(d)
	eq(monsters(d)[1], (8000 - d.lp()[1]) // 500, "Tokens")
	assert monsters(d)[1] >= 1


@heldout
def reasoning():
	d = scene((58577036, 0, "hand"))
	p = play(d, Play([58577036], opponent=7))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq([m.player for m in d.messages if m.type == MSG["ANNOUNCE_NUMBER"]], [7], "who declares")


@heldout
def question():
	d = scene((38723936, 0, "hand"), (WARWOLF, 0, "grave"), (FILLER, 0, "grave"))
	p = play(d, Play([38723936], opponent=6))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq([m.player for m in d.messages if m.name.startswith("ANNOUNCE")], [6], "who guesses")


@heldout
def hand_destruction():
	d = scene((74519184, 0, "hand"), *[(FILLER, s, "hand") for s in (0, 1, 1, 6, 6, 6, 7, 7)])
	p = play(d, Play([74519184]))
	eq(p.asked, [], "asked")
	eq({s: (len(d.cards(s, "hand")), len(d.cards(s, "grave"))) for s in SEATS},
	   {0: (2, 3), 1: (2, 2), 6: (3, 2), 7: (2, 2)}, "hand, Graveyard")


@heldout
def card_destruction():
	d = scene((72892473, 0, "hand"), *[(FILLER, s, "hand") for s in (0, 1, 1, 6, 6, 6, 7)])
	p = play(d, Play([72892473]))
	eq(p.asked, [], "asked")
	eq({s: (len(d.cards(s, "hand")), len(d.cards(s, "grave"))) for s in SEATS},
	   {0: (2, 3), 1: (2, 2), 6: (3, 3), 7: (1, 1)}, "hand, Graveyard")


@heldout
def morphing_jar():
	d = scene((33508719, 0, "mzone", 0, 8), *[(FILLER, s, "hand") for s in (0, 1, 6, 6)])
	p = Play([])

	def flip(duel, m):
		if m.data["repos"] and not p.used:
			p.used.append(33508719)
			return resp_idle(2, 0)
	p.handlers["select_idlecmd"] = flip
	play(d, p)
	eq(p.asked, [], "asked")
	eq({s: (len(d.cards(s, "hand")), len(d.cards(s, "grave"))) for s in SEATS},
	   {0: (5, 2), 1: (5, 1), 6: (5, 2), 7: (5, 0)}, "hand, Graveyard")


@heldout
def gorz():
	d, p = battle_scene(7, (44330098, 1, "hand"), (WARWOLF, 7, "mzone"), attack=WARWOLF, answers={1: 44330098}, opponent=1)
	stage(d, p)
	eq(d.codes(1, "mzone")[:1], [44330098], "summoned")
	eq(d.lp()[1], 6000, "LP")


@heldout
def gameciel():
	d = scene((55063751, 0, "hand"), *one_each(seats=(1, 6, 7)))
	p = Play([55063751], opponent=6)

	def pick(duel, m):
		at = [i for i, c in enumerate(m.data["cards"]) if c["con"] == 6]
		p.picks.append(sorted({c["con"] for c in m.data["cards"]}))
		return resp_cards([at[0]]) if at else None
	p.handlers["select_card"] = pick
	play(d, p)
	eq({s: d.codes(s, "mzone") for s in SEATS}, {0: [], 1: [WARWOLF], 6: [55063751], 7: [WARWOLF]}, "monsters")


@heldout
def exchange():
	marks = {0: 46986414, 1: 74677422, 6: 71625222, 7: 40640057}
	d = scene((5556668, 0, "hand"), *[(c, s, "hand") for s, c in marks.items()])
	p = Play([5556668])

	def pick(duel, m):
		return resp_cards([next(i for i, c in enumerate(m.data["cards"]) if c["code"] in marks.values())])
	p.handlers["select_card"] = pick
	play(d, p)
	eq(p.asked, [], "asked")
	eq({s: [c for c in d.codes(s, "hand") if c != FILLER] for s in SEATS},
	   {0: [marks[1]], 1: [marks[6]], 6: [marks[7]], 7: [marks[0]]}, "hands")


def attach(code):
	"""Gives a material to the monster of seat 0 or 7, at the start of the duel."""
	return ("local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_PREDRAW) e:SetCountLimit(1)"
	        f" e:SetOperation(function() local c=Duel.GetMatchingGroup(Card.IsCode,0,LOCATION_MZONE,LOCATION_MZONE,nil,{code}):GetFirst()"
	        " Duel.Overlay(c,Duel.GetFieldGroup(0,LOCATION_DECK,0):GetFirst()) end) Duel.RegisterEffect(e,0)")


def second(f):
	TESTS.append(("second", f))
	return f


BLADEDGE, SWORDS, TUNER, FROG = 59793705, 72302403, 46044841, 10456559


@second
def edge_hammer():
	d = scene((84361420, 0, "szone", 0, 8), (BLADEDGE, 0, "mzone"), *one_each(seats=(1, 6, 7)))
	p = stage(d, Play([84361420], opponent=6))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(monsters(d), {0: 0, 1: 1, 6: 0, 7: 1}, "monsters")
	eq(d.lp(), {0: 8000, 1: 8000, 6: 6000, 7: 8000}, "LP")


def flips(p, code):
	def flip(duel, m):
		if m.player == p.turn and code not in p.used:
			for i, c in enumerate(m.data["repos"]):
				if c["code"] == code:
					p.used.append(code)
					return resp_idle(2, i)
	p.handlers["select_idlecmd"] = flip
	return p


@second
def weather_report():
	d = scene((72053645, 0, "mzone", 0, 8), *[(SWORDS, s, "szone", 0, 1) for s in (1, 6, 7)])
	p = stage(d, flips(Play([], opponent=6), 72053645))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(spells(d), {0: 0, 1: 1, 6: 0, 7: 1}, "Swords")


@second
def kachi_kochi_dragon():
	d = scene((69069911, 7, "mzone"), (40640057, 1, "mzone", 0), (40640057, 1, "mzone", 1))
	p = Play([], turn=7, battle=True)
	p.handlers["select_yesno"] = lambda duel, m: i32(0)
	attacks = []

	def battle(duel, m):
		if m.data["attack"]:
			attacks.append(1)
			return resp_idle(1, 0)
	p.handlers["select_battlecmd"] = battle
	stage(d, p, lua=attach(69069911))
	eq(monsters(d), {0: 0, 1: 0, 6: 0, 7: 1}, "monsters")


@second
def ancient_gear_beast():
	d, p = battle_scene(7, (10509340, 7, "mzone"), (40640057, 1, "mzone"), *[(JAR, s, "szone", 0, 8) for s in (0, 1, 6)], attack=10509340)
	p.handlers["select_yesno"] = lambda duel, m: i32(0)
	seen = []
	attack_done = lambda duel: any(x.type == 114 for x in duel.messages)

	def before(duel, m):
		if m.data["chains"] and any(x.type == 110 for x in duel.messages) and not attack_done(duel):
			seen.append(m.player)
	p.handlers["select_chain"] = before
	stage(d, p)
	eq(monsters(d)[1], 0, "attacked")
	eq(seen, [], "players who could respond until the end of the Damage Step")


@second
def x_saber_pashuul():
	d = scene((23093604, 0, "mzone", 0, 4))
	stage(d, Play([]), Play([], turn=1), Play([], turn=6), Play([], turn=7))
	eq(d.lp(), {0: 5000, 1: 8000, 6: 8000, 7: 8000}, "LP")


@second
def winda():
	d, p = battle_scene(7, (54455435, 1, "mzone"), (WARWOLF, 7, "mzone"), (TUNER, 1, "deck"), (FILLER, 1, "deck"), attack=WARWOLF)
	p.handlers["select_yesno"] = lambda duel, m: i32(0)
	stage(d, p)
	eq(d.codes(1, "mzone"), [TUNER], "summoned")


@second
def flip_flop_frog():
	d = scene((81278754, 0, "mzone", 0, 8), *one_each(seats=(1, 6, 7)))
	p = stage(d, flips(Play([], opponent=6), 81278754))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(monsters(d), {0: 1, 1: 1, 6: 0, 7: 1}, "monsters")


@second
def sky_cavalry_centaurea():
	d, p = battle_scene(7, (36776089, 7, "mzone"), (FILLER, 6, "mzone"), attack=36776089)
	p.handlers["select_yesno"] = lambda duel, m: i32(0)
	stage(d, p, lua=attach(36776089))
	eq(monsters(d), {0: 0, 1: 0, 6: 0, 7: 1}, "monsters")
	eq(FILLER in d.codes(6, "hand"), True, "returned")


@second
def gaia_soul():
	d, p = battle_scene(7, (51355346, 7, "hand"), (40640057, 1, "mzone", 0, 4), (FILLER, 0, "mzone"), (FILLER, 6, "mzone"), attack=51355346)
	p.actions = [51355346]
	p.handlers["select_yesno"] = lambda duel, m: i32(0)
	p.handlers["select_card"] = lambda duel, m: resp_cards([next((i for i, c in enumerate(m.data["cards"]) if c["con"] == 1), 0)])
	stage(d, p)
	eq(d.lp(), {0: 8000, 1: 6200, 6: 8000, 7: 8000}, "LP")


@second
def poseidra():
	d = scene((47826112, 0, "hand"), *[(FROG, 0, "mzone", i) for i in range(3)], *one_each(seats=(1, 6, 7)),
	          *[(JAR, s, "szone", 0, 8) for s in (1, 6, 7)])
	p = stage(d, Play([47826112], opponent=6))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(spells(d), {0: 0, 1: 0, 6: 0, 7: 0}, "Spells and Traps")
	d.lua("for _,s in ipairs{1,6,7} do Debug.Message(Duel.GetFieldGroup(s,LOCATION_MZONE,0):GetFirst():GetAttack()) end")
	eq(d.script_log[-3:], ["2000", "1100", "2000"], "ATK")


@second
def dragons_fighting_spirit():
	d = scene((95697223, 0, "szone", 0, 8), (FILLER, 0, "mzone"), (WARWOLF, 1, "mzone"), (WARWOLF, 6, "mzone", 0), (WARWOLF, 6, "mzone", 1))
	p = stage(d, Play([95697223], opponent=6), lua="local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS)"
	          " e:SetCode(EVENT_DRAW) e:SetOperation(function() for c in Duel.GetFieldGroup(0,LOCATION_MZONE,LOCATION_MZONE):Iter() do"
	          " c:SetStatus(STATUS_SPSUMMON_TURN,true) end end) Duel.RegisterEffect(e,0)")
	eq(p.asked, [(0, [1, 6])], "asked")
	d.lua("local e=Duel.GetFieldGroup(0,LOCATION_MZONE,0):GetFirst():IsHasEffect(EFFECT_EXTRA_ATTACK) Debug.Message(e:GetValue())")
	eq(d.script_log[-1], "2", "additional attacks")


@second
def dark_end_dragon():
	d = scene((88643579, 0, "mzone"), *one_each(seats=(1, 6, 7)))
	p = stage(d, Play([88643579], opponent=7))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(monsters(d), {0: 1, 1: 1, 6: 1, 7: 0}, "monsters")


def ground(f):
	"""Faults found by the testing ground (ground.py, scopes.py)."""
	TESTS.append(("ground", f))
	return f


@ground
def armed_dragon_opponent_declared_before_the_cost():
	d = scene((73879377, 0, "mzone"), (WARWOLF, 0, "hand"), (WARRIOR, 1, "mzone"), (WARRIOR, 6, "mzone"))
	p = stage(d, Play([73879377], opponent=6))
	eq(p.asked, [(0, [1, 6])], "asked")
	eq(monsters(d), {0: 1, 1: 1, 6: 0, 7: 0}, "monsters")


IN_STANDBY = """local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_PHASE+PHASE_STANDBY) e:SetCountLimit(1)
e:SetOperation(function(e,tp) if Duel.GetTurnCount()==1 then %s end end) Duel.RegisterEffect(e,0)"""
SUMMON_XYZ = """local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_PHASE+PHASE_STANDBY) e:SetCountLimit(1)
e:SetOperation(function(e,tp) local c=Duel.GetFieldGroup(tp,LOCATION_EXTRA,0):GetFirst() if not c then return end
Duel.SpecialSummon(c,SUMMON_TYPE_XYZ,tp,tp,true,true,POS_FACEUP_ATTACK) Duel.Overlay(c,Duel.GetFieldGroup(tp,LOCATION_GRAVE,0)) end) Duel.RegisterEffect(e,0)"""


def laplacian(opponent):
	d = scene((88021907, 0, "extra"), *[(WARWOLF, 0, "grave")] * 3, (WARWOLF, 1, "hand"), (WARWOLF, 6, "hand"), (WARWOLF, 6, "mzone"), (JAR, 6, "szone", 0, 8))
	return stage(d, Play([], opponent=opponent, select_card=lambda duel, m: resp_cards(list(range(m.data["max"])))), lua=SUMMON_XYZ), d


@ground
def laplacian_materials_counted_for_one_opponent():
	p, d = laplacian(6)
	eq(p.asked, [(0, [1, 6])], "asked")
	eq([len(d.cards(6, x)) for x in ("mzone", "szone")], [0, 0], "cards of player 3")
	eq(len(d.cards(1, "hand")), 1, "hand of player 2")


@ground
def spatha_moves_a_monster_on_the_field_of_its_controller():
	summon = SUMMON_XYZ.replace("SUMMON_TYPE_XYZ,tp,tp,true,true,POS_FACEUP_ATTACK)", "0,tp,tp,true,true,POS_FACEUP_ATTACK,2)").replace(" Duel.Overlay(c,Duel.GetFieldGroup(tp,LOCATION_GRAVE,0))", "").replace("LOCATION_EXTRA", "LOCATION_GRAVE")
	d = scene((39528955, 0, "mzone", 5), (40640057, 0, "grave"), (WARWOLF, 6, "mzone", 2), (WARWOLF, 1, "mzone", 2))

	def target(duel, m):
		return resp_cards([next(i for i, c in enumerate(m.data["cards"]) if c["con"] == 6)])
	stage(d, Play([], opponent=1, select_card=target), lua=summon)
	eq([[c[0] for c in d.cards(s, "mzone")] for s in (1, 6)][0], [2], "monster of player 2")
	assert d.cards(6, "mzone")[0][0] != 2, "the monster didn't move"


def pick_controllers(*wanted):
	"""Chooses a card of each of these players in order, one by one; keeps whose cards were offered."""
	left, offers = list(wanted), []

	def pick(duel, m):
		cards = m.data["select"]
		offers.append(sorted({c["con"] for c in cards}))
		if not left:
			return i32(-1)
		seat = left.pop(0)
		return struct.pack("<ii", 1, next(i for i, c in enumerate(cards) if c["con"] == seat))
	return pick, offers


WYRM, EVACUATION = 93490856, 94192409


@ground
def swordsoul_blackout_two_cards_of_the_same_opponent():
	# "1 Wyrm monster you control and 2 cards your opponent controls", chosen from a single group
	pick, offers = pick_controllers(6, 0, 6)
	d = scene((14821890, 0, "szone", 0, 8), (WYRM, 0, "mzone"), (WARWOLF, 1, "mzone"),
	          *[(WARWOLF, s, "mzone", i) for s in (6, 7) for i in (0, 1)])
	p = stage(d, Play([14821890], opponent=6, select_unselect_card=pick))
	eq(p.asked, [(0, [6, 7])], "asked")
	eq(offers, [[0, 6], [0, 6], [6]], "players whose cards were offered")
	eq(monsters(d), {0: 0, 1: 1, 6: 0, 7: 2}, "monsters")


@ground
def goblin_biker_grand_crisis_one_card_of_each():
	# "1 "Goblin" monster you control and 1 monster your opponent controls": the first card chosen says which opponent
	goblin = 24079759
	d = scene((15094540, 0, "szone", 0, 1), (goblin, 0, "mzone"), *one_each(seats=(1, 6, 7)))
	pick, offers = pick_controllers(6, 0)
	stage(d, Play([15094540], opponent=6, select_unselect_card=pick))
	eq(offers, [[0, 6], [0]], "players whose cards were offered")
	eq(monsters(d), {0: 0, 1: 1, 6: 0, 7: 1}, "monsters")


@ground
def fire_king_sky_burn_when_everyone_has_fire_kings():
	# the script counts every monster that isn't "mine" as "my opponent's"
	d = scene((91703676, 0, "szone", 0, 8), *[(18621798, s, "mzone", i) for s in SEATS for i in (0, 1)])
	pick, offers = pick_controllers(0, 6, 0, 6)
	stage(d, Play([91703676], opponent=6, select_unselect_card=pick))
	eq({x for o in offers for x in o}, {0, 6}, "players whose cards were offered")


@ground
def amabie_every_player_gains():
	# its operation is written inside the call, without a name
	d = scene((2139640, 0, "hand"))
	stage(d, Play([2139640]))
	eq(d.lp(), {0: 8300, 1: 8300, 6: 8300, 7: 8300}, "LP")


@ground
def lycoris_only_the_opponent_who_drew_takes_damage():
	# "Each time a card(s) is added to your opponent's hand, inflict 200 damage to them for each", noted during the chain
	d = scene((35199656, 0, "mzone"), (EVACUATION, 0, "szone", 0, 8), *one_each(seats=(1, 6, 7)))

	def target(duel, m):
		return resp_cards([next(i for i, c in enumerate(m.data["cards"]) if c["con"] == 6)])
	stage(d, Play([EVACUATION], select_card=target))
	eq(WARWOLF in d.codes(6, "hand"), True, "returned")
	eq(d.lp(), {0: 8000, 1: 8000, 6: 7800, 7: 8000}, "LP")


@ground
def soul_levy_only_the_deck_of_the_opponent_who_summoned():
	# done after the chain in which the monster was Special Summoned
	d = scene((87844926, 0, "szone", 0, 1), (97077563, 6, "szone", 0, 8), (WARWOLF, 6, "grave"), (WARWOLF, 0, "grave"))
	stage(d, Play([], {6: 97077563}))
	eq({s: sum(c == FILLER for c in d.codes(s, "grave")) for s in SEATS}, {0: 0, 1: 0, 6: 3, 7: 0}, "sent to the GY")


@ground
def master_ogre_limit_only_for_the_player_with_face_up_monsters():
	d, p = battle_scene(0, (30286474, 0, "mzone"), (WARWOLF, 1, "mzone", 0, 8), (WARWOLF, 6, "mzone", 0), (WARRIOR, 6, "mzone", 1), attack=30286474)
	offers = []

	def choose(duel, m):
		offers.append(sorted((c["con"], c["code"]) for c in m.data["cards"]))
		return resp_cards([0])
	p.handlers["select_card"] = choose
	stage(d, p)
	eq(offers[:1], [[(1, WARWOLF), (6, WARWOLF)]], "monsters that can be attacked")


@ground
def nazuki_target_on_any_field_without_declaring_an_opponent():
	d = scene((41525660, 0, "mzone", 0), (WARWOLF, 6, "mzone", 2), (WARWOLF, 1, "mzone", 2))
	p = stage(d, Play([41525660], select_card=lambda duel, m: resp_cards([[c["con"] for c in m.data["cards"]].index(6)])))
	eq(p.asked, [], "asked")
	moves = [m.data for m in d.messages if m.name == "MOVE" and m.data["prev"]["loc"] == 4]
	eq([(x["cur"]["con"], abs(x["cur"]["seq"] - 2)) for x in moves], [(6, 1)], "moves")


@ground
def share_the_pain_one_opponent_tributes():
	d = scene((56830749, 0, "hand"), (WARWOLF, 0, "mzone"), (WARWOLF, 1, "mzone"), (WARWOLF, 6, "mzone"))
	p = stage(d, Play([56830749], opponent=6))
	eq(p.asked, [(0, [1, 6])], "asked")
	eq(monsters(d), {0: 0, 1: 1, 6: 0, 7: 0}, "monsters")


@ground
def durendal_every_hand_in_the_turn_of_an_opponent():
	d = scene((69840739, 0, "extra"), *[(WARWOLF, 0, "grave")] * 2, *[(FILLER, s, "hand") for s in (0, 1, 1, 6, 7)])
	stage(d, Play([]), Play([], {0: 69840739}, turn=1), lua=SUMMON_XYZ)
	link = next(i for i, m in enumerate(d.messages) if m.name == "CHAINING" and m.data["code"] == 69840739)
	drawn = {}
	for m in d.messages[link:]:
		if m.type == 74:
			break
		if m.type == 90:
			drawn[m.raw[0]] = drawn.get(m.raw[0], 0) + int.from_bytes(m.raw[1:5], "little")
	eq(drawn, {0: 2, 1: 2, 6: 1, 7: 1}, "cards drawn")


@ground
def smile_action_every_player_banishes():
	d = scene((47870325, 0, "hand"), *[(55144522, s, "grave") for s in SEATS])
	stage(d, Play([47870325]))
	eq({s: len(d.cards(s, "removed")) for s in SEATS}, {s: 1 for s in SEATS}, "banished")


@ground
def only_one_of_each_type_for_each_player():
	d = scene((24207889, 0, "szone", 0, 1), *one_each())
	stage(d, Play([]))
	eq(monsters(d), {s: 1 for s in SEATS}, "monsters of the same Type, one for each player")
	d = scene((24207889, 0, "szone", 0, 1), *one_each(), (WARWOLF, 6, "mzone", 1))
	stage(d, Play([]))
	eq(monsters(d), {s: 1 for s in SEATS}, "after player 3 had two")


@ground
def dark_magical_curtain_every_player_summons():
	d = scene((41350417, 0, "hand"), *[(46986414, s, "deck") for s in SEATS])
	stage(d, Play([41350417]))
	eq(monsters(d), {s: 1 for s in SEATS}, "monsters")


@ground
def revived_sky_god_every_hand_up_to_six():
	d = scene((59094601, 0, "szone", 0, 8), (10000020, 0, "grave"), *[(FILLER, s, "hand") for s in (0, 1, 1, 6, 6, 6)], *[(FILLER, s, "deck") for s in SEATS * 6])
	stage(d, Play([59094601]))
	eq({s: len(d.cards(s, "hand")) for s in SEATS}, {s: 6 for s in SEATS}, "hands")
	eq(monsters(d), {0: 1, 1: 0, 6: 0, 7: 0}, "monsters")


@ground
def link_monster_moves_in_the_zones_of_its_controller():
	# "Target 1 Link Monster on the field; move it": the zones are those of whoever controls the target
	d = scene((22198672, 0, "szone", 5), (56818742, 6, "mzone", 1), *[(WARRIOR, 1, "mzone", n) for n in range(5)])
	stage(d, Play([22198672]))
	place = [(s, c[0]) for s in SEATS for c in d.cards(s, "mzone") if c[1] == 56818742]
	eq(len(place) == 1 and place[0][0] == 6 and place[0][1] != 1, True, f"moved inside player 3's zones {place}")


@ground
def your_opponent_reveals_then_each_player_gains():
	d = scene((21501961, 0, "hand"), (21501961, 6, "deck"), (WARRIOR, 6, "mzone"))
	p = stage(d, Play([21501961], opponent=6))
	eq((p.asked[0], d.lp()), ((0, [1, 6, 7]), {s: 10000 for s in SEATS}), "one opponent chosen, everyone gains")


@ground
def dark_scheme_one_opponent_can_negate_it():
	cards = [(69402394, 0, "szone", 0, 8), *[(FILLER, s, loc) for s in SEATS for loc in ("hand", "hand", "hand", "deck", "deck", "deck", "deck")]]
	hands = lambda d: {s: len(d.cards(s, "grave")) for s in SEATS}
	d = scene(*cards)
	stage(d, Play([69402394], opponent=6, yes=True))
	eq(hands(d), {0: 1, 1: 0, 6: 1, 7: 0}, "player 3 discards 1 card and nothing else happens")
	d = scene(*cards)
	stage(d, Play([69402394], opponent=6, yes=False))
	eq(hands(d), {0: 3, 1: 2, 6: 2, 7: 2}, "player 3 says no and everyone discards 2")


@ground
def margin_trading_one_opponent_can_negate_it():
	cards = [(62632427, 0, "szone", 0, 8), *[(FILLER, s, loc) for s in SEATS for loc in ("hand", "deck", "deck", "deck", "deck")]]
	hands = lambda d: {s: (len(d.cards(s, "hand")), len(d.cards(s, "grave"))) for s in SEATS}
	d = scene(*cards)
	p = stage(d, Play([62632427], opponent=6, yes=True))
	eq(hands(d), {0: (2, 1), 1: (1, 0), 6: (0, 1), 7: (1, 0)}, "player 3 discards 1 card and nothing else happens")
	d = scene(*cards)
	p = stage(d, Play([62632427], opponent=6, yes=False))
	eq(hands(d), {0: (3, 1), 1: (2, 0), 6: (2, 0), 7: (2, 0)}, "player 3 says no and everyone gets a card")


@ground
def each_player_sends_cards_from_the_deck():
	decks = [(FILLER, s, "deck") for s in SEATS * 8]
	graves = lambda d: {s: len(d.cards(s, "grave")) for s in SEATS}
	d = scene((92219931, 0, "szone", 0, 8), *decks)
	stage(d, Play([92219931]))
	eq(graves(d), {0: 2, 1: 1, 6: 1, 7: 1}, "Simultaneous Loss: 1 card of every Deck")
	d = scene((45742626, 0, "extra"), *[(FILLER, 0, "grave")] * 2, *decks)
	stage(d, Play([]), Play([45742626]), lua=SUMMON_XYZ)
	eq({s: n for s, n in graves(d).items() if s}, {1: 5, 6: 5, 7: 5}, "Pilgrim Reaper: 5 cards of every Deck")


@ground
def card_scanner_reads_every_deck():
	d = scene((77066768, 0, "szone", 0), *[(FILLER, s, "deck") for s in SEATS * 3])
	stage(d, Play([77066768]))
	eq({len(d.cards(s, "hand")) for s in (1, 6, 7)}, {1}, "everyone adds the bottom card, a monster")


@ground
def matching_outfits_reads_every_deck():
	d = scene((94446564, 0, "szone", 0, 8), *[(FILLER, s, "deck") for s in SEATS * 3])
	stage(d, Play([94446564]))
	eq({len(d.cards(s, "hand")) for s in (1, 6, 7)}, {1}, "everyone adds the top card")


@ground
def kuraz_lets_the_owners_of_the_destroyed_cards_draw():
	d = scene((57666212, 0, "hand"), (FILLER, 0, "mzone", 0), (WARRIOR, 6, "mzone"), (WARWOLF, 7, "mzone"), *[(FILLER, s, "deck") for s in SEATS * 3])
	stage(d, Play([], yes=True, select_card=lambda duel, m: resp_cards(list(range(m.data["max"])))), lua=IN_STANDBY % "Duel.SpecialSummon(Duel.GetFieldGroup(tp,LOCATION_HAND,0):Filter(Card.IsCode,nil,57666212),0,tp,tp,true,true,POS_FACEUP)")
	lost = {s: len(d.cards(s, "grave")) for s in SEATS}
	eq((sum(lost.values()), {s: len(d.cards(s, "hand")) - (s == 0) for s in SEATS}), (2, lost), "cards drawn, as many as each player lost")


@ground
def grave_of_enkindling_brings_back_a_monster_of_everyone():
	d, p = battle_scene(7, (84136000, 0, "szone", 0, 8), (WARRIOR, 0, "mzone"), (FILLER, 1, "mzone"), (FILLER, 6, "mzone"), (WARWOLF, 7, "mzone"), *[(WARRIOR, s, "grave") for s in SEATS], attack=WARWOLF, answers={0: 84136000}, opponent=0,
	                    select_card=lambda duel, m: resp_cards([[c["con"] for c in m.data["cards"]].index(0) if 0 in [c["con"] for c in m.data["cards"]] else 0]))
	play(d, p, 300)
	eq({s: sum(c[1] == WARRIOR for c in d.cards(s, "mzone")) for s in SEATS}, dict.fromkeys(SEATS, 1), "monsters back")


@ground
def mecha_dog_marron_hurts_everyone_or_one_opponent():
	d = scene((94667532, 0, "mzone"))
	stage(d, Play([], opponent=6), lua=IN_STANDBY % "Duel.Destroy(Duel.GetFieldGroup(tp,LOCATION_MZONE,0),REASON_EFFECT)")
	eq(d.lp(), {0: 8000, 1: 8000, 6: 7000, 7: 8000}, "not destroyed by battle: one opponent")


@ground
def opponent_declared_when_the_text_only_announces_the_damage():
	"""The target functions of these scripts only announce "damage to 1-tp" or look whether a card exists."""
	for code, others in ((80045583, []), (22634473, [(89631139, 0, "mzone"), *[(70095154, s, "mzone") for s in (1, 6, 7)]])):
		d = scene((code, 0, "szone", 0, 8) if others else (code, 0, "mzone"), *others)
		d.start()
		p = Play([code], opponent=6)
		d.run(p, max_prompts=60, until=lambda duel, m: p.done)
		names = [m.type for m in d.messages if m.type in (MSG_CHAIN_SOLVING, MSG["SELECT_OPPONENT"])]
		eq(names[:2], [MSG["SELECT_OPPONENT"], MSG_CHAIN_SOLVING], f"{code}: chosen on activation")
		if not others:
			eq(d.lp(), {0: 8000, 1: 8000, 6: 7500, 7: 8000}, "LP")


@ground
def kashtira_big_bang_leaves_every_player_one_monster():
	"""The script names the players "turn player" and "the other one"; the text says "a player"."""
	monsters = [(FILLER, s, "mzone", i) for s in (0, 1, 6, 7) for i in range(1 if s == 7 else 3)]
	d = scene((33925864, 0, "szone", 0, 8), (48626373, 0, "mzone", 4), *monsters)
	d.start()
	p = play(d, Play([33925864]))
	eq(p.asked, [], "asked")
	eq({s: len(d.cards(s, "mzone")) for s in (0, 1, 6, 7)}, {0: 1, 1: 1, 6: 1, 7: 1}, "monsters left")


@ground
def opponent_declared_for_an_effect_used_with_the_activation_of_its_card():
	"""Hecahands Bait is flipped up and its effect is used at once: declared then, not on resolution."""
	d = scene((43932352, 0, "szone", 0, 10), (18321034, 0, "mzone", 0), *one_each(seats=(1, 6, 7)))
	d.start()
	p = Play([43932352], opponent=6)
	when = []
	ask = p.on_select_opponent

	def on_select_opponent(duel, m):
		when.append("CHAIN_SOLVING" if any(x.type == 72 for x in duel.messages) else "activation")
		return ask(duel, m)

	p.on_select_opponent = on_select_opponent
	play(d, p)
	eq(when, ["activation"], "declared")
	eq({s: len(d.cards(s, "mzone")) for s in (0, 1, 6, 7)}, {0: 1, 1: 1, 6: 0, 7: 1}, "monsters")


def attack_of(d, seat):
	"""ATK of the only monster of that player."""
	n, info = C.c_uint32(), QueryInfo(0x100, seat, LOC["mzone"], 0, 0)
	raw = C.string_at(lib.OCG_DuelQueryLocation(d.ptr, C.byref(n), C.byref(info)), n.value)
	return struct.unpack_from("<i", raw, raw.index(struct.pack("<HI", 8, 0x100)) + 6)[0]


def fields(d, place="mzone"):
	return {s: len(d.cards(s, place)) for s in SEATS}


@ground
def one_card_on_each_field_is_one_on_every_field():
	"""Rulebook p. 15. Ningirsu (sends, no target), Gravelstorm (targets) and Radish Horse (each target loses ATK)."""
	table_ = one_each(seats=(1, 6, 7))
	d = scene((30194529, 0, "mzone", 0), *table_)
	eq(play(d, Play([30194529])).asked, [], "asked")
	eq(fields(d), {0: 0, 1: 0, 6: 0, 7: 0}, "Ningirsu")
	d = scene((48135190, 0, "szone", 1, 10), *[(43932352, s, "szone", 0, 5) for s in SEATS])
	play(d, Play([48135190]))
	eq(fields(d, "szone"), {0: 0, 1: 0, 6: 0, 7: 0}, "Gravelstorm")
	d = scene((71863024, 0, "mzone", 0), *table_)
	play(d, Play([71863024]))
	atk = {s: attack_of(d, s) for s in SEATS}
	eq(all(atk[s] < 3000 for s in (1, 6, 7)), True, f"Radish Horse {atk}")


@ground
def one_card_on_each_field_needs_every_field():
	"""Without a monster on one of the fields, Ret-time Reviver Emit-ter can't be used. A fixed total needs one opponent."""
	for seats, usable in (((0, 1, 6, 7), True), ((0, 1, 6), False)):
		d = scene((55702233, 0, "grave"), *one_each(seats=seats))
		d.start()
		p = Play([55702233])
		try:
			play(d, p)
			used = True
		except AssertionError:
			used = False
		eq(used, usable, f"monsters of {seats}")


@ground
def tribute_burial_banishes_from_every_gy():
	for seats in ((0, 1, 6, 7), (0, 1, 6)):
		d = scene((80230510, 0, "hand"), (FILLER, 0, "hand"), *[(WARWOLF, s, "grave") for s in seats])
		p = Play([80230510, FILLER])
		try:
			play(d, p)
		except AssertionError:
			eq(seats, (0, 1, 6), "a GY without monsters stops it")
			continue
		eq(len(seats), 4, "monsters in the GYs")
		eq(fields(d, "removed"), {0: 1, 1: 1, 6: 1, 7: 1}, "banished")


@ground
def lp_differences_with_every_opponent_add_up():
	"""Ancient Sacred Wyvern counts both ways, Elemental HERO Air Neos only the opponents with more LP, Psychic Sword at most 2000."""
	for code, gain in ((25958491, 4000 + 2000 - 2000), (11502550, 2000)):
		d = scene((code, 0, "mzone", 0))
		base = attack_of(d, 0)
		d.lua(" Duel.SetLP(0,8000) Duel.SetLP(1,4000) Duel.SetLP(6,6000) Duel.SetLP(7,10000)")
		play(d, Play([]))
		eq(attack_of(d, 0) - base, gain, f"{code}: ATK gained")


@ground
def mulcharmy_hand_limit_is_about_an_opponent_chosen_in_the_end_phase():
	for code in (42141493, 84192580, 87126721):
		d = scene((code, 0, "hand"), *[(FILLER, 0, "hand")] * 12, (WARWOLF, 1, "mzone"), *[(WARWOLF, 6, "mzone", i) for i in range(3)], (WARWOLF, 7, "mzone"))
		d.start()
		p = Play([code], opponent=6)
		d.run(p, max_prompts=80, until=lambda duel, m: p.done)
		eq(p.asked, [], f"{code}: asked on activation")
		deck = len(d.cards(0, "deck"))
		d.run(p, max_prompts=80, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > 1)
		finish(d)
		eq((p.asked, len(d.cards(0, "deck")) - deck), ([(0, [1, 6, 7])], 13 - (3 + 6)), f"{code}: asked, and cards shuffled into the Deck")


@ground
def what_happens_later_is_about_the_same_opponent_or_one_chosen_then():
	"""Prediction Princess Astromorrigan chooses in the End Phase."""
	d = scene((5010422, 0, "mzone", 0, 8), *[(WARWOLF, s, "mzone", 1, 4) for s in (1, 6, 7)])
	d.start()
	d.lua(IN_STANDBY % "Duel.ChangePosition(Duel.GetFieldGroup(tp,LOCATION_MZONE,0),POS_FACEUP_DEFENSE)")
	p = Play([], opponent=6)
	d.run(p, max_prompts=80, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > 1)
	finish(d)
	eq((p.asked, monsters(d), d.lp()), ([(0, [1, 6, 7])], {0: 1, 1: 1, 6: 0, 7: 1}, {0: 8000, 1: 8000, 6: 7500, 7: 8000}), "asked, monsters and LP")


@rulebook
def book_of_eclipse_chooses_an_opponent_with_facedown_monsters():
	d = scene((35480699, 0, "hand"), (WARWOLF, 0, "mzone"), (WARWOLF, 1, "mzone"), *[(WARWOLF, 6, "mzone", i) for i in range(2)], players=4)
	d.start()
	p = Play([35480699], opponent=6)
	d.run(p, max_prompts=80, until=lambda duel, m: p.done)
	eq(p.asked, [], "asked on activation")
	d.run(p, max_prompts=80, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > 1)
	finish(d)
	eq((p.asked, {s: len(d.cards(s, "hand")) for s in (6, 7)}), ([(0, [1, 6])], {6: 2, 7: 0}), "asked in the End Phase, and cards drawn")


@ground
def counts_and_comparisons_with_every_opponent():
	"""War Rock Skyler counts the monsters of all the opponents. One opponent with fewer monsters destroys Starduston."""
	skyler, starduston = 72554862, 95403418
	d = scene((skyler, 0, "mzone"), (WARWOLF, 1, "mzone"), (WARWOLF, 6, "mzone"), (WARWOLF, 6, "mzone", 1), (WARWOLF, 7, "mzone"))
	play(d, Play([]))
	eq(attack_of(d, 0), 2200 + 4 * 100, "ATK of War Rock Skyler")
	for mine, left in ((1, 1), (2, 1)):
		d = scene((starduston, 0, "mzone", 0), *[(WARWOLF, 0, "mzone", i) for i in range(1, mine)], *[(WARWOLF, s, "mzone", i) for s in (1, 6, 7) for i in range(1 if s == 6 else 3)])
		play(d, Play([]))
		eq(len(d.cards(0, "mzone")), left, f"{mine} monsters against 3, 1 and 3")


@ground
def marauding_captain_protects_the_warriors_of_every_player():
	"""Literal: monsters of opponents cannot attack Warriors, whoever controls them."""
	captain = 2460565
	eq(attack_targets((captain, 0, "mzone", 0, 1), (WARRIOR, 0, "mzone", 1, 1), (WARRIOR, 1, "mzone", 0, 1), (FILLER, 1, "mzone", 1, 1), (FILLER, 6, "mzone", 0, 1), (WARRIOR, 6, "mzone", 1, 1)),
	   sorted([(0, captain), (1, FILLER), (6, FILLER)]), "monsters that can be attacked")


@ground
def cards_of_each_player_are_all_compared_at_once():
	"""Matching Outfits: the same type only if all are. Fukubiki: the single highest ATK wins, a tie for it is a tie for all."""
	spell, places = 12580477, ("hand", "removed", "grave", "deck")
	for odd in (None, 1, 6, 7):
		d = scene((94446564, 0, "szone", 1, 10), *[(spell if s == odd else FILLER, s, "deck") for s in SEATS])
		play(d, Play([94446564]))
		counts = {p: sum(len([c for c in d.cards(s, p) if c[1] in (spell, FILLER)]) for s in SEATS) for p in places}
		eq((counts["hand"], counts["removed"]), (5, 0) if odd is None else (1, 4), f"Matching Outfits, other type for {odd}, with the card drawn for the turn")
	low, middle = 1184620, WARWOLF
	for deck, result in (((middle, low, FILLER, low), {0: "grave", 1: "grave", 6: "hand", 7: "grave"}),
	                     ((FILLER, middle, low, middle), {0: "hand", 1: "grave", 6: "grave", 7: "grave"}),
	                     ((FILLER, low, FILLER, middle), {s: "deck" for s in SEATS})):
		# (the Decks are shuffled first)
		d = SeatDuel(4)
		d.add(54927180, 0, "szone", 1, pos=10)
		for c, s in zip(deck, SEATS):
			for _ in range(5):
				d.add(c, s, "deck")
		play(d, Play([54927180]))
		counts = {s: {p: len([c for c in d.cards(s, p) if c[1] != 54927180]) for p in places} for s in SEATS}
		eq({s: (c["hand"] - (s == 0), c["grave"]) for s, c in counts.items()}, {s: (p == "hand", p == "grave") for s, p in result.items()}, f"Fukubiki {deck}")


@ground
def two_for_one_team_needs_the_same_type_from_everyone():
	trap, spell = 4206964, 12580477
	def pick(duel, m):
		others = [i for i, c in enumerate(m.data["cards"]) if c["code"] != FILLER]
		return resp_cards((others or list(range(m.data["max"])))[:m.data["max"]])
	def after(*hands):
		d = scene((89928517, 0, "mzone"), *[(c, s, "hand") for c, s in zip(hands, SEATS)])
		play(d, Play([89928517], yes=True, select_card=pick))
		return {s: tuple(len(d.cards(s, p)) - (s == 0 and p in ("hand", "mzone")) for p in ("hand", "mzone", "grave")) for s in SEATS}
	eq(after(*[WARWOLF] * 4), dict.fromkeys(SEATS, (0, 1, 0)), "all monsters: Special Summoned")
	eq(after(*[spell] * 4), dict.fromkeys(SEATS, (3, 0, 0)), "all Spells: 2 cards drawn")
	eq(after(*[trap] * 4), dict.fromkeys(SEATS, (1, 0, 2)), "all Traps: 2 cards to the GY")
	eq(after(spell, spell, trap, spell), dict.fromkeys(SEATS, (1, 0, 0)), "one differs: nothing")


@ground
def subspace_battle_compares_three_times():
	"""Each time the highest ATK goes to the hand, the others are destroyed and cost 500 LP each."""
	low = 1184620
	d = scene((89693655, 0, "szone", 1, 10), *[(c, s, "deck") for s, c in zip(SEATS, (WARWOLF, low, FILLER, low)) for _ in range(4)])
	def pick(duel, m):
		codes = [c["code"] for c in m.data["cards"]]
		return resp_cards([codes.index(next(c for c in (WARWOLF, low, FILLER) if c in codes))])
	play(d, Play([89693655], select_card=pick))
	eq({s: (len(d.cards(s, "hand")), sum(c[1] in (WARWOLF, low, FILLER) for c in d.cards(s, "grave"))) for s in SEATS}, {0: (1, 3), 1: (0, 3), 6: (3, 0), 7: (0, 3)}, "hand (and the card drawn for the turn) and GY")
	eq(d.lp(), {0: 6500, 1: 6500, 6: 8000, 7: 6500}, "LP")


@ground
def junk_gardna_knows_whose_monster_was_targeted():
	"""The operation asks "does my opponent still control the target?": nobody has to be declared for it."""
	for seat in (0, 7):
		# (its second effect targets a monster of any player when it goes to the GY; 19230407 destroys a target)
		d = scene((37993923, 0, "mzone", 0), (FILLER, 0, "mzone", 1), (FILLER, 1, "mzone", 0), (FILLER, 7, "mzone", 0),
		          (19230407, 0, "hand"))
		d.start()
		wanted = [(37993923, 0), (FILLER, seat)]
		p = Play([19230407])

		def pick(duel, m):
			want = wanted.pop(0)
			return i32(0) + i32(1) + i32([(c["code"], c["con"]) for c in m.data["cards"]].index(want))

		p.on_select_card = pick
		play(d, p)
		eq((wanted, p.asked), ([], []), "targets left, opponents asked")
		eq({s for s in SEATS for c in d.cards(s, "mzone") if c[2] != 1}, {seat}, "changed")


@ground
def seventh_emperors_damage_for_the_own_hand():
	d = scene((83888009, 0, "hand"), *[(FILLER, s, "hand") for s in (1, 6, 6, 7, 7, 7)])
	d.start()
	d.lua("""local e=Effect.CreateEffect(Duel.GetFieldGroup(0,LOCATION_HAND,0):GetFirst()) e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_PHASE+PHASE_END)
e:SetCountLimit(1) e:SetOperation(c83888009.damop) Duel.RegisterEffect(e,0)""")
	p = Play([])
	d.run(p, max_prompts=60, until=lambda duel, m: duel.lp()[7] < 8000)
	eq(d.lp(), {0: 8000 - 300 * len(d.cards(0, "hand")), 1: 7700, 6: 7400, 7: 7100}, "LP")


@ground
def destruction_ring_burns_everyone():
	d = scene((21219755, 0, "szone", 0, 8), (WARRIOR, 0, "mzone"))
	stage(d, Play([21219755]))
	eq((monsters(d)[0], d.lp()), (0, {s: 7000 for s in SEATS}), "one monster destroyed, 1000 damage to each player")


@ground
def gossip_shadow_makes_every_player_draw():
	d = scene((71166481, 0, "extra"), *[(FILLER, 0, "grave")] * 2, (73879377, 1, "mzone"), (WARWOLF, 1, "hand"), (WARRIOR, 6, "mzone"), *[(FILLER, s, "deck") for s in SEATS * 3])
	stage(d, Play([]), Play([73879377], answers={0: 71166481}, opponent=6, turn=1), lua=SUMMON_XYZ)
	eq(({s: len(d.cards(s, "hand")) for s in (0, 6, 7)}, monsters(d)[6]), ({0: 2, 6: 1, 7: 1}, 1), "everyone draws and nothing is destroyed")


@ground
def girsu_tokens_go_to_every_field():
	"""1 Token "to both players' fields": both players means all players."""
	d = scene((69811710, 0, "mzone"))
	p = stage(d, Play([69811710]))
	eq(p.asked, [], "asked")
	eq(monsters(d), {0: 2, 1: 1, 6: 1, 7: 1}, "monsters")
	# a full field stops it
	d = scene((69811710, 0, "mzone"), *[(FILLER, 6, "mzone", i) for i in range(5)])
	stage(d, Play([]))
	eq(monsters(d), {0: 1, 1: 0, 6: 5, 7: 0}, "monsters with a full field")


@ground
def lists_with_a_value_for_each_player():
	# "you can only use this effect ... once per turn for each Attribute": each player has their own list
	d = scene((60018643, 0, "mzone"))
	d.start()
	d.run(Play([]), max_prompts=6)
	d.lua("""local s=c60018643 s.attr_list[0]=0 s.attr_list[1]=0
	for _,p in ipairs{0,1,6,7} do local e=Effect.CreateEffect(Duel.GetFieldGroup(0,LOCATION_MZONE,0):GetFirst()) e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_ADJUST) e:SetCountLimit(1)
	e:SetOperation(function(e,tp) s.attr_list[tp]=s.attr_list[tp]|(1<<p) Debug.Message("LIST "..p.." "..s.attr_list[tp]) end) Duel.RegisterEffect(e,p) end""", "lists.lua")
	d.run(Play([], turn=1), max_prompts=20)
	eq(sorted({x for x in d.script_log if x.startswith("LIST")}), [f"LIST {p} {1 << p}" for p in SEATS], "lists")


# The examples of the rulebook that aren't tested above (pp. 11 to 19)
POT, COMPULSORY, KUNOZAN = 55144522, 94192409, 11384280   # KUNOZAN is Cannon Soldier


def query(d, *expressions):
	"""Values of Lua expressions, with the numbers of the seats."""
	before = len(d.script_log)
	d.lua(" ".join(f"Debug.Message(tostring({x}))" for x in expressions))
	return d.script_log[before:]


def mine(what, loc="LOCATION_MZONE"):
	return f"Duel.GetFieldGroup(0,{loc},0):Filter(Card.IsCode,nil,{what}):GetFirst()"


def summoned(code, how="0", loc="LOCATION_HAND"):
	"""That monster of seat 0 is Special Summoned in the first Standby Phase, as if by `how`."""
	return IN_STANDBY % f"Duel.SpecialSummon({mine(code, loc)},{how},tp,tp,true,true,POS_FACEUP)"


def codes_only(*wanted):
	"""Picks the wanted cards when they are there."""
	def pick(duel, m):
		found = [i for i, c in enumerate(m.data["cards"]) if c["code"] in wanted]
		return resp_cards(found[:m.data["max"]]) if len(found) >= max(m.data["min"], 1) else None
	return pick


def cards_of(*seats):
	"""Picks a card of the first of those seats that has one there."""
	def pick(duel, m):
		found = [i for s in seats for i, c in enumerate(m.data["cards"]) if c["con"] == s]
		return resp_cards(found[:m.data["min"] or 1]) if found else None
	return pick


def attack(code, target, *cards, **handlers):
	"""Seat 7 attacks a monster of seat `target` with its monster."""
	d = scene(*cards)
	d.start()
	p = Play([], turn=7, battle=True, attack=code, select_card=cards_of(target), **handlers)
	return d, p


def runs_to_next_turn(d, p, turns=1):
	d.run(p, max_prompts=400, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > turns)
	finish(d)


@rulebook
def columns_are_about_the_player_in_front():
	"""p. 11. Mekk-Knight Purple Nightfall, and Kuro-Obi Karate Spirit and Prey of the Jirai Gumo for effects about "your opponent"."""
	for seat, there in ((1, False), (6, False), (7, True)):
		d = scene((28692962, 0, "hand"), (WARWOLF, seat, "mzone", 2), (JAR, seat, "szone", 2, 8))
		eq(28692962 in offered(d, Play([]), key="spsummon"), there, f"Purple Nightfall, two cards of seat {seat} in a column")
	d = scene((79176962, 0, "mzone", 2), (FILLER, 0, "hand"), *[(JAR, s, "szone", i, 10) for s in (1, 6, 7) for i in range(5)])
	p = play(d, Play([79176962]))
	eq((p.asked, spells(d)), ([], {0: 0, 1: 5, 6: 5, 7: 4}), "Fantastic Striborg: asked, and Spells and Traps left")


@rulebook
def vassal_token_stays_when_its_owner_is_removed():
	"""p. 12, Mithra the Thunder Vassal."""
	d = scene((22404675, 0, "hand"), *one_each(seats=(1, 6, 7)))
	p = play(d, Play([22404675], opponent=6))
	eq((p.asked, monsters(d)), ([(0, [1, 6, 7])], {0: 1, 1: 1, 6: 2, 7: 1}), "asked, and monsters with the Token")
	d.lua("Duel.SetLP(0,0)")
	d.run(Play([], turn=1), max_prompts=20)
	eq((list(d.eliminated()), monsters(d)), ([0], {0: 0, 1: 1, 6: 2, 7: 1}), "after its owner lost")


@rulebook
def eradicator_epidemic_virus_affects_one_opponent():
	"""p. 13. It goes on after its player is removed."""
	d = scene((54974237, 0, "szone", 0, 10), (46986414, 0, "mzone"), *[(POT, s, "hand") for s in (1, 6, 7)], *[(POT, s, "szone", 0, 10) for s in (1, 6, 7)], (POT, 6, "deck"))
	p = Play([54974237], opponent=6)
	play(d, p)
	eq((p.asked, {s: len(d.cards(s, "grave")) for s in (1, 6, 7)}), ([(0, [1, 6, 7])], {1: 0, 6: 2, 7: 0}), "asked, and Spells destroyed")
	d.lua("Duel.SetLP(0,0)")
	runs_to_next_turn(d, Play([], turn=-1), 3)
	eq((list(d.eliminated()), len(d.cards(6, "grave"))), ([0], 3), "the player of the Virus is out, and the Spell that was drawn")


@rulebook
def zaborg_sends_cards_of_every_extra_deck():
	"""p. 14."""
	d = scene((87602890, 0, "hand"), (WARWOLF, 0, "mzone", 0), (WARWOLF, 0, "mzone", 1), *[(23995346, s, "extra") for s in SEATS for _ in range(10)])
	play(d, Play([87602890]))
	eq(fields(d, "extra"), dict.fromkeys(SEATS, 2), "Extra Decks after 8 cards each")


@rulebook
def gift_exchange_goes_around():
	"""p. 15."""
	marks = {0: 46986414, 1: 74677422, 6: 71625222, 7: 40640057}
	d = scene((82257940, 0, "hand"), *[(c, s, "deck") for s, c in marks.items()], (FILLER, 0, "deck"))
	d.start()
	p = Play([82257940], select_card=codes_only(*marks.values()))
	d.run(p, max_prompts=80, until=lambda duel, m: p.done)
	eq(fields(d, "removed"), dict.fromkeys(SEATS, 1), "banished")
	runs_to_next_turn(d, p)
	eq({s: [m for m in marks.values() if m in d.codes(s, "hand")] for s in SEATS}, {0: [marks[1]], 1: [marks[6]], 6: [marks[7]], 7: [marks[0]]}, "cards added to the hands")


@rulebook
def fossil_fusion_works_without_its_protection():
	"""p. 15. The protection needs monsters from all the GYs."""
	rock, skull = 13039848, 86520461   # Giant Soldier of Stone, Fossil Warrior Skull Bone
	for players, protected in ((4, False), (3, False), (2, True)):
		d = table(4)
		for c, s, place in ((59419719, 0, "hand"), (skull, 0, "extra"), (rock, 0, "grave"), (WARWOLF, 1, "grave")):
			d.add(c, s, place)
		d.start()
		for s in (7, 6)[:4 - players]:
			d.lua(f"Duel.SetLP({s},0)")
		p = Play([59419719])
		d.run(p, max_prompts=80, until=lambda duel, m: p.done)
		finish(d)
		eq(query(d, f"{mine(skull)}:IsHasEffect(EFFECT_CANNOT_BE_EFFECT_TARGET)~=nil"), [str(protected).lower()], f"protected with {players} players")


@rulebook
def primera_primus_destroys_one_card_of_a_chosen_opponent():
	"""p. 15, "2 cards (1 on each field)"."""
	d = scene((8841431, 0, "extra"), (JAR, 0, "szone", 0, 10), (61950680, 0, "grave"), *one_each(seats=(1, 6, 7)))
	p = Play([], opponent=6, select_unselect_card=lambda duel, m: struct.pack("<ii", 1, len(m.data["select"]) - 1) if m.data["select"] else None)
	stage(d, p, lua=summoned(8841431, "SUMMON_TYPE_SYNCHRO", "LOCATION_EXTRA"))
	eq([m.type for m in d.messages if m.type in (MSG_CHAIN_SOLVING, MSG["SELECT_OPPONENT"])], [MSG_CHAIN_SOLVING, MSG["SELECT_OPPONENT"]], "chosen on resolution")
	eq((p.asked, [monsters(d)[s] for s in (1, 6, 7)], monsters(d)[0] + spells(d)[0]), ([(0, [1, 6, 7])], [1, 0, 1], 1), "asked, monsters left, and own cards left")


@rulebook
def appropriate_counts_the_draws_of_every_opponent():
	"""p. 16."""
	d = scene((48539234, 0, "szone", 0, 10), (POT, 1, "hand"), (POT, 6, "hand"))
	stage(d, Play([]), Play([POT], {0: 48539234}, turn=1), Play([POT], turn=6))
	eq(len(d.cards(0, "hand")), 1 + 2, "cards drawn by its player")


@rulebook
def minor_goblin_official_hits_each_opponent():
	"""p. 16. One opponent with 3000 LP is enough to activate it."""
	d = scene((1918087, 0, "szone", 0, 10))
	d.lua(" Duel.SetLP(6,3000)")
	stage(d, Play([1918087]), *[Play([], turn=s) for s in (1, 6, 7)])
	eq(d.lp(), {0: 8000, 1: 7500, 6: 2500, 7: 7500}, "LP")


@rulebook
def attacking_an_own_monster_is_still_a_battle_with_that_opponent():
	"""pp. 16 and 17. Blue-Eyes Chaos MAX attacks seat 1, who changes the target with Attack Guidance Armor."""
	chaos, armor = 55410871, 3103067
	d, p = attack(chaos, 1, (chaos, 7, "mzone", 0), (WARWOLF, 7, "mzone", 1, 4), (WARWOLF, 1, "mzone"), (armor, 1, "szone", 0, 10), (WARWOLF, 0, "mzone"), (WARWOLF, 6, "mzone"))
	p.handlers["select_chain"] = lambda duel, m: i32(1) if m.player == 1 and len(m.data["chains"]) == 2 else None
	p.handlers["select_card"] = lambda duel, m: (cards_of(1) if m.player == 7 else cards_of(7))(duel, m)
	d.run(p, max_prompts=150, until=lambda duel, m: p.done)
	finish(d)
	eq((d.lp(), monsters(d)), ({0: 8000, 1: 8000 - 2 * (4000 - 100), 6: 8000, 7: 8000}, {0: 1, 1: 1, 6: 1, 7: 1}), "LP and monsters")


@rulebook
def balerdroch_banishes_a_monster_of_anyone():
	"""p. 18."""
	doom, mezuki = 39185163, 92826944
	d = scene((doom, 0, "mzone"), (mezuki, 0, "grave"), (doom, 0, "grave"), *one_each(seats=(1, 6, 7)), *[(WARWOLF, s, "grave") for s in (1, 6, 7)])
	seen = []
	def pick(duel, m):
		seen.append({(c["con"], c["loc"]) for c in m.data["cards"]})
		return cards_of(6)(duel, m)
	play(d, Play([mezuki], {0: doom}, select_card=pick, select_option=lambda duel, m: i32(len(m.data["options"]) - 1)))
	eq({(s, LOC[p]) for s in (1, 6, 7) for p in ("mzone", "grave")} | {(0, LOC["mzone"])} <= seen[-1], True, f"monsters that can be banished {seen}")
	eq(fields(d, "removed"), {0: 1, 1: 0, 6: 1, 7: 0}, "banished, with Mezuki")


@rulebook
def diffusion_wave_motion_attacks_everyone():
	"""p. 18."""
	d = scene((87880531, 7, "hand"), (46986414, 7, "mzone"), *[(WARWOLF, s, "mzone", i) for s in (0, 1, 6) for i in range(2)])
	d.start()
	p = Play([87880531], turn=7, battle=True)
	p.handlers["select_battlecmd"] = lambda duel, m: resp_idle(1, 0) if m.player == 7 and m.data["attack"] else None
	d.run(p, max_prompts=300, until=lambda duel, m: p.done)
	finish(d)
	eq((p.asked, monsters(d)), ([], {0: 0, 1: 0, 6: 0, 7: 1}), "asked, and monsters left")


@rulebook
def rune_eyes_is_unaffected_by_every_opponent():
	"""p. 18."""
	rune, odd, poly = 1516510, 16178681, 24094653
	for how, left in (("SUMMON_TYPE_PENDULUM", 1), ("0", 0)):
		d = scene((rune, 0, "extra"), (odd, 0, "hand"), (46986414, 0, "hand"), (poly, 0, "hand"), (COMPULSORY, 1, "szone", 0, 10), (COMPULSORY, 7, "szone", 0, 10))
		d.start()
		d.lua(summoned(odd, how))
		used = []
		def respond(duel, m):
			if m.player in (1, 7) and rune in duel.codes(0, "mzone") and m.data["chains"] and m.player not in used:
				used.append(m.player)
				return i32(0)
		materials = lambda duel, m: struct.pack("<ii", 1, next((i for i, c in enumerate(m.data["select"]) if c["code"] in (odd, 46986414)), 0)) if m.data["select"] else None
		p = Play([poly], select_card=codes_only(rune), select_chain=respond, select_unselect_card=materials)
		d.run(p, max_prompts=150, until=lambda duel, m: p.done)
		finish(d)
		eq((sorted(used), d.codes(0, "mzone").count(rune)), ([1, 7], left), f"traps used on it, and Rune-Eyes left, material summoned as {how}")


@rulebook
def dark_magic_expanded_is_about_every_opponent():
	"""p. 18."""
	expanded, magician = 111280, 46986414
	d = scene((expanded, 0, "hand"), (magician, 0, "mzone"), (magician, 0, "grave"), (magician, 0, "grave"), (POT, 0, "hand"), *[(COMPULSORY, s, "szone", 0, 10) for s in (1, 6, 7)])
	could = []
	def respond(duel, m):
		types = [x.type for x in duel.messages]
		if m.player and m.data["chains"] and (types + [MSG["CHAINING"]]).index(MSG["CHAINING"]) < len(types) and MSG_CHAIN_SOLVING not in types[len(types) - types[::-1].index(MSG["CHAINING"]):]:
			could.append((m.player, types.count(MSG["CHAINING"])))
	play(d, Play([expanded, POT], select_chain=respond))
	eq(could, [(s, 1) for s in (1, 6, 7)], "opponents who could respond to the first Spell and to the second")
	eq(query(d, *[f"{mine(magician)}:IsHasEffect(EFFECT_IMMUNE_EFFECT)~=nil"]), ["true"], "Dark Magician is unaffected")


@rulebook
def nobody_responds_to_borreload_dragon():
	"""p. 18."""
	d = scene((31833038, 0, "mzone", 5), *one_each(seats=(1, 6, 7)), *[(COMPULSORY, s, "szone", 0, 10) for s in (1, 6, 7)])
	could = []
	def respond(duel, m):
		types = [x.type for x in duel.messages]
		if m.player and m.data["chains"] and MSG["CHAINING"] in types and MSG_CHAIN_SOLVING not in types:
			could.append(m.player)
	play(d, Play([31833038], select_chain=respond))
	eq(could, [], "opponents who could respond")
	d = scene((POT, 0, "hand"), *one_each(seats=(1, 6, 7)), *[(COMPULSORY, s, "szone", 0, 10) for s in (1, 6, 7)])
	play(d, Play([POT], select_chain=respond))
	eq(could, [1, 6, 7], "opponents who could respond to Pot of Greed")


@rulebook
def bergamot_pierces_only_opponents_with_less_lp():
	"""p. 18."""
	bergamot = 85967160
	for seat, damage in ((0, 2400 - 100), (1, 0)):
		d, p = attack(bergamot, seat, (bergamot, 7, "mzone"), *[(WARWOLF, s, "mzone", 0, 4) for s in (0, 1, 6)])
		d.lua(" Duel.SetLP(0,7000) Duel.SetLP(1,9000)")
		before = {0: 7000, 1: 9000, 6: 8000, 7: 8000}
		d.run(p, max_prompts=150, until=lambda duel, m: p.done)
		finish(d)
		eq(d.lp(), {**before, seat: before[seat] - damage}, f"LP after attacking seat {seat}")


@rulebook
def arcana_triumph_joker():
	"""p. 19."""
	joker = 93880808
	d = scene((joker, 0, "mzone"), (WARWOLF, 0, "hand"), *[(FILLER, 6, "hand")] * 3, (FILLER, 7, "hand"), *one_each(seats=(1, 6, 7)))
	seen = []
	def look(duel, m):
		if m.player == 0 and not seen:
			seen.append((attack_of(duel, 0), sum(len(duel.cards(s, "hand")) for s in SEATS)))
	p = play(d, Play([joker], opponent=6, select_idlecmd=look))
	eq(seen, [(500 * 6, 6)], "ATK and cards in the hands")
	eq((p.asked, monsters(d)), ([(0, [1, 6, 7])], {0: 1, 1: 1, 6: 0, 7: 1}), "asked, and monsters")


@rulebook
def ojama_king_blocks_three_zones_of_one_opponent():
	"""p. 19."""
	d = scene((90140980, 0, "extra"))
	p = Play([], opponent=6)
	stage(d, p, lua=summoned(90140980, "SUMMON_TYPE_FUSION", "LOCATION_EXTRA"))
	eq(p.asked, [(0, [1, 6, 7])], "asked")
	eq(query(d, *[f"Duel.GetLocationCount({s},LOCATION_MZONE)" for s in (1, 6, 7)]), ["5", "2", "5"], "Monster Zones that can be used")


@rulebook
def mystic_mine_compares_with_each_opponent():
	"""p. 19."""
	mine_ = 76375976
	d = scene((mine_, 0, "fzone", 0, 5), *[(WARWOLF, s, "mzone", i) for s, n in ((0, 2), (1, 3), (6, 1), (7, 2)) for i in range(n)])
	play(d, Play([]))
	eq(query(d, *[f"Duel.IsPlayerAffectedByEffect({s},EFFECT_CANNOT_ACTIVATE)~=nil" for s in SEATS]), ["true", "true", "false", "false"], "can't activate monster effects")
	for last, left in ((1, 0), (2, 1)):
		d = scene((mine_, 0, "fzone", 0, 5), *one_each(seats=(0, 1, 6)), *[(WARWOLF, 7, "mzone", i) for i in range(last)])
		d.start()
		runs_to_next_turn(d, Play([]))
		eq(d.codes(0, "szone").count(mine_), left, f"left when the last player has {last} monsters")


@rulebook
def bystial_dis_pater_and_the_deck_of_the_card():
	"""p. 19."""
	pater, target = 27572350, 46986414
	seen = []
	d = scene((pater, 0, "mzone"), *[(target, s, "removed") for s in SEATS])
	def look(duel, m):
		seen.append({c["con"] for c in m.data["cards"]})
		return cards_of(6)(duel, m)
	play(d, Play([pater], select_card=look))
	eq((seen[0], monsters(d)[0]), (set(SEATS), 2), "banished monsters that can be targeted, and monsters after the Summon")
	for owner, soldiers, damage in ((0, 0, 500), (6, 1, 0), (1, 1, 500), (7, 1, 500)):
		d = scene((pater, 0, "mzone"), (KUNOZAN, 6, "mzone"), (WARWOLF, 6, "mzone", 1), *[(target, s, "removed") for s in SEATS])
		stage(d, Play([]), Play([], turn=1), Play([KUNOZAN], {0: pater}, turn=6, opponent=1, select_unselect_card=lambda duel, m: struct.pack("<ii", 1, 1), select_card=lambda duel, m: (cards_of(owner) if m.player == 0 else codes_only(WARWOLF))(duel, m)))
		eq((d.codes(6, "mzone").count(KUNOZAN), 8000 - d.lp()[1]), (soldiers, damage), f"card of seat {owner}: Cannon Soldier left, and damage")


@rulebook
def guardian_chimera_destroys_cards_of_one_opponent():
	"""p. 19."""
	chimera, poly = 11321089, 24094653
	d = scene((chimera, 0, "extra"), (poly, 0, "hand"), (WARWOLF, 0, "hand"), (WARRIOR, 0, "mzone", 0), (46986414, 0, "mzone", 1), *[(JAR, s, "szone", i, 10) for s in (1, 6, 7) for i in range(3)])
	p = play(d, Play([poly], opponent=6))
	# (3 materials: a card is drawn for each one from the hand, a card is destroyed for each one from the field)
	drawn = len(d.cards(0, "hand"))
	eq((p.asked, spells(d), drawn in (1, 2)), ([(0, [1, 6, 7])], {0: 0, 1: 3, 6: 3 - (3 - drawn), 7: 3}, True), "asked, Traps left, and hand")


@rulebook
def chengying_banishes_from_the_field_and_gy_of_one_opponent():
	"""p. 19."""
	chengying = 96633955
	d = scene((chengying, 0, "mzone"), *one_each(seats=(1, 6, 7)), *[(WARWOLF, s, "grave") for s in (1, 6, 7)])
	p = Play([], opponent=6)
	stage(d, p, lua=IN_STANDBY % "Duel.Remove(Duel.GetFieldGroup(tp,LOCATION_DECK,0):GetFirst(),POS_FACEUP,REASON_EFFECT)")
	eq((p.asked, monsters(d), fields(d, "grave")), ([(0, [1, 6, 7])], {0: 1, 1: 1, 6: 0, 7: 1}, {0: 0, 1: 1, 6: 0, 7: 1}), "asked, monsters and GYs")
	eq([attack_of(d, s) for s in (0, 1, 7)], [3300, 1700, 1700], "ATK, with 3 banished cards")


@ground
def after_then_the_opponent_is_chosen_while_resolving():
	"""Nothing before "then" is about an opponent, so that part chooses one: Ultimate Fusion, and Xyz Reflect without "you can"."""
	def chosen(p):
		when, ask = [], p.on_select_opponent
		p.on_select_opponent = lambda duel, m: when.append(MSG_CHAIN_SOLVING in [x.type for x in duel.messages]) or ask(duel, m)
		return when
	d = scene((71143015, 0, "hand"), (23995346, 0, "extra"), *[(FILLER, 0, "mzone", i) for i in range(3)], *one_each(seats=(1, 6, 7)))
	d.start()
	p = Play([71143015], opponent=6)
	when = chosen(p)
	play(d, p)
	eq((when, [len(d.cards(s, "mzone")) for s in (1, 6, 7)]), ([True], [1, 0, 1]), "Ultimate Fusion: chosen while resolving, and monsters")
	# "it gains 600 ATK, then you can destroy all monsters your opponent controls with lower original ATK"
	d = scene((15725501, 0, "hand"), (70781052, 0, "mzone", 0), *one_each(seats=(1, 6, 7)))
	d.start()
	p = Play([15725501], opponent=6)
	when = chosen(p)
	play(d, p)
	eq((when, [len(d.cards(s, "mzone")) for s in (1, 6, 7)]), ([True], [1, 0, 1]), "Makourai: chosen while resolving, and monsters")


@ground
def shaddoll_schism_chooses_after_the_fusion_summon():
	"""Only an opponent with a monster of the same Attribute is offered."""
	schism, construct, beast = 21011044, 20366274, 3717252
	d = scene((schism, 0, "szone", 0, 10), (construct, 0, "extra"), (beast, 0, "mzone", 0), (FILLER, 0, "mzone", 1), (FILLER, 1, "mzone"), (WARWOLF, 6, "mzone"), (FILLER, 7, "mzone"))
	p = Play([schism], opponent=7)
	stage(d, p)
	eq((p.asked, [monsters(d)[s] for s in (1, 6, 7)]), ([(0, [1, 7])], [1, 1, 0]), "asked, and monsters")


@ground
def one_opponent_is_enough_for_a_condition_after_then():
	"""Whirlwind Fur Hire, "if your opponent controls 2 or more monsters": three opponents with 1 each aren't enough."""
	whirlwind = 53557529
	for monsters_of, summoned_monsters in (((1, 1, 1), 1), ((0, 2, 0), 2)):
		d = scene((whirlwind, 0, "hand"), *[(WARWOLF, s, "mzone", i) for s, n in zip((1, 6, 7), monsters_of) for i in range(n)],
			*[(c, 0, "deck") for c in (31467949, 36205132, 94073244)])
		p = Play([whirlwind])
		stage(d, p)
		eq((p.asked, monsters(d)[0]), ([], summoned_monsters), f"asked, and monsters summoned {monsters_of}")


@ground
def ante_compares_and_shows_every_card():
	"""The highest Level wins and all the others lose; a tie for it is a tie for all. Every card is shown to everyone."""
	ante = 34236961
	for hands, losers in (((WARWOLF, FILLER, WARWOLF, POT), (0, 6, 7)), ((FILLER, FILLER, WARWOLF, POT), ()), ((POT, POT, POT, POT), ())):
		d = scene((ante, 0, "szone", 1, 10), *[(c, s, "hand") for c, s in zip(hands, SEATS)])
		play(d, Play([ante], select_card=codes_only(WARWOLF, POT)))
		eq(d.lp(), {s: 7000 if s in losers else 8000 for s in SEATS}, f"LP {hands}")
		eq({s: len([c for c in d.cards(s, "grave") if c[1] != ante]) for s in SEATS}, {s: int(s in losers) for s in SEATS}, "GYs")
		shown = {(m.raw[0], m.raw[9]) for m in d.messages if m.type == MSG_CONFIRM_CARDS}
		eq(shown >= {(a, b) for a in SEATS for b in SEATS if a != b}, True, f"who saw whose card {shown}")


@ground
def the_same_number_of_cards_on_each_field():
	"""Dark Rebellion Xyz Dragon of the Four Heavenly Dragons."""
	dragon = 90091224
	d = scene((dragon, 0, "extra"), *[(JAR, s, "szone", i, 10) for s, n in ((0, 5), (1, 4), (6, 2), (7, 5)) for i in range(n)])
	everything = lambda duel, m: struct.pack("<ii", 1, 0) if m.data["select"] else None
	stage(d, Play([], select_unselect_card=everything), lua=summoned(dragon, "0", "LOCATION_EXTRA"))
	left = [a - b for a, b in zip((6, 4, 2, 5), [len(d.cards(s, "szone")) + len(d.cards(s, "mzone")) for s in SEATS])]
	eq(left, [2, 2, 2, 2], "cards destroyed of each player")


def lasts(d, first, sign, turns=10):
	"""Turns at whose start a Lua expression is true. The first turn is played with `first`."""
	d.start()
	res, turn = [], [1]
	p = first
	while turn[0] < turns:
		d.run(p, max_prompts=400, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > turn[0])
		assert not p.actions, f"not used: {p.actions}"
		turn[0] = sum(x.type == MSG["NEW_TURN"] for x in d.messages)
		if query(d, sign)[0].endswith("true"):
			res.append(turn[0])
		p = Play([])
	finish(d)
	return res


@ground
def the_third_standby_phase_of_a_player():
	"""Ledger of Legerdemain: 3 own Standby Phases are turns 5, 9 and 13 with 4 players, 4, 7 and 10 with 3."""
	ledger = 56256517
	for players, back in ((4, 13), (3, 10)):
		d = scene((ledger, 0, "hand"), players=players)
		banished = lasts(d, Play([ledger]), "Duel.GetFieldGroupCount(0,LOCATION_REMOVED,0)==3", back + 2)
		eq(banished, list(range(2, back + 1)), f"turns that started with the cards banished, {players} players")


@ground
def until_the_end_of_the_opponents_next_turn():
	"""Blizzard Dragon: the turn of the opponent it targeted. Drum Dragon and Soundproofed, about nobody: the next opponent."""
	blizzard, sound, drum = 61802346, 42314669, 77799846
	for target, last in ((1, 2), (6, 3), (7, 4)):
		d = scene((blizzard, 0, "mzone"), *one_each(seats=(1, 6, 7)))
		held = lasts(d, Play([blizzard], opponent=target, select_card=cards_of(target)), f"Duel.GetFieldGroup({target},LOCATION_MZONE,0):GetFirst():IsHasEffect(EFFECT_CANNOT_ATTACK)~=nil", 6)
		eq(held, list(range(2, last + 1)), f"turns for seat {target}")
	d = scene((sound, 0, "hand"))
	held = lasts(d, Play([sound]), "Duel.IsPlayerAffectedByEffect(6,EFFECT_CANNOT_SPECIAL_SUMMON)~=nil", 5)
	eq(held, [2], "turns of Soundproofed")


@ground
def until_the_next_turn_of_its_controller():
	"""Spider Web: a monster of seat 7 attacks in turn 4 and is held until the end of turn 8."""
	web = 69408987
	d = scene((web, 0, "szone", 5, 5), (WARWOLF, 7, "mzone"), *one_each(JAR, seats=(1, 6)))
	d.start()
	p = Play([], turn=7, battle=True, attack=WARWOLF)
	d.run(p, max_prompts=400, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > 4)
	held = []
	for turn in range(5, 11):
		if query(d, "Duel.GetFieldGroup(7,LOCATION_MZONE,0):GetFirst():IsHasEffect(EFFECT_CANNOT_CHANGE_POSITION)~=nil")[0].endswith("true"):
			held.append(turn)
		d.run(Play([]), max_prompts=400, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > turn)
	finish(d)
	eq(held, [5, 6, 7, 8], "turns")


@ground
def an_opponent_did_it_while_none_is_chosen():
	"""Mandstrong (destroyed by an opponent), Jauzah (a monster owned by an opponent), Dis Pater (a card of an opponent)."""
	stone, jauzah, hecahands, typhoon = 37021315, 67021206, 18321034, 5318639
	next_turn = lambda n: lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > n
	for by in (1, 6, 7):
		d = scene((WARWOLF, 0, "grave"), (stone, 0, "hand"), (typhoon, by, "hand"))
		d.start()
		d.lua(IN_STANDBY % f"Duel.SSet(tp,{mine(stone, 'LOCATION_HAND')})")
		p = Play([typhoon], turn=by, answers={0: stone}, opponent=0, select_card=cards_of(0))
		d.run(p, max_prompts=400, until=next_turn(SEATS.index(by) + 1))
		finish(d)
		eq([c[1] for c in d.cards(0, "mzone")], [stone], f"Special Summoned, destroyed by {by}")
	for owner in (1, 6, 7):
		d = scene((jauzah, 0, "extra"), (hecahands, 0, "mzone"), (WARWOLF, owner, "mzone"))
		stage(d, *[Play([], turn=s) for s in SEATS], Play([jauzah]), lua=IN_STANDBY % f"Duel.GetControl(Duel.GetFieldGroup({owner},LOCATION_MZONE,0),0)")
		eq([c[1] for c in d.cards(0, "mzone")], [jauzah], f"Summoned with a monster of {owner}")


@ground
def damage_to_the_owner_of_each_card():
	"""Skull Invitation, with a card of seat 0, 1 and 7 sent to the GY at once by seat 0."""
	skull = 98139712
	d = scene((skull, 0, "szone", 0, 5), *one_each(seats=(0, 1, 7)), (FILLER, 7, "mzone", 1))
	stage(d, Play([]), lua=IN_STANDBY % "Duel.SendtoGrave(Duel.GetFieldGroup(0,LOCATION_MZONE,0)+Duel.GetFieldGroup(1,LOCATION_MZONE,0)+Duel.GetFieldGroup(7,LOCATION_MZONE,0),REASON_EFFECT)")
	eq(d.lp(), {0: 7700, 1: 7700, 6: 8000, 7: 7400}, "LP")


@ground
def during_your_opponents_turn_is_about_the_turn_player():
	"""Ruling 11. Effect Veiler, and Physical Double, whose script only checks that it isn't their player's turn."""
	veiler, double = 97268402, 63442604
	effect_monster = 83488497
	in_turn_of = lambda seat: lambda duel, m: [x.type for x in duel.messages].count(MSG["NEW_TURN"]) > SEATS.index(seat)
	for turn in (1, 6, 7):
		d = scene((veiler, 0, "hand"), *[(effect_monster, s, "mzone") for s in (1, 6, 7)])
		p = Play([], answers={0: veiler}, turn=turn)
		seen = []
		p.handlers["select_card"] = lambda duel, m: seen.append({c["con"] for c in m.data["cards"]})
		d.start()
		d.run(Play([]), max_prompts=200, until=in_turn_of(turn))
		d.run(p, max_prompts=200, until=lambda duel, m: bool(seen))
		finish(d)
		eq((p.answers, p.asked, seen), ({}, [], [{turn}]), f"Effect Veiler in the turn of {turn}")
		d = scene((double, 0, "szone", 0, 10), (WARWOLF, turn, "mzone"), *[(FILLER, s, "mzone") for s in (1, 6, 7) if s != turn])
		p = Play([], answers={0: double}, turn=turn)
		d.start()
		d.run(Play([]), max_prompts=200, until=in_turn_of(turn))
		d.run(p, max_prompts=200, until=lambda duel, m: d.cards(0, "mzone"))
		finish(d)
		eq((p.asked, query(d, "Duel.GetFieldGroup(0,LOCATION_MZONE,0):GetFirst():GetAttack()")[0].split()[-1]), ([], "2000"), f"Physical Double in the turn of {turn}")
	# monsters lose ATK in the turn of their player only: Curse of the Shadow Prison
	curse = 81788994
	d = scene((curse, 0, "szone", 5, 5), *one_each(seats=(1, 6, 7)))
	d.start()
	d.lua(IN_STANDBY % f"{mine(curse, 'LOCATION_SZONE')}:AddCounter(0x16,3)")
	weak = {}
	for turn in range(2, 6):
		d.run(Play([]), max_prompts=400, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) >= turn)
		weak[turn] = [s for s in (1, 6, 7) if attack_of(d, s) < 2000]
	finish(d)
	eq(weak, {2: [1], 3: [6], 4: [7], 5: []}, "who loses ATK in each turn")


@ground
def mulcharmy_can_choose_an_opponent_whose_limit_is_not_exceeded():
	"""Ruling 12: 12 cards in the hand, and one opponent who controls 9, one who controls 1, and one who controls none."""
	code = 84192580
	for chosen in (6, 7, 1):
		d = scene((code, 0, "hand"), *[(FILLER, 0, "hand")] * 12, (WARWOLF, 1, "mzone"), *[(WARWOLF, 6, "mzone", i) for i in range(5)], *[(JAR, 6, "szone", i, 10) for i in range(4)])
		d.start()
		p = Play([code], opponent=chosen)
		d.run(p, max_prompts=80, until=lambda duel, m: p.done)
		deck, hand = len(d.cards(0, "deck")), len(d.cards(0, "hand"))
		d.run(p, max_prompts=80, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > 1)
		finish(d)
		limit = {6: 9, 7: 0, 1: 1}[chosen] + 6
		eq((p.asked, len(d.cards(0, "deck")) - deck), ([(0, [1, 6, 7])], max(hand - limit, 0)), f"{hand} cards in the hand, chosen {chosen}")


@ground
def the_next_standby_phase_of_a_player_from_any_turn():
	"""The Deep Grave, activated in the turn of each player, always Summons in turn 5."""
	grave = 17688543
	for turn in SEATS:
		d = scene((grave, 0, "szone", 0, 10), (WARWOLF, 0, "grave"))
		d.start()
		reached = lambda n: lambda duel, m: [x.type for x in duel.messages].count(MSG["NEW_TURN"]) >= n
		d.run(Play([]), max_prompts=400, until=reached(SEATS.index(turn) + 1))
		p = Play([grave], turn=0) if turn == 0 else Play([], answers={0: grave}, turn=turn)
		d.run(p, max_prompts=400, until=reached(5))
		eq(monsters(d)[0], 0, f"monsters before turn 5, activated by {turn}")
		d.run(Play([]), max_prompts=400, until=lambda duel, m: m.name == "SELECT_IDLECMD")
		finish(d)
		eq((p.actions, p.answers, monsters(d)[0]), ([], {}, 1), f"monsters in turn 5, activated by {turn}")


@ground
def the_opponent_is_who_did_it_when_the_script_says_it_was_not_me():
	"""Row 3C of the decision guide: Star Mine, and Black Catbat with the damage of Lycoris. Nobody is asked."""
	star, hole, catbat, lycoris = 49407319, 53129443, 94626871, 35199656
	for by in (1, 6, 7):
		d = scene((star, 0, "mzone"), (hole, by, "hand"))
		d.start()
		p = Play([hole], turn=by, opponent=0)
		asked = Play([])
		d.run(asked, max_prompts=400, until=lambda duel, m: sum(x.type == MSG["NEW_TURN"] for x in duel.messages) > SEATS.index(by))
		d.run(p, max_prompts=400, until=lambda duel, m: p.done)
		finish(d)
		eq((p.asked, d.lp()), ([], {s: 6000 if s in (0, by) else 8000 for s in SEATS}), f"Star Mine, destroyed by {by}")
	d = scene((catbat, 0, "mzone", 1), (lycoris, 0, "mzone", 2), *one_each(seats=(1, 6, 7)))
	p, weak = Play([]), {}

	def idle(duel, m):
		weak[m.player] = [s for s in (1, 6, 7) if attack_of(d, s) < 2000]
		return Play.on_select_idlecmd(p, duel, m)
	p.handlers["select_idlecmd"] = idle
	d.start()
	d.run(p, max_prompts=400, until=lambda duel, m: 7 in weak)
	finish(d)
	eq((p.asked, weak, d.lp()), ([], {0: [], 1: [1], 6: [6], 7: [7]}, {0: 8000, 1: 7800, 6: 7800, 7: 7800}), "Black Catbat")


@ground
def duel_academy_asks_on_activation():
	"""Row 3F: "You can inflict 1000 damage to your opponent" shows the opponent only while resolving."""
	academy, dinosaur, spell = 5833312, 37265642, 38199696
	d = scene((academy, 0, "szone", 5, 5), (dinosaur, 0, "mzone"), (spell, 0, "hand"))
	p = Play([spell], opponent=6)
	order = []
	p.handlers["select_opponent"] = lambda duel, m: (order.append([x.type for x in duel.messages].count(MSG_CHAIN_SOLVING)), Play.on_select_opponent(p, duel, m))[1]
	stage(d, p)
	eq(d.lp()[6], 7000, "LP")
	eq(len(p.asked), 1, "asked")


@ground
def zexal_force_asks_nobody():
	"""Its first effect is not about an opponent, and its second only checks the LP of one."""
	force = 36224040
	d = scene((force, 0, "hand"), (84013237, 0, "mzone"), (66970002, 0, "extra"), *[(76080032, 0, "deck")] * 8)
	p = Play([force])
	stage(d, p)
	eq(([c[1] for c in d.cards(0, "mzone")], p.asked), ([66970002], []), "Special Summoned, nobody asked")


@ground
def two_cards_in_the_field_zones_means_two_or_more():
	"""Ruling 14: Vaylantz World and Jungle Dweller with 1 to 4 cards in the Field Zones."""
	world, wissen, dweller, other, typhoon = 49568943, 75952542, 73490417, 5833312, 5318639
	target = "Duel.GetFieldGroup(0,LOCATION_MZONE,0):Filter(Card.IsCode,nil,%d):GetFirst():IsCanBeEffectTarget(Duel.GetFieldGroup(1,LOCATION_SZONE,0):GetFirst():GetActivateEffect())" % dweller
	for zones in range(1, 5):
		fields_ = [(other, s, "szone", 5, 5) for s in SEATS[1:zones]]
		for card in (world, wissen):
			d = scene((card, 0, "szone", 5, 5), *fields_, (WARRIOR, 0, "szone", 1, 5), (83488497, 0, "mzone", 2), *[(83488497, s, "mzone", 2) for s in (1, 6, 7)])
			eq(card in offered(d, Play([])), zones > 1, f"{card} with {zones} Field Spells")
		d = scene((other, 0, "szone", 5, 5), *fields_, (dweller, 0, "mzone"), (typhoon, 1, "szone", 0, 10))
		d.start()
		can = query(d, target)
		finish(d)
		eq(can, [str(zones < 2).lower()], f"Jungle Dweller can be targeted with {zones} Field Spells")


def set_(code, seat, zone=0):
	return code, seat, "szone", zone, 10


def when_asked(*cards, card, opponent=6, players=4, lua=None, **more):
	"""Seat 0 uses `card`. ("activation" or "resolution" for each time an opponent was asked for, duel, policy)"""
	d = scene(*cards, players=players)
	p, when = Play([card], opponent=opponent, **more), []
	ask = p.on_select_opponent
	p.on_select_opponent = lambda duel, m: when.append("resolution" if MSG_CHAIN_SOLVING in [x.type for x in duel.messages] else "activation") or ask(duel, m)
	stage(d, p, lua=lua)
	return when, d, p


@ground
def after_then_the_target_function_does_not_ask():
	"""Ruling 10, for scripts whose target function already looks at the opponent's cards."""
	each = one_each(seats=(1, 6, 7))
	# Storm: 2 of mine, then as many of the chosen one
	when, d, p = when_asked((13210191, 0, "hand"), set_(JAR, 0, 1), set_(JAR, 0, 2), *[set_(JAR, s, z) for s in (1, 6, 7) for z in (1, 2, 3)], card=13210191,
	                        select_card=lambda duel, m: resp_cards(list(range(m.data["min"]))))
	eq((when, spells(d)), (["resolution"], {0: 0, 1: 3, 6: 1, 7: 3}), "Storm")
	# Runick: the option with "then"
	first = lambda duel, m: i32(0)
	decks = lambda d: {s: len(d.cards(s, "removed")) for s in SEATS}
	when, d, p = when_asked((31562086, 0, "hand"), *[(68957034, 0, "deck")] * 5, card=31562086, select_option=first)
	eq((when, decks(d)), (["resolution"], {0: 0, 1: 0, 6: 1, 7: 0}), "Runick Tip")
	when, d, p = when_asked((67835547, 0, "hand"), *each, card=67835547, select_option=first, select_card=cards_of(1))
	eq((when, decks(d)), (["resolution"], {0: 0, 1: 0, 6: 3, 7: 0}), "Runick Slumber")
	# the number of monsters that can be targeted is about the opponent with the most
	when, d, p = when_asked((73304257, 0, "mzone", 0), (WARWOLF, 0, "mzone", 1), (WARWOLF, 0, "mzone", 2), *each, (WARWOLF, 6, "mzone", 1), card=73304257,
	                        select_card=lambda duel, m: resp_cards(list(range(m.data["max"]))))
	eq((when, monsters(d)), (["resolution"], {0: 1, 1: 1, 6: 0, 7: 1}), "Alpha")
	when, d, p = when_asked((97642679, 0, "mzone", 0), *each, card=97642679)
	eq(set(when) <= {"resolution"}, True, "Dark Master - Zorc")
	when, d, p = when_asked(set_(82428674, 0), (70095154, 0, "grave"), *each, card=82428674)
	eq((when, monsters(d)), (["resolution"], {0: 0, 1: 1, 6: 0, 7: 1}), "Cybernetic Overflow")
	when, d, p = when_asked(set_(43219114, 0), (89631139, 0, "hand"), *each, card=43219114)
	eq((when, monsters(d)), (["resolution"], {0: 0, 1: 1, 6: 0, 7: 1}), "Majesty of the White Dragons")
	when, d, p = when_asked(set_(50147815, 0), (23856331, 0, "hand"), (50251045, 0, "mzone", 1), *[(70095154, s, "mzone") for s in (1, 6, 7)], card=50147815)
	eq((when, monsters(d)), (["resolution"], {0: 2, 1: 1, 6: 0, 7: 1}), "Sacred Beasts Combined Assault")

	# Dogmatikamacabre: my Extra Deck or an opponent's
	zoa, knight, relic, fusion = 51522296, 40352445, 48654323, 41209827
	when, d, p = when_asked((60921537, 0, "hand"), (zoa, 0, "hand"), (knight, 0, "mzone", 0), (relic, 0, "mzone", 1), (89631139, 0, "hand"), (WARWOLF, 0, "hand"),
	                        *[(fusion, s, "extra") for s in (1, 6, 7)], card=60921537)
	eq((when, {s: len(d.cards(s, "extra")) for s in SEATS}), (["resolution"], {0: 0, 1: 1, 6: 0, 7: 1}), "Dogmatikamacabre")


@ground
def the_opponent_the_effect_is_about_is_asked_on_activation():
	each = one_each(seats=(1, 6, 7))
	when, d, p = when_asked((7845138, 0, "hand"), card=7845138, lua=IN_STANDBY % "Duel.SetLP(0,1000) Duel.SetLP(6,5000)", players=4)
	eq((when, attack_of(d, 0)), (["activation"], 2500), "Endless Decay")
	when, d, p = when_asked((10925955, 0, "hand"), (2118022, 0, "mzone"), *[(JAR, s, "szone", 0, 10) for s in (1, 6, 7)], card=10925955)
	eq(when, ["activation"], "Contact with the Aquamirror")
	joy, terror = 74665651, 1050355
	when, d, p = when_asked(set_(25964547, 0), (joy, 0, "hand"), (terror, 0, "hand"), card=25964547)
	eq((when, {s: [c[1] for c in d.cards(s, "szone")] for s in SEATS}), (["activation"], {0: [joy], 1: [], 6: [terror], 7: []}), "Dream Mirror Hypnagogia")


@ground
def differences_with_each_opponent_add_up():
	"""Ruling 2, in effects that are activated. Nobody is asked."""
	bride, spell, hero = 71545247, 85787173, 89943723
	d = scene((bride, 0, "mzone"), *[(FILLER, 0, "deck")] * 6, *[(FILLER, 1, "deck")] * 20)
	seen = []
	p = Play([], battle=True)
	p.handlers["select_battlecmd"] = lambda duel, m: seen.append((attack_of(d, 0), {s: len(d.cards(s, "deck")) for s in SEATS})) if m.player == 0 else None
	stage(d, p)
	atk, deck = seen[0]
	more = sum(max(deck[0] - deck[s], 0) for s in (1, 6, 7))
	eq((p.asked, more > 6, (atk - more * 300)), ([], True, 0), "Cursed Bride Doll")
	low = IN_STANDBY % "Duel.SetLP(0,3000) Duel.SetLP(1,4000) Duel.SetLP(6,2000) Duel.SetLP(7,%d)"
	# 3000 against 4000, 2000 and 4500: 1000 + 1500
	for lp, found in ((4500, True), (4400, False)):
		d = scene((spell, 0, "hand"), *[(hero, 0, "deck")] * 6)
		eq(spell in offered(d, Play([]), lua=low % lp), found, f"Generation Next with {lp} LP")
		if found:
			d = scene((spell, 0, "hand"), *[(hero, 0, "deck")] * 6)
			p = Play([spell])
			stage(d, p, lua=low % lp)
			eq(p.asked, [], "Generation Next: asked")


@ground
def protections_for_the_turn_hold_against_every_opponent():
	"""Ruling 16. Who can answer an attack of seat 0 with a Set card, before the damage."""
	gusto, gadget = 54455435, 18486927

	def answered(card, monster, *cards, **more):
		d, who = scene(*[(JAR, s, "szone", 0, 10) for s in (1, 6, 7)], *cards), []
		p = Play([card] if card else [], opponent=6, battle=True, attack=monster, **more)

		def chain(duel, m):
			types = [x.type for x in duel.messages]
			if m.data["chains"] and m.player and MSG_ATTACK in types and MSG_DAMAGE not in types[len(types) - types[::-1].index(MSG_ATTACK):]:
				who.append(m.player)
			return Play.on_select_chain(p, duel, m)
		p.handlers["select_chain"] = chain
		# (nobody attacks in the first round)
		p.handlers["select_idlecmd"] = lambda duel, m: resp_idle(7) if not m.data["bp"] and m.data["ep"] else Play.on_select_idlecmd(p, duel, m)
		stage(d, p)
		eq(p.asked, [(0, [1, 6, 7])], "asked only whom to attack")
		return sorted(who)
	eq(answered(None, gusto, (gusto, 0, "mzone")), [1, 1, 6, 6, 7, 7], "without the effect")
	eq(answered(8414337, gusto, (gusto, 0, "mzone"), set_(8414337, 0, 1)), [1, 6, 7], "Dust Storm of Gusto, only after the declaration")
	eq(answered(gadget, gadget, (gadget, 0, "hand"), select_option=lambda duel, m: i32(2)), [], "Ancient Gear Gadget, Traps")
	eq(answered(gadget, gadget, (gadget, 0, "hand"), select_option=lambda duel, m: i32(1)), [1, 1, 6, 6, 7, 7], "Ancient Gear Gadget, Spells")
	d = scene((18027138, 0, "hand"), *one_each())
	p = Play([18027138], opponent=6)
	stage(d, p)
	eq((p.asked, monsters(d)[0]), ([], 4), "Hippo Carnival")
	d = scene((37433748, 0, "hand"), (41091257, 0, "mzone"))
	p = Play([37433748], opponent=6)
	stage(d, p)
	eq((p.asked, len(d.cards(0, "szone"))), ([], 1), "SPYRAL GEAR - Last Resort")


@ground
def what_happens_each_time_is_about_every_opponent():
	"""Ruling 17, also when the script writes it as an effect that is activated by itself."""
	lp = lambda d: [d.lp()[s] for s in SEATS]
	keto = 84257639
	d = scene((64752646, 0, "mzone"), (keto, 0, "hand"))
	p = Play([keto])
	stage(d, p)
	eq((p.asked, lp(d)), ([], [9000, 7500, 7500, 7500]), "Fire Princess")
	d = scene((6337436, 0, "mzone"), (keto, 0, "hand"))
	p = Play([keto])
	stage(d, p)
	eq((p.asked, lp(d)), ([], [9000, 7600, 7600, 7600]), "Rapid-Fire Magician")
	d = scene((15605085, 0, "mzone", 0), (68505803, 0, "mzone", 1))
	p = Play([], opponent=6)
	stage(d, p, lua=IN_STANDBY % f"Duel.SendtoGrave({mine(68505803)},REASON_EFFECT)")
	eq((p.asked, lp(d)), ([], [8000, 7500, 7500, 7500]), "Genex Solar")
	d = scene((30525991, 0, "mzone", 0), *[(WARWOLF, 0, "deck")] * 8)
	p = Play([], opponent=6)
	stage(d, p, lua=summoned(WARWOLF, loc="LOCATION_DECK"))
	eq((p.asked, lp(d)), ([], [8000, 7500, 7500, 7500]), "Witch Doctor of Sparta")
	# Forced Requisition: my discard, by the effect of an opponent
	d = scene((74923978, 0, "szone", 0, 5), *[(FILLER, s, "hand") for s in SEATS for _ in range(3)])
	p = Play([], opponent=6)
	stage(d, p, lua=IN_STANDBY % "Duel.DiscardHand(tp,nil,2,2,REASON_EFFECT|REASON_DISCARD)")
	eq((p.asked, [len(d.cards(s, "grave")) for s in SEATS]), ([], [2, 2, 2, 2]), "Forced Requisition")
	# Light Spiral: a Lightsworn effect sends cards from the Deck
	d = scene((35577420, 0, "szone", 0, 5), (22624373, 0, "mzone"))
	p = Play([], opponent=6)
	d.start()
	runs_to_next_turn(d, p)
	eq((p.asked, [len(d.cards(s, "removed")) for s in SEATS], len(d.cards(0, "grave")) > 0), ([], [0, 1, 1, 1], True), "Light Spiral")


@ground
def battle_effects_are_about_the_opponent_battled():
	"""Ruling 15: whoever attacks, and without the choice that a script asks for."""
	celestial, fortress = 63362460, 5556499
	for target in (1, 6, 7):
		d = scene((celestial, 0, "mzone"), *one_each(3717252, seats=(1, 6, 7)), *[(66788016, s, "szone", 0, 5) for s in (1, 6, 7)])
		p = Play([], opponent=1 if target != 1 else 6, battle=True, attack=celestial, select_card=cards_of(target))
		stage(d, p)
		eq((p.asked, spells(d)), ([], {s: 0 if s in (0, target) else 1 for s in SEATS}), f"Celestial attacks {target}")
	# destroyed by battle
	d = scene((fortress, 0, "mzone"), (89631139, 7, "mzone"), (WARWOLF, 1, "mzone"), (WARWOLF, 6, "mzone"))
	p = Play([], opponent=1, turn=7, battle=True, attack=89631139, select_card=cards_of(0, 7))
	d.start()
	runs_to_next_turn(d, p, 4)
	eq((p.asked, monsters(d)), ([], {0: 0, 1: 1, 6: 1, 7: 0}), "Machina Fortress")
	# the opponent takes the damage
	d = scene((85065943, 0, "mzone"), *[(89631139, s, "mzone") for s in (1, 6, 7)])
	p = Play([], battle=True, attack=85065943, select_card=cards_of(6))
	stage(d, p)
	low = [s for s in SEATS if d.lp()[s] < 8000]
	eq((p.asked, set(low) <= {6}), ([], True), f"Saint Azamina: {d.lp()}")


@ground
def when_a_monster_attacks_an_opponent_is_chosen():
	"""Ruling 15: the battle can be between others."""
	attack_card = 29666221
	for turn, who in ((1, 7), (0, 1)):
		d = scene((attack_card, 0, "szone", 0, 10), (90351981, 0, "mzone"), *one_each(seats=(1, 6, 7)), (WARWOLF, 0, "mzone", 1))
		d.start()
		p = Play([], {0: attack_card}, opponent=who, turn=turn, battle=True, attack=WARWOLF)
		d.run(p, max_prompts=400, until=lambda duel, m: p.done)
		finish(d)
		eq([seats for _, seats in p.asked], [[1, 6, 7]], f"Orcustrated Attack in the turn of {turn}")


@ground
def the_first_of_each_opponent_is_negated():
	"""Ruling 18: Magician's Right Hand, and one Spell of each opponent and a second one in the same turn."""
	hand, caster, quick = 87769556, 46986414, 5318639
	d = scene((hand, 0, "szone", 0, 5), (caster, 0, "mzone"), *[(5318639, s, "szone", z, 10) for s in (1, 6) for z in (0, 1)], *[(JAR, 0, "szone", z, 10) for z in (1, 2, 3, 4)])
	p = Play([], opponent=0, turn=0)
	count = []

	def chain(duel, m):
		for i, c in enumerate(m.data["chains"]):
			if c["code"] == 5318639 and m.player in (1, 6):
				count.append(m.player)
				return i32(i)
		return Play.on_select_chain(p, duel, m)
	p.handlers["select_chain"] = chain
	p.handlers["select_card"] = lambda duel, m: resp_cards([[i for i, c in enumerate(m.data["cards"]) if c["code"] == JAR][len(count) - 1]])
	stage(d, p)
	eq((sorted(count), spells(d)[0]), ([1, 1, 6, 6], 5 - 2), "used, and Spells and Traps left of the five")


@ground
def the_handshake_is_with_one_opponent():
	"""Ruling 20."""
	d = scene((81332143, 0, "hand"))
	p = Play([81332143], opponent=6)
	stage(d, p, lua=IN_STANDBY % "Duel.SetLP(0,2000)")
	eq((len(p.asked), d.lp()), (1, {0: 5000, 1: 8000, 6: 5000, 7: 8000}), "LP")


@ground
def refpanel_changes_to_any_other_player():
	"""Ruling 21: the Spell of seat 1 can go to seat 0 or to another opponent."""
	keto, panel = 84257639, 35563539
	for to in (0, 6, 7):
		d = scene((panel, 0, "szone", 0, 10), (keto, 1, "hand"))
		p = Play([keto], {0: panel}, opponent=to, turn=1)
		d.start()
		d.run(p, max_prompts=400, until=lambda duel, m: p.done)
		finish(d)
		eq((sorted(p.asked[0][1]), d.lp()), ([0, 6, 7], {s: 9000 if s == to else 8000 for s in SEATS}), f"to {to}")
	d = scene((panel, 0, "szone", 0, 10), (keto, 0, "hand"))
	p = Play([keto], {0: panel}, opponent=7)
	stage(d, p)
	eq(d.lp(), {0: 8000, 1: 8000, 6: 8000, 7: 9000}, "own Spell")


@ground
def trapeze_sends_the_damage_to_a_chosen_opponent():
	"""Ruling 22."""
	hinotama, magician = 46130346, 6659193
	d = scene((magician, 0, "extra"), (FILLER, 0, "grave"), (FILLER, 0, "grave"), (hinotama, 1, "hand"))
	d.start()
	d.lua(SUMMON_XYZ)
	p = Play([hinotama], opponent=6, turn=1)
	p.on_select_opponent = lambda duel, m, ask=p.on_select_opponent: i32(m.data["seats"].index(0)) if m.player == 1 else ask(duel, m)
	d.run(p, max_prompts=400, until=lambda duel, m: p.done)
	finish(d)
	eq((p.asked, d.lp()), ([(0, [1, 6, 7])], {0: 8000, 1: 8000, 6: 7500, 7: 8000}), "asked, and LP")


@ground
def protections_after_a_named_opponent_hold_against_all():
	"""Ruling 16, when player 2 caused the effect: what an effect of each opponent can do in the End Phase."""
	archfiend, trap = 70902743, lambda s: (JAR, s, "szone", 4, 10)
	fails_to = {"destroy": 1, "target": 2, "banish": 4}

	def blocked(code, *cards, card=None, trigger=JAR):
		res = {}
		for s in (1, 6, 7):
			d = scene(*cards)
			d.start()
			d.lua(f"""local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_PHASE+PHASE_END) e:SetCountLimit(1)
			e:SetOperation(function(e) local c,n=Duel.GetMatchingGroup(Card.IsCode,0,LOCATION_ONFIELD,LOCATION_ONFIELD,nil,{code}):GetFirst(),0
			if not c:IsCanBeEffectTarget(e) then n=n+2 end if not c:IsAbleToRemove() then n=n+4 end
			if Duel.Destroy(c,REASON_EFFECT)==0 then n=n+1 end Duel.SetLP(0,n) end) Duel.RegisterEffect(e,{s})""")
			p = Play([], {1: trigger, 0: card} if card else {})
			runs_to_next_turn(d, p)
			eq((p.answers, p.asked), ({}, []), "not used, asked")
			res[s] = {what for what, bit in fails_to.items() if d.lp()[s] & bit}
		return res
	same = lambda *what: {s: set(what) for s in (1, 6, 7)}
	eq(blocked(archfiend, (archfiend, 0, "mzone")), same(), "nothing")
	eq(blocked(archfiend, (archfiend, 0, "mzone"), (72318602, 0, "hand"), trap(1), card=72318602), same("destroy"), "Red Gardna")
	eq(blocked(89086647, (89086647, 0, "szone", 0, 5), trap(1), card=89086647), same("destroy", "target"), "Okiku's Dish Count")
	eq(blocked(JAR, (44001993, 0, "mzone"), trap(0)), same("destroy", "banish"), "Black Chaos")
	eq(blocked(86682165, (86682165, 0, "mzone"), trap(1), card=86682165), same("destroy", "banish"), "Icejade Gymir Aegirine")


@ground
def gymir_banishes_the_cards_of_whoever_it_answers():
	gymir = 86682165
	for who in (1, 6):
		d = scene((gymir, 0, "mzone"), (JAR, who, "szone", 0, 10), *[(JAR, s, "grave") for s in SEATS])
		d.start()
		p = Play([], {who: JAR}, opponent=7, select_yesno=lambda duel, m: i32(1))

		def chain(duel, m):
			if m.player == 0 and p.used == [JAR]:
				p.answers[0] = gymir
			return Play.on_select_chain(p, duel, m)
		p.handlers["select_chain"] = chain
		d.run(p, max_prompts=200, until=lambda duel, m: p.done)
		finish(d)
		eq((p.asked, p.used), ([], [JAR, gymir]), "asked, used")
		eq([s for s in SEATS if d.cards(s, "removed")], [who], f"cards banished, in response to {who}")


@ground
def small_scuffle_is_with_the_player_in_front():
	"""Its 2 zones are in one column (p. 11)."""
	keto = 40640057
	d = scene((15967552, 0, "szone", 0, 10), *[(keto, s, "hand") for s in SEATS])
	p = Play([15967552], opponent=1, select_yesno=lambda duel, m: i32(1))
	stage(d, p)
	eq((p.asked, monsters(d)), ([], {0: 1, 1: 0, 6: 0, 7: 1}), "asked, monsters")
	for full in (1, 7):
		d = scene((15967552, 0, "szone", 0, 10), (keto, 0, "hand"), *[(WARWOLF, full, "mzone", i) for i in range(5)])
		eq(15967552 in offered(d, Play([])), full == 1, f"usable when player {full} has no zones")


@ground
def levianima_looks_at_the_hand_of_the_opponent_battled():
	fish = 71203602
	for target in (1, 6, 7):
		d = scene((fish, 0, "mzone"), *one_each(3717252, seats=(1, 6, 7)), *[(FILLER, s, "hand") for s in (1, 6, 7)], *[(fish, 0, "deck")] * 9)
		p = Play([], opponent=1 if target != 1 else 6, battle=True, attack=fish, select_card=cards_of(target))
		stage(d, p)
		eq(p.asked, [], f"asked when attacking {target}")
		shown = [m.raw for m in d.messages if m.type == MSG_CONFIRM_CARDS] if hasattr(d.messages[0], "raw") else None
		assert shown is None or len(shown) >= 2, "cards shown"


@ground
def house_duston_summons_to_every_field():
	"""Ruling 7: "an equal number of monsters on each side". (Each field can only have one of each Duston.)"""
	duston, blue = 40343749, 40217358
	for count, result in ((3, {0: 0, 1: 1, 6: 1, 7: 1}), (4, {0: 1, 1: 2, 6: 2, 7: 2}), (8, {0: 2, 1: 3, 6: 3, 7: 3})):
		d = scene((duston, 0, "mzone"), *one_each(seats=(1, 6, 7)), *[(blue, 0, "hand")] * min(count, 4), *[(16366810, 0, "deck")] * (count - 4))
		d.start()
		p = Play([], opponent=1, turn=7, battle=True, attack=WARWOLF, select_card=cards_of(0), select_yesno=lambda duel, m: i32(1))
		runs_to_next_turn(d, p, 4)
		eq((p.asked, monsters(d)), ([], result), f"asked, and monsters with {count} in the hand and Deck")


@ground
def summon_reactor_counts_each_side():
	"""The first time each turn on the side of each opponent, by analogy with ruling 18."""
	d = scene((89493368, 0, "mzone"), *[(WARWOLF, s, "hand") for s in (1, 6, 6)])
	d.start()
	d.lua(IN_STANDBY % " for _,c in ipairs{1} do end ")
	p = Play([])
	for n, s in enumerate((1, 6, 6)):
		phase = ("PHASE_STANDBY", "PHASE_MAIN1", "PHASE_END")[n]
		d.lua(f"""local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode({'EVENT_PHASE+' + phase if n != 1 else 'EVENT_CHAIN_END'}) e:SetCountLimit(1)
		e:SetOperation(function(e,tp) if Duel.GetTurnCount()==1 then Duel.SpecialSummon(Duel.GetFieldGroup(tp,LOCATION_HAND,0):Filter(Card.IsCode,nil,{WARWOLF}):GetFirst(),0,tp,tp,true,true,POS_FACEUP) end end) Duel.RegisterEffect(e,{s})""")
	runs_to_next_turn(d, p)
	eq((p.asked, monsters(d)[1], monsters(d)[6], d.lp()), ([], 1, 2, {0: 8000, 1: 7200, 6: 7200, 7: 8000}), "asked, monsters, LP")


@ground
def hero_spirit_is_about_the_opponent_battled_before():
	hero, spirit = 21844576, 81167171
	d = scene((spirit, 0, "szone", 0, 10), (hero, 0, "mzone"), (89631139, 7, "mzone"), *one_each(seats=(1, 6)))
	d.start()
	p = Play([], opponent=1, turn=7, battle=True, attack=89631139, select_card=cards_of(0))
	chain = p.on_select_chain
	p.handlers["select_chain"] = lambda duel, m: i32(next(i for i, c in enumerate(m.data["chains"]) if c["code"] == spirit)) \
		if m.player == 0 and any(c["code"] == spirit for c in m.data["chains"]) and not p.used.append(spirit) else chain(duel, m)
	runs_to_next_turn(d, p, 4)
	eq((p.asked, p.used), ([], [spirit]), "asked, used")


GOING_AROUND = {0: 46986414, 1: 74677422, 6: 71625222, 7: 40640057}


def first_card(p):
	def pick(duel, m):
		p.picks.append((m.player, m.data["cards"][0]["con"]))
		return resp_cards([0])
	p.handlers["select_card"] = pick
	return p


@ground
def soul_demolition_goes_around_the_table():
	"""Each player targets in the GY of the next player (manual p. 14), also in another player's turn."""
	for turn in (0, 1):
		d = scene((76297408, 0, "szone", 0, 5), (13386503, 0, "mzone"), (WARWOLF, 1, "hand"),
		          *[(c, s, "grave") for s, c in GOING_AROUND.items()])
		d.lua("local c=Duel.GetFieldGroup(0,LOCATION_MZONE,0):GetFirst() local e=Effect.CreateEffect(c) e:SetType(EFFECT_TYPE_SINGLE)"
		      " e:SetCode(EFFECT_CHANGE_RACE) e:SetValue(RACE_FIEND) c:RegisterEffect(e)")
		plays = [Play([]), Play([WARWOLF], {0: 76297408}, turn=1)] if turn else [Play([76297408])]
		first_card(plays[-1])
		p = stage(d, *plays)
		eq((p.asked, sorted(p.picks)), ([], [(0, 1), (1, 6), (6, 7), (7, 0)]), f"asked, and who targets whose GY, turn of {turn}")
		eq([d.codes(s, "grave") for s in SEATS], [[]] * 4, "Graveyards")


@ground
def exchange_of_despair_and_hope_goes_around_the_table():
	d = scene((25209168, 0, "szone", 0, 8), *[(263926, 0, "mzone", i) for i in range(3)],
	          *[(c, s, "mzone", 3) for s, c in GOING_AROUND.items()])
	p = first_card(Play([25209168]))
	play(d, p)
	eq((p.asked, sorted(p.picks)), ([], [(0, 1), (1, 6), (6, 7), (7, 0)]), "asked, and who picks from whose GY")
	eq({s: d.codes(s, "mzone") for s in SEATS}, {0: [74677422], 1: [71625222], 6: [40640057], 7: [46986414]}, "monsters")


@ground
def dice_jar_highest_roll_wins():
	"""Ruling 8: the single highest wins and all others lose; a tie for the highest is rolled again."""
	d = scene((3549275, 0, "mzone", 0, 8), (WARWOLF, 7, "mzone"), (FILLER, 1, "mzone"), (FILLER, 6, "mzone"))
	d.start()
	d.lua("local toss=Duel.TossDice Duel.TossDice=function(...) local roll=toss(...) Debug.Message(roll) return roll end")
	p = first_card(Play([], turn=7, battle=True, attack=WARWOLF))
	d.run(p, max_prompts=300, until=lambda duel, m: p.done)
	rolls = [int(x) for x in d.script_log]
	rounds = [rolls[i:i + 4] for i in range(0, len(rolls), 4)]
	eq(all(r.count(max(r)) > 1 for r in rounds[:-1]), True, "rounds before the last are tied")
	last, damage = rounds[-1], 6000 if max(rounds[-1]) == 6 else max(rounds[-1]) * 500
	eq(last.count(max(last)), 1, "winners")
	eq(list(d.lp().values()), [8000 if r == max(last) else 8000 - damage for r in last], "LP")


@ground
def controllers_opponent_is_chosen():
	"""Ruling of 2026-12-23: "its controller's opponent" is one of them, chosen by the player of the effect."""
	for owner, victim in ((1, 6), (1, 7), (1, 0), (7, 1), (0, 7)):
		d = scene((91706817, 0, "hand"), (26202165, owner, "mzone", 0, 1), *[(FILLER, s, "hand") for s in SEATS])
		p = play(d, Play([91706817], opponent=victim))
		eq([(seat, sorted(seats)) for seat, seats in p.asked], [(0, [s for s in SEATS if s != owner])], "choices")
		hand = 1 if victim else 2	# seat 0 also draws for the turn
		eq({s: lp for s, lp in d.lp().items() if lp != 8000}, {victim: 8000 - 200 * hand}, f"{owner}, {victim}: LP")


@ground
def ebisu_token_goes_to_a_chosen_opponent():
	"""The same words on Ebisu Shinsen Matsuri. The monster is summoned by seat `owner` in its own turn."""
	for owner, field in ((0, 7), (0, 1), (1, 7), (1, 0)):
		d = scene((94384774, 0, "szone", 0, 1), (83764719, owner, "hand"), (26202165, owner, "grave"))
		p = play(d, Play([83764719], opponent=field, turn=owner), prompts=200)
		eq([(seat, sorted(seats)) for seat, seats in p.asked], [(0, [s for s in SEATS if s != owner])], "choices")
		eq([s for s in SEATS if 94384775 in d.codes(s, "mzone")], [field], f"{owner}, {field}: Token")


def main():
	names = sys.argv[1:]
	failed = 0
	for group, f in TESTS:
		if names and f.__name__ not in names and group not in names:
			continue
		try:
			f()
			print("PASS ", f.__name__)
		except Exception as e:  # noqa: BLE001
			if f.__name__ in KNOWN and isinstance(e, AssertionError):
				print("KNOWN", f.__name__, "|", KNOWN[f.__name__])
				continue
			failed += 1
			print("FAIL ", f.__name__, "|", e if isinstance(e, AssertionError) else traceback.format_exc())
	print("failed:", failed)
	return 1 if failed else 0


if __name__ == "__main__":
	sys.exit(main())

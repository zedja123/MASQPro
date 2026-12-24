#!/usr/bin/env python3
"""2, 3 and 4 players against a boss: turns, allies, who wins, the skill card, and random duels.

  team_test.py [--only TEXT]                                   scripted cases
  team_test.py --random SEEDS [--players 2|3|4] [--lp 8000]      SEEDS is a range like 1-40

Settings as in tests/boss/boss_test.py. The boss is seat 1, and the players are seats 0, 6, 7 and 8.
"""
import argparse
import collections
import os
import random
import re
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import boss_test as boss
from duelsim import RandomPolicy, find_script  # noqa: F401
from random_duels import seeds
from random_tables import check_eliminated
from seat_scenarios import FILLER, Script, eq, finish
from seats import DUEL_MODE_MR5, DUEL_PSEUDO_SHUFFLE, MSG, PROMPTS, SeatDuel, i32, resp_idle
import random_tables

random_tables.PROMPTS = PROMPTS
DUEL_BOSS = 0x8000000000
BOSS = 1
DARK_HOLE, RAIGEKI, OOKAZI, CARD_DESTRUCTION, WARWOLF, GREED, MAGIC_DRAIN = 53129443, 12580477, 19523799, 72892473, 69247929, 55144522, 59344077
TESTS = []


def test(f):
	TESTS.append(f)
	return f


def table(players, seed=1, lp=8000, boss_lp=None, filled=True, flags=0):
	d = SeatDuel(players + 1, seed=seed, flags=DUEL_MODE_MR5 | DUEL_PSEUDO_SHUFFLE | DUEL_BOSS | flags, lp=lp)
	hands = 0 if filled else 5
	d.lua(f"Debug.SetPlayerInfo({BOSS},{boss_lp or 8000 * players},{hands},1)"
	      + "".join(f" Debug.SetPlayerInfo({s},{lp},{hands},1)" for s in d.seats if s != BOSS), "lp.lua")
	for s in d.seats if filled else ():
		for _ in range(20):
			d.add(FILLER, s)
	return d


def turn(d):
	return sum(m.type == MSG["NEW_TURN"] for m in d.messages)


def play(d, wanted=(), until=None, **handlers):
	"""The first player plays the cards of `wanted` in this order, in the first turn."""
	wanted = list(wanted)

	def idle(duel, m):
		for i, a in enumerate(m.data["activate"]):
			if wanted and a["code"] == wanted[0] and m.player == 0:
				wanted.pop(0)
				return resp_idle(5, i)
	handlers.setdefault("select_idlecmd", idle)
	p = Script(**handlers)
	d.start()
	d.run(p, 600, until or (lambda duel, m: turn(duel) > 1))
	assert not wanted, f"not played: {wanted}"
	return p


def turns(players, first_battle, want):
	d = table(players)
	battle = []

	def idle(duel, m):
		if m.data["bp"]:
			battle.append((turn(duel), m.player))
	play(d, until=lambda duel, m: turn(duel) > len(want), select_idlecmd=idle)
	eq([m.player for m in d.messages if m.type == MSG["NEW_TURN"]][:len(want)], want, "turn order")
	eq([m.raw[0] for m in d.messages if m.type == 90][:len(want) - 1], want[1:], "draws (none in the first turn)")
	eq(battle[0], (first_battle, want[first_battle - 1]), "first Battle Phase")
	eq(d.lp()[BOSS], 8000 * players, "LP of the boss")
	finish(d)


@test
def turns_2_players():
	turns(2, 3, [0, 1, 6, 1, 0, 1, 6, 1, 0])


@test
def turns_3_players():
	turns(3, 5, [0, 1, 6, 1, 7, 1, 0, 1, 6, 1, 7])


@test
def turns_4_players():
	turns(4, 7, [0, 1, 6, 1, 7, 1, 8, 1, 0, 1, 6, 1, 7, 1, 8])


def spell(code, players=3, who=0, **kw):
	"""Everyone has a monster; `who` activates the card."""
	d = table(players)
	for s in d.seats:
		d.add(WARWOLF, s, "mzone", 0)
	d.add(code, who, "hand")
	for s in d.seats:
		for _ in range(3):
			d.add(FILLER, s, "hand")
	used = []

	def idle(duel, m):
		for i, a in enumerate(m.data["activate"]):
			if a["code"] == code and m.player == who and not used:
				used.append(1)
				return resp_idle(5, i)
	p = play(d, until=lambda duel, m: bool(used) and m.name == "SELECT_IDLECMD", select_idlecmd=idle, **kw)
	finish(d)
	return d, p


def monsters(d):
	return {s: len(d.codes(s, "mzone")) - d.codes(s, "mzone").count(None) for s in d.seats}


@test
def a_board_wipe_hits_the_allies():
	eq(monsters(spell(DARK_HOLE)[0]), {0: 0, 1: 0, 6: 0, 7: 0}, "monsters left")


@test
def your_opponents_monsters_are_those_of_the_boss():
	d, p = spell(RAIGEKI)
	eq(monsters(d), {0: 1, 1: 0, 6: 1, 7: 1}, "monsters left")
	eq([x for x in p.log if x[0] == "SELECT_OPPONENT"], [], "questions")


@test
def the_boss_looks_at_one_player():
	d, p = spell(RAIGEKI, who=BOSS, select_opponent=lambda duel, m: i32(m.data["seats"].index(6)))
	eq(monsters(d), {0: 1, 1: 1, 6: 0, 7: 1}, "monsters left")
	eq([x for x in p.log if x[0] == "SELECT_OPPONENT"], [("SELECT_OPPONENT", BOSS)], "questions")


@test
def damage_to_the_opponent():
	eq(spell(OOKAZI)[0].lp(), {0: 8000, 1: 23200, 6: 8000, 7: 8000}, "LP")


@test
def the_fourth_player():
	d, p = spell(RAIGEKI, players=4, who=BOSS, select_opponent=lambda duel, m: i32(m.data["seats"].index(8)))
	eq(monsters(d), {0: 1, 1: 1, 6: 1, 7: 1, 8: 0}, "monsters left")
	d, p = spell(RAIGEKI, players=4, who=8)
	eq(monsters(d), {0: 1, 1: 0, 6: 1, 7: 1, 8: 1}, "monsters left")
	eq(spell(OOKAZI, players=4, who=8)[0].lp(), {0: 8000, 1: 31200, 6: 8000, 7: 8000, 8: 8000}, "LP")
	eq(monsters(spell(DARK_HOLE, players=4, who=8)[0]), {0: 0, 1: 0, 6: 0, 7: 0, 8: 0}, "monsters left")


@test
def each_player_means_the_allies_too():
	d, _ = spell(CARD_DESTRUCTION)
	eq({s: len(d.cards(s, "grave")) for s in d.seats}, {0: 4, 1: 3, 6: 3, 7: 3}, "cards in the GY")
	eq({s: len(d.cards(s, "hand")) for s in d.seats}, {0: 3, 1: 3, 6: 3, 7: 3}, "cards in the hand")


@test
def traps_against_an_opponent_do_not_answer_an_ally():
	for who, want in ((0, {BOSS}), (BOSS, {0, 6})):
		d = table(2)
		for s in d.seats:
			d.add(MAGIC_DRAIN, s, "szone", 0, pos=0xA)
		d.add(GREED, who, "hand")
		offered, used = set(), []

		def idle(duel, m):
			for i, a in enumerate(m.data["activate"]):
				if a["code"] == GREED and m.player == who and not used:
					used.append(1)
					return resp_idle(5, i)

		def chain(duel, m):
			if used and any(c["code"] == MAGIC_DRAIN for c in m.data["chains"]):
				offered.add(m.player)
		play(d, until=lambda duel, m: bool(used) and m.name == "SELECT_IDLECMD", select_idlecmd=idle, select_chain=chain)
		eq(offered, want, f"who can answer seat {who}")
		finish(d)


@test
def only_the_boss_can_be_attacked():
	d = table(2)
	for s in d.seats:
		d.add(FILLER if s == 6 else WARWOLF, s, "mzone", 0)
	attacks = []

	def battle(duel, m):
		if m.data["attack"] and m.player == 6:
			attacks.append(1)
			return resp_idle(1, 0)
	p = play(d, until=lambda duel, m: turn(duel) > 3, select_battlecmd=battle,
	         select_idlecmd=lambda duel, m: resp_idle(6) if m.data["bp"] and m.player == 6 else None)
	eq(attacks, [1, 1][:len(attacks)], "attacks")
	eq(d.lp(), {0: 8000, 1: 15000, 6: 8000}, "LP")
	eq([x for x in p.log if x[0] == "SELECT_OPPONENT"], [], "questions")
	finish(d)


@test
def the_boss_attacks_the_player_it_chooses():
	d = table(2)
	d.add(FILLER, BOSS, "mzone", 0)
	asked = []

	def battle(duel, m):
		if m.data["attack"] and m.player == BOSS:
			return resp_idle(1, 0)

	def opponent(duel, m):
		asked.append(m.data["seats"])
		return i32(m.data["seats"].index(0))
	play(d, until=lambda duel, m: turn(duel) > 4, select_battlecmd=battle, select_opponent=opponent,
	     select_idlecmd=lambda duel, m: resp_idle(6) if m.data["bp"] and m.player == BOSS else None)
	eq(asked, [[6, 0]], "choices")
	eq(d.lp(), {0: 5000, 1: 16000, 6: 8000}, "LP")
	finish(d)


LATER = ("local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_PHASE+PHASE_END) e:SetCountLimit(1)"
         " e:SetCondition(function() return Duel.GetTurnCount()==%d end) e:SetOperation(function(e,tp) %s end) Duel.RegisterEffect(e,%d)")


@test
def disabled_zones_of_every_seat():
	for players in (3, 4):
		d = table(players)
		d.lua("".join("local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD) e:SetCode(EFFECT_DISABLE_FIELD)"
		              f" e:SetOperation(function() return {1 << i} end) Duel.RegisterEffect(e,{s}) " for i, s in enumerate(d.seats)), "zones.lua")
		play(d)
		last = [m.raw for m in d.messages if m.type == 56][-1]
		eq(struct.unpack(f"<{players + 1}H", last), tuple(1 << i for i in range(players + 1)), "zones")
		finish(d)


@test
def an_ally_is_out_and_the_others_go_on():
	d = table(3)
	d.lua(LATER % (2, "Duel.SetLP(0,0)", 6), "out.lua")
	play(d, until=lambda duel, m: turn(duel) > 8)
	eq(d.eliminated(), {6: 1}, "out")
	eq([m.player for m in d.messages if m.type == MSG["NEW_TURN"]][:8], [0, 1, 7, 1, 0, 1, 7, 1], "turns")
	eq(d.ended, False, "ended")
	eq(list(check_eliminated(d)), [], "problems")
	finish(d)


@test
def the_players_win_together():
	for left in (False, True):
		d = table(2, boss_lp=500)
		if left:
			d.lua(LATER % (1, "Duel.SetLP(0,0)", 0), "out.lua")
		d.lua(LATER % (3, "Duel.Damage(1,500,REASON_EFFECT)", 6), "win.lua")
		play(d, until=lambda duel, m: turn(duel) > 5)
		eq((d.ended, d.winner), (True, 0), "end of the duel")


@test
def the_boss_wins_when_nobody_is_left():
	d = table(2)
	d.lua(LATER % (1, "Duel.SetLP(0,0)", 0), "out.lua")
	d.lua(LATER % (3, "Duel.SetLP(0,0)", 6), "out2.lua")
	play(d, until=lambda duel, m: turn(duel) > 5)
	eq((d.ended, d.winner), (True, 1), "end of the duel")


@test
def surrender_of_a_player():
	d = table(2)
	gone = []

	def idle(duel, m):
		if m.player == 0 and not gone:
			gone.append(duel.leave(0))
	play(d, until=lambda duel, m: turn(duel) > 4, select_idlecmd=idle)
	eq(gone, [2], "players left")
	eq([m.player for m in d.messages if m.type == MSG["NEW_TURN"]][:4], [0, 1, 6, 1], "turns")
	finish(d)


def with_skill(players, seed=1, lp=8000, boss_lp=None, decks=None):
	"""The boss has its deck, skill card included."""
	rng = random.Random(seed)
	d = table(players, seed, lp, boss_lp, filled=False)
	for s in d.seats:
		main, extra = (boss.MAIN, boss.EXTRA) if s == BOSS else decks(rng) if decks else ([FILLER] * 40, [])
		for c in rng.sample(main, len(main)):
			d.add(c, s, "deck")
		for c in extra:
			d.add(c, s, "extra")
	return d


@test
def the_skill_card():
	d = with_skill(2, 2)  # (the first Code Talker leaves a zone for the second)
	for t, seat, what in ((1, 0, "Duel.Win(0,16) Duel.Win(0,16)"), (3, 6, "Duel.Win(0,16)"), (5, 0, "Duel.SetLP(1,15000)")):
		d.lua(LATER % (t, what, seat), "skill.lua")
	seen = {}

	def note(duel, m):
		if m.name == "SELECT_IDLECMD":
			seen.setdefault(turn(duel), (duel.lp()[BOSS], len(duel.cards(BOSS, "deck")), sum(c[1] is not None for c in duel.cards(BOSS, "extra")),
			                             sum(c[1] is not None for c in duel.cards(BOSS, "mzone"))))
		return turn(duel) > 8
	play(d, until=note)
	eq([seen[t] for t in (1, 2, 4)], [(16000, 40, 15, 0), (8000, 40, 15, 1), (8000, 40, 15, 2)], "LP, Deck, Extra Deck and monsters of the boss")
	eq(d.eliminated(), {}, "out")
	d2 = with_skill(2, 2)
	d2.lua(LATER % (1, "Duel.Win(0,16)", 0), "skill.lua")
	d2.lua(LATER % (3, "Duel.Win(0,17)", 6), "skill.lua")
	play(d2, until=lambda duel, m: turn(duel) > 5)
	eq((d2.ended, d2.winner), (True, 0), "two win conditions")
	finish(d2)


def child(seed, players, lp):
	rng = random.Random(seed)
	d = with_skill(players, seed, lp, decks=lambda r: (r.sample(boss.ALL_MAIN, 40), r.sample(boss.ALL_EXTRA, 15)))
	d.start()
	leave = rng.random() < .3

	class Leaver(RandomPolicy):
		def respond(self, duel, m):
			gone = duel.eliminated()
			if leave and self.rng.random() < .004:
				left = [s for s in duel.seats if s not in gone and s != BOSS]
				if len(left) > 1:
					duel.leave(self.rng.choice(left))
			return super().respond(duel, m)
	short = [0]

	def until(duel, m):
		if m.name in ("SELECT_IDLECMD", "SELECT_BATTLECMD"):
			short[0] += len(duel.cards(BOSS, "deck")) < 40
	try:
		d.run(Leaver(seed), 400, until)
	except Exception as ex:  # noqa: BLE001
		if not (d.retry_log and all(x[0] == "ANNOUNCE_CARD" for x in d.retry_log)):
			print("PROBLEM", f"{type(ex).__name__}: {str(ex)[:200]}".replace("\n", " "))
	for e in list(check_eliminated(d)) + d.errors + ["the Deck of the boss is short"] * bool(short[0]):
		print("PROBLEM", e[:300].replace("\n", " "))
	order, out = [], set()
	for m in d.messages:
		if m.name == "ELIMINATED":
			out.add(m.raw[0])
		if m.name == "NEW_TURN":
			if order and (order[-1] == BOSS) == (m.player == BOSS):
				print("PROBLEM turn order", order[-3:], m.player)
			order.append(m.player)
	print("COUNT", len(order), len(out), int(d.ended), d.winner)
	print("USED", *{m.data.get("code") for m in d.messages if m.name == "CHAINING"})


def rand(a):
	def one(seed):
		cmd = [sys.executable, __file__, "--child", "--random", str(seed), "--players", str(a.players), "--lp", str(a.lp)]
		try:
			r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
		except subprocess.TimeoutExpired:
			return seed, "PROBLEM timeout"
		return seed, r.stdout + (f"PROBLEM CRASH rc={r.returncode} {r.stderr[-300:]!r}\n" if r.returncode else "")
	kinds, total, used = collections.defaultdict(set), collections.Counter(), set()
	with ThreadPoolExecutor(os.cpu_count()) as pool:
		for seed, out in pool.map(one, seeds(a.random)):
			for line in out.splitlines():
				if line.startswith("PROBLEM"):
					kinds[re.sub(r"0x[0-9a-f]+", "", line[8:])].add(seed)
				elif line.startswith("USED"):
					used |= set(line.split()[1:])
				elif line.startswith("COUNT"):
					n = line.split()[1:]
					total.update(duels=1, turns=int(n[0]), out=int(n[1]), ended=int(n[2]), **{f"won by {n[3]}": 1})
	for k, s in sorted(kinds.items(), key=lambda x: -len(x[1])):
		print(f"{len(s):4} seeds {sorted(s)[:6]} {k}")
	print(dict(total), len(used), "different cards activated")
	return not kinds


def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("--only", default="")
	ap.add_argument("--random")
	ap.add_argument("--players", type=int, default=2)
	ap.add_argument("--lp", type=int, default=8000)
	ap.add_argument("--child", action="store_true")
	a = ap.parse_args()
	if a.child:
		return child(int(a.random), a.players, a.lp)
	if a.random:
		return 0 if rand(a) else 1
	bad = 0
	for f in TESTS:
		if a.only in f.__name__:
			try:
				f()
				print("ok    ", f.__name__, flush=True)
			except Exception as e:  # noqa: BLE001
				import traceback
				bad += 1
				print("FAILED", f.__name__, "|", e if isinstance(e, AssertionError) else traceback.format_exc(), flush=True)
	return 1 if bad else 0


if __name__ == "__main__":
	sys.exit(main())

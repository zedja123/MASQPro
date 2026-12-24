#!/usr/bin/env python3
"""The skill card and the rules of the boss (c279000001 of ZedjaCustomCards) in the real core: scripted cases and random duels.

  boss_test.py [first seed] [seeds]

Settings as in tests/domain/random_duels.py: OCGCORE, EDOPRO_TOOLS, EDOPRO_CDB; and EDOPRO_CUSTOM with ZedjaCustomCards.
"""
import collections
import os
import random
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [os.environ.get("EDOPRO_TOOLS", "/home/user/CardScripts/.claude/skills/edopro-card-scripting/tools"), str(HERE.parent / "domain")]
from duelsim import MSG_NAME, Duel, Policy, RandomPolicy, find_script, resp_idle  # noqa: E402

SKILL, GRASS, CODE_TALKER = 279000001, 11110587, 0x101
DECK = HERE / "code-talker.ydk"


def boss_deck():
	deck, part = {"#main": [], "#extra": [], "!side": []}, "#main"
	for line in DECK.read_text().splitlines():
		if line in deck:
			part = line
		elif line.isdigit():
			deck[part].append(int(line))
	return deck["#main"], deck["#extra"]


def pool():
	main, extra = [], []
	for folder in os.environ["EDOPRO_CDB"].split(os.pathsep):
		for i, t in sqlite3.connect(f"{folder}/cards.cdb").execute("select id, type from datas where ot & 3 and alias = 0 order by id"):
			if not t & 0xC004000 | (t & 1 and t & 0x4000000) and find_script(f"c{i}.lua"):
				(extra if t & 1 and t & 0x4802040 else main).append(i)
	return main, extra


MAIN, EXTRA = boss_deck()
ALL_MAIN, ALL_EXTRA = pool()


def duel(seed=1, lp=8000, other=None, hand=(), other_extra=()):
	d = Duel(seed=seed, lp=lp)
	rng = random.Random(seed)
	for c in other or rng.sample(ALL_MAIN, 40):
		d.add(c, 0, "deck")
	for c in other_extra:
		d.add(c, 0, "extra")
	for c in rng.sample(MAIN, len(MAIN)):
		d.add(c, 1, "deck")
	for c in EXTRA:
		d.add(c, 1, "extra")
	for c in hand:
		d.add(c, 0, "hand")
	return d


def ask(d, text):
	return eval(d.lua(f"Debug.Message(({text}))")[-1])


def counts(d):
	return tuple(ask(d, f"Duel.GetFieldGroupCount(1,{loc},0)") for loc in (1, 0x40, 2, 4))


class Turns(Policy):
	"""Passes. `at(turn)` runs at the first choice of the Main Phase of a turn, and can answer it."""
	def __init__(self, at):
		super().__init__()
		self.at, self.seen = at, set()

	def on_select_idlecmd(self, d, m):
		turn = ask(d, "Duel.GetTurnCount()")
		first = turn not in self.seen
		self.seen.add(turn)
		answer = self.at(d, turn, first, m)
		return answer or resp_idle(7)


def check(name, ok, *what):
	print("ok    " if ok else "FAILED", name, *([] if ok else what), flush=True)
	return ok


def scripted():
	good = True
	log = {}

	# The Deck, the Extra Deck, the hand and the skill card itself.
	def at(d, turn, first, m):
		if first:
			log[turn] = counts(d), sorted(d.codes(1, "deck") + d.codes(1, "hand"))
			if turn == 4:
				d.lua("Debug.SetLP=1 Duel.SetLP(1,Duel.GetLP(1)-1000)")
	d = duel()
	d.start()
	d.run(Turns(at), 200, lambda d, m: ask(d, "Duel.GetTurnCount()") > 8)
	mains = {t: v[0] for t, v in log.items()}
	good &= check("40 and 15 cards, and at least 1 drawn", not d.errors and all(v[:2] == (40, 15) for v in mains.values()) and mains[2][2] == 5 and mains[4][2] == 6, mains, d.errors)
	good &= check("the skill card is not in the duel, and the Deck keeps its list", all(SKILL not in v[1] for v in log.values()) and all(
		collections.Counter(MAIN) - collections.Counter([SKILL]) == collections.Counter(d.codes(1, "deck")) for _ in [0]))

	# Where the cards go: a random place that is neither the top nor the bottom, and the others keep their order.
	places = []
	d = duel(7)
	d.lua("""
local send=Duel.SendtoDeck
local function order(skip) local t={} for tc in Duel.GetFieldGroup(1,LOCATION_DECK,0):Iter() do if tc~=skip then t[tc:GetSequence()]=tc:GetCode() end end
 local l={} for i=0,60 do if t[i] then l[#l+1]=t[i] end end return table.concat(l,',') end
Duel.SendtoDeck=function(c,p,seq,r)
 local before=order() local res=send(c,p,seq,r)
 if seq==16 and c:IsLocation(LOCATION_DECK) then Debug.Message('PLACE|'..c:GetSequence()..'|'..Duel.GetFieldGroupCount(1,LOCATION_DECK,0)..'|'..tostring(before==order(c))) end
 return res
end""", "place.lua")
	d.start()
	d.run(Turns(lambda *_: None), 400, lambda d, m: ask(d, "Duel.GetTurnCount()") > 30)
	places = [x.split("|")[1:] for x in d.script_log if x.startswith("PLACE")]
	good &= check(f"{len(places)} cards go to random places of the Deck without a shuffle",
	              len({x[0] for x in places}) > 10 and all(0 < int(a) < int(n) - 1 and same == "true" for a, n, same in places), places)

	# Hosts and puzzles can number the cards of a Deck: 16 is no random place there.
	numbered = ALL_MAIN[:30]
	d = Duel(seed=1)
	for i, c in enumerate(numbered):
		d.add(c, 0, "deck", seq=i)
	d.lua("".join(f"Debug.AddCard({c},1,1,LOCATION_DECK,{i},POS_FACEDOWN_DEFENSE)\n" for i, c in enumerate(numbered)))
	want = [numbered[1], numbered[0], *numbered[2:]]
	decks = [[c["code"] for c in sorted(d.state()[p, "deck"], key=lambda c: c["seq"])] for p in (0, 1)]
	good &= check("cards with numbers keep their order when a duel is set up", decks == [want, want], decks)

	# Draws until there are 5 cards.
	hands = {}
	def at(d, turn, first, m):
		if first:
			hands[turn] = counts(d)[2]
			if turn == 2:
				d.lua("for tc in Duel.GetFieldGroup(1,LOCATION_HAND,0):Iter() do end local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_PHASE+PHASE_END) e:SetCountLimit(1)"
				      " e:SetOperation(function() Duel.SendtoGrave(Duel.GetFieldGroup(1,LOCATION_HAND,0):Filter(function(c) return c:GetSequence()>0 end,nil),REASON_RULE) end) Duel.RegisterEffect(e,1)")
	d = duel(2)
	d.start()
	d.run(Turns(at), 200, lambda d, m: ask(d, "Duel.GetTurnCount()") > 4)
	good &= check("draws until it has 5 cards", hands.get(4) == 5 and not d.errors, hands, d.errors)

	# That Grass Looks Greener.
	seen = []
	def at(d, turn, first, m):
		if m.player == 0:
			seen.append((ask(d, "Duel.GetFieldGroupCount(0,1,0)"), counts(d)[0]))
			for i, a in enumerate(m.data["activate"]):
				if (a.get("code") if isinstance(a, dict) else a[0]) == GRASS and first:
					return resp_idle(5, i)
	d = duel(3, other=[89631139] * 60, hand=[GRASS])
	d.start()
	d.run(Turns(at), 100, lambda d, m: ask(d, "Duel.GetTurnCount()") > 2)
	good &= check("That Grass Looks Greener sends 20 of 60 cards", seen[:2] == [(60, 40), (40, 40)], seen)

	# Win conditions, limits of LP, and the skill.
	op = ("local e=Effect.GlobalEffect() e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS) e:SetCode(EVENT_PHASE+PHASE_END) e:SetCountLimit(1) e:SetCondition(function() return Duel.GetTurnCount()==%d end)"
	      " e:SetOperation(function(e,tp) %s end) Duel.RegisterEffect(e,0)")
	lps, summoned = {}, {}
	def at(d, turn, first, m):
		if first:
			lps[turn] = ask(d, "Duel.GetLP(1)")
			summoned[turn] = counts(d)[3]
	d = duel(4, lp=60000)
	d.start()
	for turn, what in ((1, "Duel.Win(0,16) Duel.Win(0,16)"), (3, "Duel.Win(0,16)"), (5, "Duel.Win(0,17)"), (7, "Duel.SetLP(1,1)"), (9, "Duel.Damage(1,30000,REASON_EFFECT)")):
		d.lua(op % (turn, what))
	d.run(Turns(at), 300, lambda d, m: ask(d, "Duel.GetTurnCount()") > 12)
	want = {1: 60000, 2: 52000, 4: 52000, 6: 44000, 8: 36000, 10: 28000}
	good &= check("8000 damage once for each win condition, and 8000 at most for an effect", {t: lps.get(t) for t in want} == want and not d.errors and d.winner is None, lps, d.errors)
	good &= check("1 Code Talker in each turn of the boss for 4000 LP", [summoned.get(t) for t in (1, 2, 4, 6, 8)] == [0, 1, 2, 3, 4], summoned)
	fields = d.codes(1, "mzone")
	db = sqlite3.connect(f"{os.environ['EDOPRO_CDB'].split(os.pathsep)[0]}/cards.cdb")
	good &= check("only Code Talkers", fields and all(db.execute("select setcode & 0xfff from datas where id=?", (c,)).fetchone()[0] == CODE_TALKER for c in fields), fields)

	d = duel(5)
	d.start()
	d.lua(op % (1, "Duel.Win(0,16)"))
	d.run(Turns(lambda *_: None), 100)
	good &= check("a win condition ends a duel with 8000 LP", d.ended and d.winner == 0, d.winner)
	d = duel(6)
	d.start()
	d.lua(op % (1, "Duel.Win(1,16)"))
	d.run(Turns(lambda *_: None), 100)
	good &= check("the win conditions of the boss are the usual ones", d.ended and d.winner == 1, d.winner)
	return good


def rand(first, seeds):
	total = collections.Counter()
	errors = collections.Counter()
	for seed in range(first, first + seeds):
		rng = random.Random(seed)
		d = duel(seed, lp=rng.choice((8000, 24000)), other=rng.sample(ALL_MAIN, rng.choice((40, 60))), other_extra=rng.sample(ALL_EXTRA, 15))
		d.start()

		def until(d, m):
			total["choices"] += 1
			if m.name in ("SELECT_IDLECMD", "SELECT_BATTLECMD"):
				deck, extra = counts(d)[:2]
				total["short"] += deck < 40 or extra < 15
		try:
			d.run(RandomPolicy(seed), 400, until)
		except Exception as e:
			# The random player does not know every declaration.
			known = {x[0] for x in d.retry_log[-3:]} == {"ANNOUNCE_CARD"}
			total["given up"] += 1
			if not known:
				errors[f"seed {seed}: {e!r}"[:200]] += 1
		total["duels"] += 1
		total["ended"] += d.ended
		for e in d.errors:
			errors[e[:200]] += 1
	return check(f"random duels {dict(total)}", not errors and not total["short"], errors.most_common(5))


if __name__ == "__main__":
	first, seeds = (int(x) for x in (sys.argv[1:] + ["1", "60"])[:2]) if len(sys.argv) > 2 else (1, 60)
	good = scripted()
	good &= rand(first, seeds)
	sys.exit(not good)

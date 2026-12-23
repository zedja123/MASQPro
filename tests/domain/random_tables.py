#!/usr/bin/env python3
"""Seeded random duels with 3 or 4 players and official cards: crashes, script errors, engine
functions that got "your opponent" without one chosen, prompts that can't be answered.

  random_tables.py SEEDS [--players 3|4] [--prompts 400] [--lp 8000] [--leave]     SEEDS is a range like 1-40

With low LP players are eliminated early; --leave makes players surrender at random moments. After an
elimination: no card of that player is left, they are not asked anything and have no further turn.
Every duel is repeated from its responses and the players who left, like a replay: same messages.
"""
import argparse
import hashlib
import os
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from random_duels import LOCATION_DECK_MASTER, card_pool, deck, seeds


def check_eliminated(d):
	out, turn = set(), None
	for m in d.messages:
		if m.name == "ELIMINATED":
			out.add(m.raw[0])
		elif m.name == "NEW_TURN":
			turn = m.player
			if turn in out:
				yield f"turn of an eliminated player {turn}"
		elif m.type in PROMPTS and m.player in out:
			yield f"{m.name} for an eliminated player"
	for seat in d.seats:
		for loc in ("mzone", "szone", "hand", "deck", "grave", "removed", "extra"):
			for card in d.cards(seat, loc):
				if card[1] is None:
					continue
				if seat in out:
					yield f"{card[1]} in the {loc} of an eliminated player"
				elif card[3] in out:
					yield f"{card[1]} in the {loc} belongs to an eliminated player"


def child(seed, players, prompts, lp, leave):
	global PROMPTS
	from seats import PROMPTS, RandomPolicy, SeatDuel

	class Leaver(RandomPolicy):
		def respond(self, duel, m):
			gone = duel.eliminated()
			if leave and self.rng.random() < .007:
				seat = self.rng.choice([s for s in duel.seats if s not in gone])
				if duel.leave(seat) < 2:
					duel.ended = True
			return super().respond(duel, m)
	main_deck, extra, monsters = card_pool()

	def table():
		rng = random.Random(seed)
		d = SeatDuel(players, seed=seed)
		d.lua("".join(f"Debug.SetPlayerInfo({s},{lp},5,1) " for s in d.seats), "hands.lua")
		for s in d.seats:
			m, e = deck(rng, main_deck, extra)
			for c in m:
				d.add(c, s, "deck")
			for c in e:
				d.add(c, s, "extra")
			d.add(rng.choice(monsters), s, LOCATION_DECK_MASTER, pos=0x0A)
		d.start()
		return d
	d = table()
	try:
		d.run(Leaver(seed), max_prompts=prompts)
	except Exception as ex:  # noqa: BLE001
		if not (d.retry_log and all(x[0] == "ANNOUNCE_CARD" for x in d.retry_log)):
			print("PROBLEM", f"{type(ex).__name__}: {str(ex)[:200]}".replace("\n", " "))
	for e in check_eliminated(d):
		print("PROBLEM", e)
	print("DIGEST", hashlib.sha1(repr([(m.type, m.raw) for m in d.messages]).encode()).hexdigest()[:16])
	again = table()
	again.replay(d.log)
	a, b = [[(m.type, m.raw) for m in x.messages] for x in (d, again)]
	if b[:len(a)] != a:  # the repeated duel also shows what the last response did
		n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
		print("PROBLEM", "the replay differs")
		print("DIFF", n, len(a), len(b), a[n:n + 2], b[n:n + 2])
	print("OUT", len(d.eliminated()))
	for e in d.errors:
		print("PROBLEM", e[:300].replace("\n", " "))
	print("USED", *{m.data.get("code") for m in d.messages if m.name == "CHAINING"})
	print("TURNS", sum(m.name == "NEW_TURN" for m in d.messages))


def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("seeds")
	ap.add_argument("--players", type=int, default=4)
	ap.add_argument("--prompts", type=int, default=400)
	ap.add_argument("--lp", type=int, default=8000)
	ap.add_argument("--leave", action="store_true")
	ap.add_argument("--child", action="store_true")
	a = ap.parse_args()
	if a.child:
		return child(int(a.seeds), a.players, a.prompts, a.lp, a.leave)

	def one(seed):
		cmd = [sys.executable, __file__, str(seed), "--child", "--players", str(a.players), "--prompts", str(a.prompts),
		       "--lp", str(a.lp)] + ["--leave"] * a.leave
		try:
			r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
		except subprocess.TimeoutExpired:
			return seed, "PROBLEM timeout"
		return seed, r.stdout + (f"PROBLEM CRASH rc={r.returncode} {r.stderr[-300:]!r}\n" if r.returncode else "")
	kinds, where, used, turns, outs = Counter(), defaultdict(set), set(), 0, 0
	with ThreadPoolExecutor(os.cpu_count()) as pool:
		for seed, out in pool.map(one, seeds(a.seeds)):
			for line in out.splitlines():
				if line.startswith("PROBLEM"):
					k = re.sub(r"0x[0-9a-f]+", "", line[8:])
					kinds[k] += 1
					where[k].add(seed)
				elif line.startswith("USED"):
					used |= set(line.split()[1:])
				elif line.startswith("OUT"):
					outs += int(line.split()[1])
				elif line.startswith("TURNS"):
					turns += int(line.split()[1])
	for k, n in kinds.most_common():
		print(f"{n:4} seeds {sorted(where[k])[:6]} {k}")
	bad = set().union(*where.values()) if where else set()
	print(f"{len(seeds(a.seeds))} duels, {turns} turns, {outs} eliminations, {len(used)} different cards activated, {len(bad)} duels with problems")
	return 1 if bad else 0


if __name__ == "__main__":
	sys.exit(main())

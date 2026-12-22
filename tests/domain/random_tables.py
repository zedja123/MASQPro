#!/usr/bin/env python3
"""Seeded random duels with 3 or 4 players and official cards: crashes, script errors, engine
functions that got "your opponent" without one chosen, prompts that can't be answered.

  random_tables.py SEEDS [--players 3|4] [--prompts 400]      SEEDS is a range like 1-40
"""
import argparse
import os
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from random_duels import card_pool, deck, seeds


def child(seed, players, prompts):
	from seats import RandomPolicy, SeatDuel
	main_deck, extra, _ = card_pool()
	rng = random.Random(seed)
	d = SeatDuel(players, seed=seed)
	d.lua("".join(f"Debug.SetPlayerInfo({s},8000,5,1) " for s in d.seats), "hands.lua")
	for s in d.seats:
		m, e = deck(rng, main_deck, extra)
		for c in m:
			d.add(c, s, "deck")
		for c in e:
			d.add(c, s, "extra")
	d.start()
	try:
		d.run(RandomPolicy(seed), max_prompts=prompts)
	except Exception as ex:  # noqa: BLE001
		if not (d.retry_log and all(x[0] == "ANNOUNCE_CARD" for x in d.retry_log)):
			print("PROBLEM", f"{type(ex).__name__}: {str(ex)[:200]}".replace("\n", " "))
	for e in d.errors:
		print("PROBLEM", e[:300].replace("\n", " "))
	print("USED", *{m.data.get("code") for m in d.messages if m.name == "CHAINING"})
	print("TURNS", sum(m.name == "NEW_TURN" for m in d.messages))


def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("seeds")
	ap.add_argument("--players", type=int, default=4)
	ap.add_argument("--prompts", type=int, default=400)
	ap.add_argument("--child", action="store_true")
	a = ap.parse_args()
	if a.child:
		return child(int(a.seeds), a.players, a.prompts)

	def one(seed):
		cmd = [sys.executable, __file__, str(seed), "--child", "--players", str(a.players), "--prompts", str(a.prompts)]
		try:
			r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
		except subprocess.TimeoutExpired:
			return seed, "PROBLEM timeout"
		return seed, r.stdout + (f"PROBLEM CRASH rc={r.returncode} {r.stderr[-300:]!r}\n" if r.returncode else "")
	kinds, where, used, turns = Counter(), defaultdict(set), set(), 0
	with ThreadPoolExecutor(os.cpu_count()) as pool:
		for seed, out in pool.map(one, seeds(a.seeds)):
			for line in out.splitlines():
				if line.startswith("PROBLEM"):
					k = re.sub(r"0x[0-9a-f]+", "", line[8:])
					kinds[k] += 1
					where[k].add(seed)
				elif line.startswith("USED"):
					used |= set(line.split()[1:])
				elif line.startswith("TURNS"):
					turns += int(line.split()[1])
	for k, n in kinds.most_common():
		print(f"{n:4} seeds {sorted(where[k])[:6]} {k}")
	bad = set().union(*where.values()) if where else set()
	print(f"{len(seeds(a.seeds))} duels, {turns} turns, {len(used)} different cards activated, {len(bad)} duels with problems")
	return 1 if bad else 0


if __name__ == "__main__":
	sys.exit(main())

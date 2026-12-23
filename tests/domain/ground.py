#!/usr/bin/env python3
"""Testing ground, level 1: every official card is played on tables made for it.

  ground.py run OUT.jsonl [--cards 1,2|FILE] [--sample N] [--players 4] [--variants 8] [--prompts 160]
            [--time SECONDS]      continues a file that is already there
  ground.py report OUT.jsonl [--unreached] [--errors]
  ground.py show PASSCODE [--variant N]           one duel, message by message

Each card gets up to `variants` duels, with cards its script and its text mention in the hands, Decks,
GYs and banished piles. At the start of each Main Phase something happens to the card (it is Summoned,
destroyed by an opponent, used as material, discarded ...; see ground.lua). The functions of the script
are marked, so the report says which ones ran. What a condition looked for and did not find is put on
the table of the next duel. A card is done when every function has run.
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
LOCATION_DECK_MASTER = 0x40000000
PROMPTS = set(range(10, 27)) | {132, 140, 141, 142, 143, 212}
NOTHING = b"\xff\xff\xff\xff"
LOOSE = 5  # from this duel on, the conditions of the card count as met
FUNCTION = re.compile(r"\bfunction\b\s*([\w.:]*)\s*\(([^()]*)\)")
SEARCHES = re.compile(r"\bDuel\.(IsExistingMatchingCard|IsExistingTarget|GetMatchingGroup|GetMatchingGroupCount)\(")
METHODS = re.compile(r":(SetCondition|SetCode|Clone)\(")
NOISE = re.compile(r'--\[\[.*?\]\]|--[^\n]*|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', re.S)


SCRIPTS = {}


def blank(source):
	"""The same text with comments and strings blanked out."""
	return NOISE.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), source)


def functions(source):
	"""[(position after the parameters, name, line)]"""
	return [(m.end(), m.group(1) or "(function)", source.count("\n", 0, m.start()) + 1) for m in FUNCTION.finditer(blank(source))]


def mark(source):
	"""The script with a mark at the start of each function, on the same lines."""
	edits = [(pos, 0, f" GroundReach({i}) ") for i, (pos, _, _) in enumerate(functions(source))]
	edits += [(m.start(), 5, "Ground.") for m in SEARCHES.finditer(blank(source))]
	edits += [(m.start(1), len(m.group(1)), "Ground" + m.group(1).removeprefix("Set")) for m in METHODS.finditer(blank(source))]
	for pos, cut, text in sorted(edits, reverse=True):
		source = source[:pos] + text + source[pos + cut:]
	return source


class Cards:
	"""The official cards and the ones that go with a given card."""

	def __init__(self):
		import seats  # noqa: F401  (adds the CardScripts tools to the path)
		import sqlite3
		import duelsim as S
		from random_duels import card_pool
		self.S = S
		self.main, self.extra, self.monsters = card_pool()
		self.all = sorted(self.main + self.extra)
		self.rows = {c: S.DB.row(c) for c in self.all}
		self.is_extra, self.pools = set(self.extra), {}
		self.const = {}
		for f in ("constant.lua", "archetype_setcode_constants.lua", "card_counter_constants.lua"):
			for name, value in re.findall(r"^\s*(\w+)\s*=\s*(0x[0-9a-fA-F]+|\d+)", (S.SCRIPTS_ROOT / f).read_text(errors="replace"), re.M):
				self.const.setdefault(name, int(value, 0))
		db = next(Path(p) / "cards.cdb" if Path(p).is_dir() else Path(p) for p in os.environ["EDOPRO_CDB"].split(os.pathsep))
		with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
			self.text = dict(con.execute("select id, desc from texts"))
			self.name = dict(con.execute("select id, name from texts"))
		self.by_name = {n: c for c, n in self.name.items() if c in self.rows}
		self.by_set = defaultdict(list)
		for c in self.all:
			for sc in S.DB.setcodes(c):
				self.by_set[sc & 0xfff].append(c)

	def source(self, code):
		return (self.S.SCRIPTS_ROOT / "official" / f"c{code}.lua").read_text(encoding="utf-8", errors="replace").replace("\r", "")

	def related(self, code, rng):
		"""Cards that the script or the text mentions, by name, archetype, Type, Attribute, Level or kind."""
		src, text = blank(self.source(code)), self.text.get(code, "")
		words = sorted(set(re.findall(r"\b[A-Z][A-Z0-9_]+\b", src)))
		out = [int(n) for n in re.findall(r"\b\d{5,9}\b", src)]
		out += [self.const[w] for w in words if w.startswith("CARD_") and w in self.const]
		out += [self.by_name[n] for n in re.findall(r'"([^"]+)"', text) if n in self.by_name]
		out = [c for c in out if c in self.rows and c != code]
		rng.shuffle(out)
		out = out[:25]
		sets = {self.const[w] & 0xfff for w in words if w.startswith("SET_") and w in self.const}
		sets |= {sc & 0xfff for sc in self.S.DB.setcodes(code)}
		for s in sorted(sets):
			group = [c for c in self.by_set.get(s, ()) if c != code]
			out += rng.sample(group, min(14, len(group)))

		def some(n, kind=0, race=0, attribute=0, level=0):
			key = kind, race, attribute, level
			if key not in self.pools:
				self.pools[key] = [c for c, x in self.rows.items() if x[3] & 7 and x[3] & kind == kind and (not race or x[7] & race)
				                   and (not attribute or x[8] & attribute) and (not level or x[6] & 0xff == level)]
			group = self.pools[key]
			out.extend(rng.sample(group, min(n, len(group))))
		races = [self.const[w] for w in words if w.startswith("RACE_") and w in self.const and w != "RACE_ALL"]
		attributes = [self.const[w] for w in words if w.startswith("ATTRIBUTE_") and w in self.const and w != "ATTRIBUTE_ALL"]
		row = self.rows.get(code)
		if row and row[3] & 1:
			races.append(row[7])
			attributes.append(row[8])
		for r in races[:6]:
			some(6, 1, r)
			for a in attributes[:6]:
				some(3, 1, r, a)
		for a in attributes[:6]:
			some(6, 1, 0, a)
		kinds = [self.const[w] for w in words if w.startswith("TYPE_") and w in self.const
		         and w not in ("TYPE_MONSTER", "TYPE_SPELL", "TYPE_TRAP", "TYPE_EFFECT", "TYPE_TOKEN")]
		for k in kinds[:8]:
			some(6, k)
			for a in attributes[:3]:
				some(2, k, 0, a)
			for r in races[:3]:
				some(2, k | 1, r)
		for n in sorted(set(re.findall(r"\b(?:Level|Rank)s? (\d+)", text))):
			some(6, 1, 0, 0, int(n))
		return [c for c in dict.fromkeys(out) if c in self.rows]

	def varied(self, rng, n):
		return rng.sample(self.main, n * 3 // 4) + rng.sample(self.extra, n // 4)


def announce(cards, opcodes, prefer):
	"""A card that meets the condition of "declare a card name"."""
	K = {v: k for k, v in cards.const.items() if k.startswith("OPCODE_")}
	full = {}
	for name, value in re.findall(r"^\s*(OPCODE_\w+)\s*=\s*(0x[0-9a-fA-F]+)", (cards.S.SCRIPTS_ROOT / "constant.lua").read_text(errors="replace"), re.M):
		full[int(value, 0)] = name[7:]
	del K

	def fits(code):
		row = cards.rows[code]
		if row[1]:
			return False
		stack = []
		for op in opcodes:
			name = full.get(op)
			if name is None:
				stack.append(op)
			elif name in ("ALLOW_ALIASES", "ALLOW_TOKENS"):
				pass
			elif name in ("ISCODE", "ISSETCARD", "ISTYPE", "ISRACE", "ISATTRIBUTE"):
				v = stack.pop()
				stack.append(int({"ISCODE": lambda: v == code, "ISTYPE": lambda: row[3] & v, "ISRACE": lambda: row[7] & v,
				                  "ISATTRIBUTE": lambda: row[8] & v,
				                  "ISSETCARD": lambda: any(s & 0xfff == v & 0xfff and s & v & 0xf000 == v & 0xf000 for s in cards.S.DB.setcodes(code))}[name]() and 1))
			elif name.startswith("GET"):
				stack.append({"GETCODE": code, "GETTYPE": row[3], "GETRACE": row[7], "GETATTRIBUTE": row[8]}.get(name, 0))
			elif name in ("NOT", "NEG", "BNOT"):
				v = stack.pop()
				stack.append({"NOT": int(not v), "NEG": -v, "BNOT": ~v}[name])
			else:
				b, a = stack.pop(), stack.pop()
				stack.append({"ADD": a + b, "SUB": a - b, "MUL": a * b, "DIV": a // b if b else 0, "AND": int(bool(a and b)),
				              "OR": int(bool(a or b)), "BAND": a & b, "BOR": a | b, "BXOR": a ^ b}.get(name, 0))
		return len(stack) == 1 and stack[0]
	for code in [*prefer, *cards.main[::7], *cards.extra[::5], *cards.all]:
		if code in cards.rows and fits(code):
			return code
	return 89631139


def make_policy(cards, code, rng, active):
	from seats import RandomPolicy, i32, resp_idle

	class Focus(RandomPolicy):
		"""Plays the tested card whenever it can; the other players act now and then."""

		def wanted(self, items):
			return [i for i, x in enumerate(items) if x["code"] == code]

		def on_select_idlecmd(self, duel, m):
			d = m.data
			self.last = self.last if getattr(self, "turn", None) == len(duel.messages) else 0
			if m.player == 0:
				choices = [(t, i) for t, key in ((5, "activate"), (1, "spsummon"), (0, "summon"), (4, "sset"), (3, "mset"))
				           for i in self.wanted(d[key])]
				if choices and self.rng.random() < .85:
					best = [x for x in choices if x[0] in (5, 1)] or choices
					return resp_idle(*self.rng.choice(best))
			keep, self.act_bias = self.act_bias, .45 if m.player == 0 else active
			try:
				return super().on_select_idlecmd(duel, m)
			finally:
				self.act_bias = keep

		def on_select_battlecmd(self, duel, m):
			d = m.data
			if m.player == 0:
				if (w := self.wanted(d["activate"])) and self.rng.random() < .8:
					return resp_idle(0, self.rng.choice(w))
				if (w := self.wanted(d["attack"])) and self.rng.random() < .9:
					return resp_idle(1, self.rng.choice(w))
			return super().on_select_battlecmd(duel, m)

		def on_select_chain(self, duel, m):
			if (w := self.wanted(m.data["chains"])) and self.rng.random() < .9:
				return i32(self.rng.choice(w))
			if m.data["chains"] and not m.data["forced"] and self.rng.random() > (.4 if m.player == 0 else active):
				return i32(-1)
			return super().on_select_chain(duel, m)

		def on_select_effectyn(self, duel, m):
			return i32(1) if m.data["code"] == code else super().on_select_effectyn(duel, m)

		def on_select_option(self, duel, m):
			return super().on_select_option(duel, m)

		def on_announce_card(self, duel, m):
			return i32(announce(cards, m.data["options"], duel.announce_candidates))
	return Focus(rng.randrange(1 << 30))


# fewer cards, for the cards whose searches for materials take too long on a full table
THIN = bool(os.environ.get("GROUND_THIN"))


def table(cards, code, variant, players, wanted=(), make=None, mirror=False):
	"""The duel for one variant, ready to run."""
	from seats import DUEL_DOMAIN, DUEL_MODE_MR5, DUEL_PSEUDO_SHUFFLE, SeatDuel
	rng = random.Random(code * 64 + variant)
	source = cards.source(code)
	names = functions(source)
	marked = mark(source).encode()
	import seats

	class Table(SeatDuel):
		def _read_script(self, payload, duel, name):
			key = name.decode()
			if key.startswith("c") and key != f"c{code}.lua":
				if key not in SCRIPTS:
					path = cards.S.SCRIPTS_ROOT / "official" / key
					SCRIPTS[key] = path.read_bytes() if path.exists() else None
				data = SCRIPTS[key]
				if data is not None:
					return 1 if seats.lib.OCG_LoadScript(duel, data, len(data), name) > 0 else 0
			return super()._read_script(payload, duel, name)

		def _load_file(self, name):
			if name == f"c{code}.lua":
				return seats.lib.OCG_LoadScript(self.ptr, marked, len(marked), name.encode()) > 0
			return super()._load_file(name)
	flags = DUEL_MODE_MR5 | DUEL_PSEUDO_SHUFFLE | DUEL_DOMAIN | (2 if variant % 2 else 0)  # 2: attacks in the first turn
	d = (make or Table)(players, seed=code % 100000 * 16 + variant + 1, flags=flags)
	d.lua((HERE / "ground.lua").read_text(), "ground.lua")
	low = variant % 4 == 1
	d.lua("".join(f"Debug.SetPlayerInfo({s},{3000 if low and s == 0 else 8000},5,1) " for s in d.seats), "hands.lua")
	kind = cards.rows[code][3]
	extra, monster = code in cards.is_extra, kind & 1
	related = cards.related(code, rng)
	rng.shuffle(related)
	if THIN:
		del related[6:]
	fits = [c for c in related if c not in cards.is_extra]
	fits_extra = [c for c in related if c in cards.is_extra]
	if variant >= LOOSE:
		d.lua("Ground.loose=true", "loose.lua")
	d.announce_candidates = related[:20]
	main_monsters = [c for c in fits if cards.rows[c][3] & 1] or rng.sample(cards.main, 1)
	own = "extra" if extra else "deck"

	def pile(seat, mine, others):
		deck = rng.sample(cards.main, others) + rng.sample(fits, min(mine, len(fits)))
		rng.shuffle(deck)
		for c in deck:
			d.add(c, seat, "deck")
	pile(0, 40, 12)
	for c in rng.sample(cards.extra, 4) + fits_extra[:20]:
		d.add(c, 0, "extra")
	# the card itself: in the Deck, in the hand, in play, in the GY, banished
	for _ in range(2):
		d.add(code, 0, own)
	if not extra:
		d.add(code, 0, "hand")
	field = 0
	if monster and variant % 3 != 1:
		d.add(code, 0, "mzone", seq=2, pos=8 if variant % 4 == 3 and not kind & 0x4000000 else 1)
		field |= 4
	elif kind & 6 and variant % 2 == 0:
		if kind & 0x80000:
			d.add(code, 0, "fzone", pos=10 if variant % 4 else 5)
		else:
			d.add(code, 0, "szone", seq=2, pos=5 if kind & 0x20000 and variant % 4 == 2 else 10)
	elif kind & 0x1000000 and variant % 3 == 1:
		d.add(code, 0, "pzone", seq=0, pos=5)
	if variant % 3 == 2:
		d.add(code, 0, "grave")
	if variant % 5 == 4:
		d.add(code, 0, "removed")
	spells = [c for c in fits if cards.rows[c][3] & 6]
	# what the conditions of earlier duels looked for
	placed = {"mzone": [], "szone": [], "hand": [], "grave": [], "removed": [], "deck": [], "extra": []}
	other = {k: [] for k in placed}
	from seats import LOC
	for s, o, c in (w for w in wanted if w[2] in cards.rows):
		for mask, side in ((s, placed), (o, other)):
			options = [n for n in placed if mask & LOC[n]]
			if options:
				side[rng.choice(options)].append(c)
	for side, seat in ((placed, 0), (other, 1)):
		for place in ("hand", "grave", "removed", "deck", "extra"):
			for c in list(dict.fromkeys(side[place]))[:8]:
				d.add(c, seat, "extra" if c in cards.is_extra and place in ("hand", "deck") else place)
	seats_used = {}

	def on_field(seat, codes, busy=0):
		seq = 0
		for c in codes:
			while busy >> seq & 1:
				seq += 1
			if seq > 4 or not cards.rows[c][3] & 1:
				break
			d.add(c, seat, "mzone", seq=seq, pos=1 if cards.rows[c][3] & 0x4000000 or rng.random() < .75 else 8 if rng.random() < .4 else 4)
			busy |= 1 << seq
		seats_used[seat] = busy
	mine = [c for c in dict.fromkeys(placed["mzone"]) if cards.rows[c][3] & 1]
	rng.shuffle(mine)
	on_field(0, (mine + rng.sample(main_monsters, min(3, len(main_monsters))))[:3], field)
	backs = [c for c in dict.fromkeys(placed["szone"]) if cards.rows[c][3] & 6 and not cards.rows[c][3] & 0x80000]
	for i, c in enumerate((backs + rng.sample(spells, min(1, len(spells))))[:2]):
		if not cards.rows[c][3] & 0x80000:
			d.add(c, 0, "szone", seq=(0, 4)[i] if not kind & 0x1000000 else (1, 3)[i], pos=5 if cards.rows[c][3] & 0x20000 else 10)
	for c in rng.sample(fits, min(4, len(fits))):
		d.add(c, 0, "hand")
	for c in rng.sample(related, min(12, len(related))) + cards.varied(rng, 8):
		d.add(c, 0, "grave")
	for c in rng.sample(related, min(4, len(related))) + cards.varied(rng, 4):
		d.add(c, 0, "removed")
	theirs = [c for c in dict.fromkeys(other["mzone"]) if cards.rows[c][3] & 1]
	same = rng.getstate()
	for seat in d.seats[1:]:
		if mirror:
			rng.setstate(same)
		pile(seat, 4, 20)
		for c in rng.sample(cards.extra, 6):
			d.add(c, seat, "extra")
		foes = (rng.sample(theirs, min(2, len(theirs))) if theirs else []) + rng.sample(cards.monsters, 2) + rng.sample(main_monsters, min(1, len(main_monsters)))
		on_field(seat, foes[:4] if variant % 4 != 2 or seat != 1 or mirror else theirs[:1])
		for i, c in enumerate(rng.sample([x for x in cards.main if cards.rows[x][3] & 6 and not cards.rows[x][3] & 0x80000], 2)):
			d.add(c, seat, "szone", seq=1 + i, pos=10)
		for c in cards.varied(rng, 8):
			d.add(c, seat, "grave")
		for c in cards.varied(rng, 4):
			d.add(c, seat, "removed")
	masters = rng.sample(cards.monsters, 2)
	for i, seat in enumerate(d.seats):
		d.add(masters[min(i, 1)] if mirror else rng.choice(cards.monsters), seat, LOCATION_DECK_MASTER, pos=0x0A)
	order = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
	if not monster:
		order = [0, 8, 6, 2, 0, 4, 5, 6, 10, 12, 8, 13, 11]
	if variant:
		rng.shuffle(order)
		if monster:  # Summoned often, because most effects need it
			order = [x for o in order for x in ((1, o) if o != 1 else (1,))]
	if variant % 4 == 2:
		order = [0, 0, 0, 0] + order
	counters = sorted({cards.const[w] for w in re.findall(r"\bCOUNTER_\w+", source) if w in cards.const} | {int(x, 0) for x in re.findall(r"AddCounter\((0x[0-9a-f]+)", source)} | {
		int(x, 0) for x in re.findall(r"EnableCounterPermit\((0x[0-9a-f]+)", source)})
	d.lua(f"Ground.Start({code},{variant},{{{','.join(map(str, order))}}},{{{','.join(map(str, counters))}}})", "start.lua")
	d.start()
	return d, names, rng


def run_duel(d, policy, prompts, watch=None):
	"""Plays until `prompts` real choices were made; windows without anything to chain do not count."""
	from seats import Policy
	real, total = 0, 0
	while real < prompts and total < prompts * 6:
		m = d.step()
		if m is None:
			return
		total += 1
		if watch:
			watch(m)
		if m.name == "SELECT_CHAIN" and not m.data["chains"]:
			d.respond(NOTHING)
			continue
		real += 1
		if getattr(d, "_retrying", False):
			d.retry_log.append((m.name, m.player, ""))
			if len(d.retry_log) > 30:
				raise RuntimeError(f"too many invalid answers to {m.name}")
			d.respond(Policy().respond(d, m))
		else:
			d.respond(policy.respond(d, m))


def own_faults_removed(errors):
	"""Without the errors that come from the events this test raises: single events have no group nor cause."""
	out, ours = [], False
	for e in errors:  # the traceback comes first, then the message
		if "stack traceback" in e:
			ours = "'announce'" in e
			if not ours:
				out.append(e)
		elif not ours:
			out.append(e)
		else:
			ours = False
	return out


def play(cards, code, variant, players, prompts, wanted=()):
	"""(functions that ran, what was missing, [errors], [invalid answers])"""
	d, names, rng = table(cards, code, variant, players, wanted)
	policy = make_policy(cards, code, rng, (.35, .1, .5, .2)[variant % 4])
	problems = []
	try:
		run_duel(d, policy, prompts)
	except Exception as e:  # noqa: BLE001
		problems.append(f"{type(e).__name__}: {str(e)[:200]}")
	d.lua("Ground.Report()", "report.lua")
	reached, missing = set(), []
	for line in d.script_log:
		if line.startswith("REACHED"):
			reached |= {int(x) for x in line.split()[1:]}
		elif line.startswith("MISSING"):
			missing += [tuple(map(int, x.split(","))) for x in line.split()[1:]]
	problems += own_faults_removed(d.errors)
	retries = [f"{n} {p}" for n, p, _ in d.retry_log]
	d.close()
	return reached, missing, problems, retries, names


def work(players, variants, prompts):
	"""Worker: a passcode on each line of the input, a result on each line of the output."""
	cards = Cards()
	print("ready", flush=True)
	for line in sys.stdin:
		code = int(line)
		start = time.time()
		reached, wanted, errors, retries, total, used = set(), [], {}, Counter(), 0, 0
		for v in range(variants):
			print("at", v, flush=True)
			got, missing, problems, bad, names = play(cards, code, v, players, prompts, wanted)
			total, used = len(names), v + 1
			reached |= got
			wanted = list(dict.fromkeys(missing + wanted))[:60]
			for p in problems:
				errors.setdefault(p.replace("\n", " ")[:300], v)
			retries.update(x.split()[0] for x in bad)
			if len(reached) == total and v >= 1:
				break
		left = [f"{names[i][1]}:{names[i][2]}" for i in range(total) if i not in reached]
		print("done", json.dumps(dict(code=code, functions=total, left=left, errors=errors, retries=dict(retries), duels=used,
		                              time=round(time.time() - start, 2))), flush=True)


def run(a):
	out = Path(a.out)
	done = {json.loads(x)["code"] for x in out.read_text().splitlines()} if out.exists() else set()
	if a.cards:
		todo = [int(x) for x in re.findall(r"\d+", Path(a.cards).read_text() if Path(a.cards).exists() else a.cards)]
	else:
		from random_duels import card_pool
		main_deck, extra, _ = card_pool()
		todo = sorted(main_deck + extra)
		random.Random(5).shuffle(todo)
	if a.sample:
		todo = todo[:a.sample]
	todo = [c for c in todo if c not in done]
	print(f"{len(todo)} cards to do, {len(done)} done", flush=True)
	lock, end = threading.Lock(), time.time() + a.time
	queue = iter(todo)

	def one():
		p, errors = None, tempfile.TemporaryFile("w+")
		while time.time() < end:
			with lock:
				code = next(queue, None)
			if code is None:
				break
			if p is None or p.poll() is not None:
				p = subprocess.Popen([sys.executable, getattr(a, "worker", __file__), "work", str(a.players), str(a.variants), str(a.prompts)],
				                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, text=True,
				                     env={**os.environ, "PYTHONHASHSEED": "0", "PYTHONFAULTHANDLER": "1"})
				if p.stdout.readline() != "ready\n":
					raise SystemExit("the worker did not start; try: ground.py show PASSCODE")
			hang = threading.Timer(a.limit, p.kill)
			hang.start()
			p.stdin.write(f"{code}\n")
			p.stdin.flush()
			variant, result, start = 0, None, time.time()
			for line in p.stdout:
				if line.startswith("at"):
					variant = int(line.split()[1])
				elif line.startswith("done"):
					result = json.loads(line[5:])
					break
			hang.cancel()
			if result is None:
				p.wait()
				kind = "HANG" if time.time() - start >= a.limit - 1 else f"CRASH {p.returncode}"
				errors.seek(0)
				kind += " " + " ".join(errors.read().split("\n")[-4:])[-250:]
				errors.truncate(0)
				result = dict(code=code, functions=0, left=[], errors={kind: variant}, retries={}, duels=variant + 1, time=0)
			with lock, out.open("a") as f:
				f.write(json.dumps(result) + "\n")
		if p and p.poll() is None:
			p.stdin.close()
			p.wait()
	threads = [threading.Thread(target=one) for _ in range(a.jobs)]
	for t in threads:
		t.start()
	for t in threads:
		t.join()
	getattr(a, "report", report)(a)


def report(a):
	rows = [json.loads(x) for x in Path(a.out).read_text().splitlines()]
	total = sum(r["functions"] for r in rows)
	left = sum(len(r["left"]) for r in rows)
	full = sum(not r["left"] and r["functions"] > 0 for r in rows)
	print(f"{len(rows)} cards, {sum(r['duels'] for r in rows)} duels, {sum(r['time'] for r in rows):.0f} s of work; "
	      f"{total - left} of {total} functions ran ({100 * (total - left) / max(total, 1):.1f}%), {full} cards completely")
	kinds, where = Counter(), defaultdict(list)
	for r in rows:
		for e in r["errors"]:
			k = re.sub(r"\bc?\d{4,9}\b", "#", re.sub(r"0x[0-9a-f]+", "#", e))[:170]
			kinds[k] += 1
			where[k].append(r["code"])
	print(f"{sum(bool(r['errors']) for r in rows)} cards with errors")
	for k, n in kinds.most_common(a.lines):
		print(f"{n:5} {where[k][:5]} {k}")
	retries = sum((Counter(r["retries"]) for r in rows), Counter())
	print("invalid answers:", dict(retries))
	if a.unreached:
		for r in rows:
			if r["left"]:
				print(r["code"], *r["left"])


def show(a):
	cards = Cards()
	print(cards.name[a.card], "-", cards.text[a.card].replace("\r\n", " "))
	reached, missing, problems, retries, names = play(cards, a.card, a.variant, a.players, a.prompts)
	print("ran", [names[i][1:] for i in sorted(reached)])
	print("did not run", [n[1:] for i, n in enumerate(names) if i not in reached])
	print("missing", missing[:10], "\nproblems", problems, "\ninvalid", retries)


def main():
	if sys.argv[1:2] == ["work"]:
		return work(*map(int, sys.argv[2:5]))
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("command", choices=("run", "report", "show"))
	ap.add_argument("out")
	ap.add_argument("--cards")
	ap.add_argument("--sample", type=int)
	ap.add_argument("--players", type=int, default=4)
	ap.add_argument("--variants", type=int, default=8)
	ap.add_argument("--variant", type=int, default=0)
	ap.add_argument("--prompts", type=int, default=80)
	ap.add_argument("--time", type=float, default=1e9)
	ap.add_argument("--limit", type=float, default=90)
	ap.add_argument("--jobs", type=int, default=os.cpu_count())
	ap.add_argument("--lines", type=int, default=30)
	ap.add_argument("--unreached", action="store_true")
	a = ap.parse_args()
	if a.command == "run":
		run(a)
	elif a.command == "report":
		report(a)
	else:
		a.card = int(a.out)
		show(a)


if __name__ == "__main__":
	main()

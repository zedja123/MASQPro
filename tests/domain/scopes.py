#!/usr/bin/env python3
"""Testing ground, level 2: whom does each action of a card reach?

  scopes.py run OUT.jsonl [--cards 1,2|FILE] [--sample N] [--players 4] [--time SECONDS] [--jobs N]
  scopes.py report OUT.jsonl [--all]
  scopes.py show PASSCODE [--variant N]

card_text.py reads from the text whom an action should reach; this program plays the card on tables where
every opponent has the same cards and notes whom it reached. The two must agree:
  MANY   one opponent expected, several reached           FEW    all expected, only some reached
  WRONG  only the player's own cards expected             ACTOR  not the opponent who acted
  CHOICE the cards offered for a choice came from the wrong fields
  LATE   an opponent was only declared while the effect resolved, not when it was activated (right after "then")
  ASKED  an opponent had to be declared although the text mentions none
Actions the text reader does not understand are counted as not checked.
"""
import argparse
import json
import re
import struct
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ground  # noqa: E402
from card_text import actions, clauses  # noqa: E402

HAND, DECK, MZONE, SZONE, GRAVE, REMOVED, EXTRA = 2, 1, 4, 8, 16, 32, 64
PLACES = {HAND: "hand", MZONE: "mzone", SZONE: "szone", GRAVE: "grave", REMOVED: "removed", DECK: "deck", EXTRA: "extra"}
M = dict(MOVE=50, POS=53, CHAINING=70, CHAINED=71, SOLVING=72, SOLVED=73, CHAIN_END=74, TARGET=83, DRAW=90, DAMAGE=91, RECOVER=92,
         ATTACK=110, SUMMONING=60, SPSUMMONING=62, CONFIRM=31, ELIMINATED=213)
LATER = re.compile(r"(?:^|[:;.●])(?:(?!\bopponent)[^:;])*\bthen\b[^:;]*\bopponent", re.I)
PROCEDURES = range(26, 40)  # ways to Summon a card: they belong to its owner


def loc(raw, i):
	return raw[i], raw[i + 1], struct.unpack_from("<I", raw, i + 2)[0]


class Watch:
	"""Reads the messages of a duel and keeps what each chain link of the card did."""

	def __init__(self, duel, code):
		self.d, self.code = duel, code
		self.at = 0
		self.links, self.stack = [], {}
		self.now = None        # the link being activated or resolved
		self.solving = False
		self.attacker = self.summoner = None
		self.previous = {}
		self.same = {}
		self.problems = []
		self.out = set()
		self.known = {}

	def snapshot(self):
		"""Which places look the same for every opponent."""
		opponents = [s for s in self.d.seats[1:] if s not in self.out]
		self.living = opponents
		for loc_, name in PLACES.items():
			if name == "deck":  # (in another order, but every Deck has the same kinds of cards)
				self.same[loc_] = min((len(self.content(s, name)) for s in opponents), default=0) >= 8
				continue
			if name == "extra":
				continue
			seen = {self.content(s, name) for s in opponents}
			self.same[loc_] = len(seen) == 1

	def content(self, seat, name):
		raw = self.d.cards_raw(seat, name)
		if raw not in self.known:
			self.known[raw] = tuple(sorted((c[1], c[2]) for c in self.d.cards(seat, name)))
		return self.known[raw]

	def prompt(self, m):
		p = m.data.get("player")
		if p in self.out:
			self.problems.append(f"question {m.name} to a player who is out")
		if self.now is not None and m.name in ("SELECT_CARD", "SELECT_UNSELECT_CARD") and p == 0:
			cards = m.data.get("cards") or m.data.get("select") or []
			fields = [(c["con"], c["loc"]) for c in cards if c.get("loc") in (MZONE, SZONE, GRAVE, REMOVED)]
			if fields:
				self.now["choices"].append(sorted({c for c, _ in fields if c != 0}) + [any(c == 0 for c, _ in fields), sorted({l for _, l in fields})])
		if m.name == "SELECT_OPPONENT" and self.now is not None:
			self.now["asked"].append("late" if self.solving else "activation")

	def touch(self, action, seat, place=None):
		if self.now is not None:
			part = self.now["did" if self.solving else "cost"]
			part.setdefault(action, {}).setdefault(seat, set()).add(place)

	def read(self):
		msgs = self.d.messages
		while self.at < len(msgs):
			m = msgs[self.at]
			self.at += 1
			raw, t = m.raw, m.type
			if t == M["CHAINING"]:
				code, con = m.data["code"], raw[4]
				n = m.data["count"]
				self.stack[n] = con
				link = None
				if con == 0 and code == self.code:
					link = dict(actor=self.stack.get(n - 1) if n > 1 else None, attacker=self.attacker, summoner=self.summoner,
					            did={}, cost={}, choices=[], asked=[], same=dict(self.same), living=list(self.living), solved=False)
					self.links.append(link)
				self.stack[n, "link"] = link
				self.now, self.solving = link, False
			elif t == M["CHAINED"]:
				self.now = None
			elif t == M["SOLVING"]:
				self.now, self.solving = self.stack.get((raw[0], "link")), True
				if self.now is not None:
					self.now["living"] = [s for s in self.now["living"] if s not in self.out]
			elif t == M["SOLVED"]:
				if self.now is not None:
					self.now["solved"] = True
				self.now = None
			elif t == M["CHAIN_END"]:
				self.stack, self.now = {}, None
			elif t == M["ATTACK"]:
				self.attacker = raw[0]
			elif t in (M["SUMMONING"], M["SPSUMMONING"]):
				self.summoner = raw[4]
			elif t == M["ELIMINATED"]:
				self.out.add(raw[0])
			elif t == 40 and raw[0] in self.out:
				self.problems.append("a turn of a player who is out")
			elif t == M["MOVE"]:
				prev, cur, reason = m.data["prev"], m.data["cur"], m.data["reason"]
				if not prev["loc"] or prev["loc"] & 0x80:
					continue
				con, place = prev["con"], prev["loc"]
				if reason & 0x1:
					self.touch("destroy", con, place)
				elif cur["loc"] == REMOVED:
					self.touch("banish", con, place)
				elif cur["loc"] == HAND and not reason & 0x2000000:
					self.touch("hand", con, place)
				elif cur["loc"] in (DECK, EXTRA):
					self.touch("deck", con, place)
				elif cur["loc"] == GRAVE and reason & 0x42 and not reason & 0x8:
					self.touch("gy", con, place)
				elif cur["loc"] == MZONE and place not in (MZONE, SZONE):
					self.touch("summon", con, place)
				elif cur["loc"] == MZONE and place == MZONE and cur["con"] != con:
					self.touch("control", con, place)
			elif t == M["POS"]:
				self.touch("position", raw[4], raw[5])
			elif t == M["DRAW"]:
				self.touch("draw", raw[0])
			elif t == M["DAMAGE"]:
				self.touch("damage", raw[0])
			elif t == M["RECOVER"]:
				self.touch("recover", raw[0])
			elif t == M["TARGET"]:
				for i in range(struct.unpack_from("<I", raw)[0]):
					con, place, _ = loc(raw, 4 + 10 * i)
					self.touch("target", con, place)
			elif t == M["CONFIRM"]:
				for i in range(struct.unpack_from("<I", raw, 1)[0]):
					con, place = raw[5 + 10 * i + 4], raw[5 + 10 * i + 5]
					if place in (HAND, EXTRA):
						self.touch("look", con, place)

	def scan(self):
		self.d.lua(f"Ground.Scan({{{','.join(str(s) for s in self.d.seats if s not in self.out)}}})", "scan.lua")


PRONOUN = re.compile(r"\b(?:it|them|that|those|they|the (?:other|targeted|attacking|same|first|rest)|its|equipped)\b")


class Text:
	"""What the text allows for each action."""

	def __init__(self, text):
		self.text = text
		self.reach = defaultdict(set)
		for action, reach, clause in actions(text):
			self.reach[action].add(reach)
		low = text.lower()
		self.targets = set()
		for clause, _, _ in clauses(text):
			for m in re.finditer(r"\b(?:target|targets|targeting|choose|select)\b (.*)", clause, re.I):
				rest = m.group(1).lower()
				both = bool(re.search(r"\byou control\b|\byour (?!opponent)", rest)), bool(re.search(r"opponents?'?s?\b", rest))
				anywhere = bool(re.search(r"\b(?:on|from) the field\b|\b(?:either|any|both|each|all)\b", rest))
				self.targets.add("any" if anywhere or not any(both) else "one" if both[1] else "own")
		if re.search(r"equip (?:only )?(?:this card )?(?:only )?to|equipped monster", low):
			self.targets.add("any")
		self.wide = bool(re.search(r"\b(?:both|each|either|all) (?:players?|fields?|gys?|graveyards?|hands?|decks?)|any gy|on the field|any field|every|all other|players\b|neither|a player\b|any (?:monster|card|player|gy)|other monsters", low))
		self.opponent = "opponent" in low
		head = " ".join(re.findall(r"(?:When|If|Each time|During either player's turn, when)[^:.]*?(?=[:.,])", text))
		self.when = "actor" if re.search(r"opponent(?:'s [^:.]*)? (?:activates?|would activate)|opponent's [^.:]*(?:card|effect)[^.:]* is activated", head) else \
			"attacker" if re.search(r"opponent's monsters? declares? an attack", head) else \
			"summoner" if re.search(r"opponent (?:Normal |Special |Flip |Tribute |or |Set |would )*Summons?", head) else None
		self.heads = len(re.findall(r":", text))

	def allowed(self, action):
		"""The reaches that the text gives for an action; empty when it isn't clear."""
		found = set(self.reach.get(action, ()))
		if not found - {None} and not self.opponent and not self.wide and not re.search(r"\b(?:all|that|those|same)\b", self.text):
			return {"own"}
		if None in found:
			found.discard(None)
			found |= self.targets
			if not found or found == {"own"} and (self.opponent or self.wide):
				return set()
		return found


def judge(text, link):
	"""[(verdict, action, detail)] of one resolved chain link; verdict "ok" or one of the faults."""
	out = []
	living = link["living"]
	for part in ("did", "cost"):
		for action, seats in link[part].items():
			opponents = sorted(s for s in seats if s != 0)
			allowed = text.targets if action == "target" else text.allowed(action)
			if part == "cost" and action != "target":
				if opponents and action in text.reach and not text.opponent and not text.wide:
					out.append(("WRONG", "cost " + action, opponents))
				continue
			if not allowed:
				out.append(("-", action, ""))
				continue
			if action == "gy" and opponents and set(opponents) <= set(link["did"].get("destroy", ())):
				continue  # destroyed cards go there
			places = {p for s in opponents for p in seats[s] if p}
			even = all(link["same"].get(p, False) for p in places)
			detail = f"{opponents} of {living}, text says {sorted(allowed)}"
			if len(opponents) >= 2 and allowed <= {"own", "one"}:
				out.append(("MANY", action, detail))
			elif opponents and allowed == {"own"}:
				out.append(("WRONG", action, detail))
			elif allowed == {"all"} and 0 < len(opponents) < len(living) and even:
				out.append(("FEW", action, detail))
			elif allowed == {"all"} and not opponents and 0 in seats and action in ("damage", "recover", "draw"):
				out.append(("FEW", action, detail))
			elif opponents and text.when and allowed <= {"own", "one"} and text.heads <= 1 and link[text.when] not in (0, None) \
					and opponents != [link[text.when]]:
				out.append(("ACTOR", action, detail + f", {text.when} {link[text.when]}"))
			else:
				out.append(("ok", action, ""))
	# whom "your opponent" is, is declared on activation
	if link["asked"]:
		if not text.opponent and re.search(r"\b[Cc]hoose 1 player", text.text):
			pass
		elif not text.opponent:
			out.append(("ASKED", "opponent", f"{link['asked']}, the text mentions no opponent"))
		elif link["asked"][0] == "late":
			# (somebody who only makes a decision, as in Painful Choice, is chosen while resolving)
			# (nothing before "then" is about an opponent, or it happens in a later phase: chosen when that part applies)
			reached = any(s != 0 for seats in link["did"].values() for s in seats) and not LATER.search(text.text)
			out.append(("LATE" if reached else "-", "opponent", "declared while resolving" if reached else ""))
		else:
			out.append(("ok", "opponent", ""))
	# (cards of several opponents may be offered for "1 card your opponent controls": the choice says who it is)
	for *seats, mine, places in link["choices"]:
		if not text.targets and not any(text.reach.values()):
			continue
		if len(seats) == 1 and len(living) > 1 and not text.opponent and text.wide and all(link["same"].get(p, False) for p in places):
			out.append(("CHOICE", "choice", f"only cards of {seats} offered, text says the field"))
		elif seats:
			out.append(("ok", "choice", ""))
	return out


def reach_any(self):
	return any(r & {"any", "all"} for r in self.reach.values()) or "any" in self.targets


Text.reach_any = reach_any


def judge_scan(text, lines, seats, even):
	"""Lasting effects: continuous ones reach every opponent alike, those of a resolved effect follow the text."""
	out, groups, seen = [], defaultdict(set), set()
	for line in lines:
		_, n, code, kind, chain, *reach = line.split()
		if chain != "0":
			# a monster can go to another player afterwards
			if n in seen:
				continue
			seen.add(n)
		groups[(kind, int(code), int(chain)) if kind == "S" else (n, kind, int(code), int(chain))] |= {int(x) for x in reach}
	for key, reach in groups.items():
		*_, kind, code, chain = ("",) + key if len(key) == 3 else key
		opponents = sorted(reach - {0})
		if code in PROCEDURES:
			continue
		action = f"{'lasting' if chain else 'continuous'} {code}"
		if not opponents:
			continue
		if chain == 0:
			if "any" in text.targets or "one" in text.targets:
				out.append(("-", action, ""))
			elif len(opponents) < len(seats) - 1:
				out.append(("FEW" if even else "-", action, f"{opponents}"))
			else:
				out.append(("ok", action, ""))
		elif len(opponents) >= 2 and text.opponent and not text.wide:
			out.append(("MANY", action, f"{opponents}, the text names one opponent"))
		else:
			out.append(("ok", action, ""))
	return out


def play(cards, code, variant, players, prompts, wanted=(), quiet=True):
	d, names, rng = ground.table(cards, code, variant, players, wanted, mirror=True)
	policy = ground.make_policy(cards, code, rng, (0, .25, .12, .4)[variant % 4])
	w = Watch(d, code)
	w.living = list(d.seats[1:])
	known = [False]

	def watch(m):
		new = any(x.type not in ground.PROMPTS and x.type != 2 for x in d.messages[w.at:])
		w.read()
		w.prompt(m)
		if new:
			w.snapshot()
			for key, link in w.stack.items():
				if isinstance(key, tuple) and link and not link["solved"]:
					link["same"] = {k: v and link["same"].get(k, v) for k, v in w.same.items()}
		if m.player == 0 and m.name in ("SELECT_IDLECMD", "SELECT_BATTLECMD", "SELECT_CHAIN", "SELECT_EFFECTYN") and (new or known[0]):
			w.scan()
			known[0] = False
		elif new:
			known[0] = True
	errors = []
	try:
		ground.run_duel(d, policy, prompts, watch)
	except Exception as e:  # noqa: BLE001
		errors.append(f"{type(e).__name__}: {str(e)[:200]}")
	w.read()
	d.lua("Ground.Report()", "report.lua")
	missing = [tuple(map(int, x.split(","))) for line in d.script_log if line.startswith("MISSING") for x in line.split()[1:]]
	scans = [x for x in d.script_log if x.startswith("SCAN")]
	errors += ground.own_faults_removed(d.errors) + w.problems
	d.close()
	return w, scans, missing, errors


def check(cards, code, players, variants, prompts):
	text = Text(cards.text[code].replace("\r\n", "\n"))
	wanted, found, details, errors, links = [], Counter(), {}, set(), 0
	for v in variants:
		w, scans, missing, bad = play(cards, code, v, players, prompts, wanted)
		wanted = list(dict.fromkeys(missing + wanted))[:60]
		errors |= {e.replace("\n", " ")[:200] for e in bad}
		results = [r for x in w.links if x["solved"] for r in judge(text, x)]
		results += judge_scan(text, scans, w.d.seats, v % 4 == 0)
		links += sum(x["solved"] for x in w.links)
		for verdict, action, detail in results:
			if v >= ground.LOOSE and verdict not in ("ok", "-"):
				verdict = "loose-" + verdict  # conditions were skipped there: only a hint
			found[f"{verdict} {action}"] += 1
			if verdict not in ("ok", "-"):
				details.setdefault(f"{verdict} {action}", f"duel {v}: {detail}")
	# a continuous effect that reached every opponent at another time only lacked cards to reach
	for key in [k for k in details if k.startswith("FEW continuous")]:
		if found.get("ok " + key[4:]):
			found["- " + key[4:]] += found.pop(key)
			del details[key]
	return dict(code=code, links=links, found=found, details=details, errors=sorted(errors))


VARIANTS = (0, 1, 4, 3, 5)


def work(players, prompts):
	cards = ground.Cards()
	print("ready", flush=True)
	for line in sys.stdin:
		start = time.time()
		r = check(cards, int(line), players, VARIANTS, prompts)
		r["time"] = round(time.time() - start, 2)
		print("done", json.dumps(r), flush=True)


def report(a):
	rows = [json.loads(x) for x in Path(a.out).read_text().splitlines()]
	for r in rows:
		if "found" not in r:  # the worker ended: too slow, or a crash
			r.update(found={}, details={}, links=0, errors=list(r["errors"]))
	total, by = Counter(), defaultdict(list)
	for r in rows:
		for k, n in r["found"].items():
			total[k.split()[0]] += n
		for k, t in r["details"].items():
			ok = r["found"].get("ok " + k.split(" ", 1)[1], 0)
			by[k.split()[0]].append((r["code"], k, r["found"][k], ok, t))
	checked = sum(any(k.split()[0] != "-" for k in r["found"]) for r in rows)
	print(f"{len(rows)} cards, {sum(r['links'] for r in rows)} resolved effects, {checked} cards with something checked; {dict(total)}")
	print(f"{len({x[0] for k, v in by.items() for x in v if not k.startswith('loose')})} cards disagree, {sum(bool(r['errors']) for r in rows)} with errors")
	for kind, items in sorted(by.items()):
		print(kind, len(items))
		for code, k, n, ok, t in items if a.all else items[:a.lines]:
			print(f"   {code} {k} {n} times (right {ok}): {t}")
	for r in rows:
		for e in r["errors"][:1]:
			print("ERROR", r["code"], e)


def main():
	if sys.argv[1:2] == ["work"]:
		return work(int(sys.argv[2]), int(sys.argv[4]))
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("command", choices=("run", "report", "show"))
	ap.add_argument("out")
	ap.add_argument("--cards")
	ap.add_argument("--sample", type=int)
	ap.add_argument("--players", type=int, default=4)
	ap.add_argument("--prompts", type=int, default=70)
	ap.add_argument("--time", type=float, default=1e9)
	ap.add_argument("--limit", type=float, default=40)
	ap.add_argument("--jobs", type=int, default=4)
	ap.add_argument("--lines", type=int, default=25)
	ap.add_argument("--all", action="store_true")
	ap.add_argument("--faults", action="store_true", help="show: only the effects that disagree")
	a = ap.parse_args()
	a.variants, a.worker, a.report = 0, __file__, report
	if a.command == "run":
		ground.run(a)
	elif a.command == "report":
		report(a)
	else:
		cards, code = ground.Cards(), int(a.out)
		print(cards.name[code], "-", cards.text[code], "\n")
		text = Text(cards.text[code])
		print({k: v for k, v in text.reach.items()}, "targets", text.targets, "wide", text.wide, "when", text.when)
		wanted = []
		for v in VARIANTS:
			w, scans, missing, errors = play(cards, code, v, a.players, a.prompts, wanted)
			wanted = list(dict.fromkeys(missing + wanted))[:60]
			for x in w.links:
				if x["solved"] and (not a.faults or any(r[0].isupper() for r in judge(text, x))):
					print("duel", v, {k: x[k] for k in ("did", "cost", "choices", "asked", "living", "actor", "attacker", "summoner", "same")}, [r for r in judge(text, x)])
			print("duel", v, scans, judge_scan(text, scans, w.d.seats, v % 4 == 0), errors)


if __name__ == "__main__":
	main()

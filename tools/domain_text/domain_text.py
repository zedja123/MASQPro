#!/usr/bin/env python3
"""Card texts for Domain duels with 3 or 4 players.

Official texts say "your opponent", which is unclear with more than two players. This tool rewrites only
those words. rules.py writes them sentence by sentence and files each card under groups of similar effects.
edits.json corrects or replaces its text for cards that were read one by one.

Wording (approved 2026-12-23):
  on activation       "target an opponent" right before the colon, never with an added semicolon
  while resolving     "choose an opponent and ..."
  afterwards          "that opponent"
  nobody is chosen    "an opponent", "each opponent" or "your opponents"
  everyone            "all players" for "both players"; "each player" stays
  no one, anyone      "no player" for "neither player", "any player" for "either player"

edits.json: {passcode: {"name", "official": fingerprint of the official text, "edits": [[old, new], ...],
"note", "on"}}. With "on": "rules" the edits correct the text of rules.py instead of the official one. A text whose fingerprint changed is reported as outdated and keeps its official wording.

  python3 tools/domain_text/domain_text.py show  --cdb cards.cdb PASSCODE ...
  python3 tools/domain_text/domain_text.py check --cdb cards.cdb --cards LIST [--rules seat_rules.lua]
  python3 tools/domain_text/domain_text.py build --cdb cards.cdb --cards LIST --out domain-texts.cdb
  python3 tools/domain_text/domain_text.py build --cdb cards.cdb --cards all --out gframe/domain_texts_data.inl
  python3 tools/domain_text/domain_text.py groups --cdb cards.cdb [PASSCODE ...]

LIST is a file with one passcode per line, optionally followed by a comment, or "all": every card whose text
mentions other players.
"""
import argparse
import hashlib
import json
import lzma
import re
import sqlite3
import struct
import sys
from pathlib import Path

from rules import SENTENCE, NeedsReading, by_group, mask

HERE = Path(__file__).resolve().parent

# "your opponent" as printed, with nothing left of these in a finished text
LEFT = re.compile(r"\byour opponent\b(?!s)|\bboth players\b|\bneither player\b|\beither player\b", re.I)
PLAYERS = re.compile(r"opponent|both players|(?:n)?either player|each player|other player|each other|"
                     r"both (?:fields|GYs|sides|Grave)|either (?:field|GY|side|Grave)", re.I)


def fingerprint(text):
	return hashlib.sha256(text.encode()).hexdigest()[:16]


def apply_edits(text, edits):
	for old, new in edits:
		if text.count(old) != 1:
			raise ValueError(f"found {text.count(old)} times: {old!r}")
		text = text.replace(old, new)
	return text


class Texts:
	def __init__(self, cdb, edits=HERE / "edits.json"):
		db = sqlite3.connect(f"file:{cdb}?mode=ro", uri=True)
		self.cards = {i: (name, text, kind) for i, name, text, kind in
		              db.execute("select t.id, t.name, t.desc, d.type from texts t join datas d on d.id = t.id")}
		self.edits = {int(i): e for i, e in json.loads(Path(edits).read_text(encoding="utf-8")).items()}

	def new(self, passcode):
		"""(text, "edit"/"rule"/"outdated"/"needs reading: why")"""
		_, text, kind = self.cards[passcode]
		edit = self.edits.get(passcode)
		if edit and edit["official"] != fingerprint(text):
			return text, "outdated"
		if edit and edit.get("on") != "rules":
			return apply_edits(text, edit["edits"]), "edit"
		try:
			new = by_group(text, kind)[0]
		except NeedsReading as e:
			return text, f"needs reading: {e}"
		return (apply_edits(new, edit["edits"]), "edit") if edit else (new, "rule")

	def all(self):
		return [i for i, (_, text, _) in self.cards.items() if PLAYERS.search(mask(text)[0])]


# ---- checks ----
PLAYER_WORDS = re.compile(
	r"(?:,? ?you can)? ?(?:choose|target) an opponent(?: and)?|\((?:your choice, if more than 1)\)|"
	r"\b(?:the next|next|your|an|the|that|each|no|any|all|both|neither|either) (?:opponents?|players?)(?:'s?)?(?: next)?(?!\w)|"
	r"\byou can\b|[,.;:]", re.I)
FIELDS = re.compile(r"\b(?:any|all|either|both)(?: players?'s?)? (GY|Graveyard|field|side|hand|Deck)s?\b", re.I)
VERBS = re.compile(r"\b(\w+?)(?:(?<=sh)es|s)\b", re.I)  # "your opponents control"


def bare(text):
	"""The text without the words about players, to see that nothing else changed."""
	text = re.sub(r"(piercing battle damage|the difference as Battle Damage) to your opponent\b(?:'s Life Points)?", r"\1", mask(text)[0], flags=re.I)
	text = text.replace(" (or this turn, if it is an opponent's)", "")
	text = PLAYER_WORDS.sub(" ", FIELDS.sub(r"@ \1", text))
	return re.sub(r"\s+", " ", VERBS.sub(r"\1", text.replace(" have ", " has "))).strip().lower()


def problems(old, new):
	out = []
	masked = mask(new)[0]
	if LEFT.search(masked):
		out.append("left over: " + ", ".join(sorted({m[0] for m in LEFT.finditer(masked)})))
	if mask(old)[1] != mask(new)[1]:
		out.append("a card name changed")
	if bare(old) != bare(new):
		out.append("more than player words changed")
	if new.count(";") != old.count(";"):
		out.append("number of semicolons changed")
	seen = False
	for s in SENTENCE.split(masked):
		if not s or not s.strip():
			continue
		first = re.search(r"\bthat opponent\b", s, re.I)
		earlier = re.search(r"\b(?:an|each) opponent\b", s[:first.start()] if first else s, re.I)
		if first and not earlier and not seen:
			out.append("\"that opponent\" without an opponent before it: " + s.strip()[:60])
		seen = seen or bool(earlier)
	return out


def engine_differences(new, rule):
	"""Compares when the opponent is chosen with the rule of the engine, where it has one."""
	rule = re.sub(r'mixed="one",?', "", rule)  # one target on each side: the target fixes the opponent
	target, choose = "target an opponent" in new.lower(), "choose an opponent" in new.lower()
	fixed = "that opponent" in new.lower() or re.search(r"\b(?:when|if|each time) an opponent (?!controls|has)\w", new, re.I)
	out = []
	if "activation" in rule and not (target or fixed):
		out.append("the engine declares an opponent on activation, the text doesn't")
	if '"one"' in rule and not choose:
		out.append("the engine chooses while resolving, the text doesn't")
	if choose and '"one"' not in rule and '"chosen"' not in rule:
		out.append("the text chooses while resolving, the engine has no rule for it")
	return out


def client_fingerprint(text):
	"""64-bit FNV-1a, the same as in gframe/domain_texts.cpp"""
	value = 0xcbf29ce484222325
	for byte in text.encode():
		value = (value ^ byte) * 0x100000001b3 & 0xffffffffffffffff
	return value


def client_data(changed, cards):
	"""The texts as C++ source for the client; the format is described in gframe/domain_texts.cpp."""
	raw = b"".join(struct.pack("<IQI", i, client_fingerprint(cards[i][1]), len(new.encode())) + new.encode()
	               for i, new in sorted(changed.items()))
	data = bytearray(lzma.compress(raw, format=lzma.FORMAT_ALONE, preset=9))
	data[5:13] = struct.pack("<Q", len(raw))
	rows = "\n".join("\t" + "".join(f"{b}," for b in data[i:i + 32]) for i in range(0, len(data), 32))
	return ("// Written by tools/domain_text/domain_text.py build. Don't edit.\n"
	        # not constexpr: MSVC stops evaluating an array of this size
	        f"static constexpr size_t domain_texts_size = {len(raw)};\n"
	        f"static const unsigned char domain_texts_data[] = {{\n{rows}\n}};\n")


def read_list(path):
	return [int(line.split()[0]) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip() and line[0] != "#"]


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("command", choices=("show", "check", "build", "groups"))
	ap.add_argument("passcodes", nargs="*", type=int)
	ap.add_argument("--cdb", required=True)
	ap.add_argument("--cards")
	ap.add_argument("--rules")
	ap.add_argument("--out")
	a = ap.parse_args()
	texts = Texts(a.cdb)
	cards = a.passcodes or (texts.all() if a.cards in (None, "all") else read_list(a.cards))
	if a.command == "show":
		for i in cards:
			new, how = texts.new(i)
			print(f"== {i} {texts.cards[i][0]} ({how})\n{new}\n")
		return 0
	if a.command == "groups":
		found = {}
		for i in cards:
			for g in set(by_group(*texts.cards[i][1:])[1]) if texts.new(i)[1] == "rule" else ["read one by one"]:
				found.setdefault(g, []).append(i)
		for g, ids in sorted(found.items(), key=lambda x: -len(x[1])):
			print(f"{len(ids)} {g}: {' '.join(map(str, ids))}")
		return 0
	results = {i: texts.new(i) for i in cards}
	bad = 0
	for i, (new, how) in results.items():
		name, old, _ = texts.cards[i]
		found = problems(old, new) if how in ("rule", "edit") else [how]
		if a.command == "check":
			if a.rules:
				rule = re.search(rf"^R\[{i}\]=(.*)$", Path(a.rules).read_text(encoding="utf-8"), re.M)
				found += engine_differences(new, rule[1] if rule else "")
			for f in found:
				print(f"{i} {name} ({how}): {f}")
		bad += bool(found)
	changed = {i: new for i, (new, how) in results.items() if how in ("rule", "edit") and new != texts.cards[i][1]}
	print(f"{len(cards)} cards, {len(changed)} changed, {bad} with something to look at")
	if a.command == "build" and a.out.endswith(".inl"):
		Path(a.out).write_text(client_data(changed, texts.cards), encoding="utf-8", newline="\n")
	elif a.command == "build":
		Path(a.out).unlink(missing_ok=True)
		db = sqlite3.connect(a.out)
		db.execute("create table texts (id integer primary key, desc text not null, official text not null)")
		db.executemany("insert into texts values (?, ?, ?)",
		               [(i, new, fingerprint(texts.cards[i][1])) for i, new in sorted(changed.items())])
		db.commit()
	return 0


if __name__ == "__main__":
	sys.exit(main())

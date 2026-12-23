#!/usr/bin/env python3
"""Card texts for Domain duels with 3 or 4 players.

Official texts say "your opponent", which is unclear with more than two players. This tool rewrites only
those words. A text comes from edits.json if it was written by a person or by reading the card, and from the
rules below otherwise. The rules give up ("needs reading") when a sentence isn't one they know.

Wording (approved 2026-12-23):
  on activation       "target an opponent" right before the colon, never with an added semicolon
  while resolving     "choose an opponent and ..."
  afterwards          "that opponent"
  nobody is chosen    "an opponent", "each opponent" or "your opponents"
  everyone            "all players" for "both players"; "each player" stays
  no one, anyone      "no player" for "neither player", "any player" for "either player"

edits.json: {passcode: {"name", "official": fingerprint of the official text, "edits": [[old, new], ...],
"note"}}. A text whose fingerprint changed is reported as outdated and keeps its official wording.

  python3 tools/domain_text/domain_text.py show  --cdb cards.cdb PASSCODE ...
  python3 tools/domain_text/domain_text.py check --cdb cards.cdb --cards LIST [--rules seat_rules.lua]
  python3 tools/domain_text/domain_text.py build --cdb cards.cdb --cards LIST --out domain-texts.cdb

LIST is a file with one passcode per line, optionally followed by a comment.
"""
import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TYPE_SPELL, TYPE_TRAP, LASTING = 0x2, 0x4, 0x20000 | 0x40000 | 0x80000  # Continuous, Equip, Field


class NeedsReading(Exception):
	"""The rules can't write this text with certainty."""


OPP = re.compile(r"\b(?:your|an|the|that) opponents?\b", re.I)
YOURS = re.compile(r"\b(your|the) opponent\b(?!s)", re.I)
# "your opponent" as printed, with nothing left of these in a finished text
LEFT = re.compile(r"\byour opponent\b(?!s)|\bboth players\b|\bneither player\b|\beither player\b", re.I)
LOCK = re.compile(r"\byour opponent(?:'s [^,.;:]*?)? cannot\b|\bunaffected by (?:the )?(?:activated effects of )?your opponent's|"
                  r"\bcannot be [^,.;:]* by your opponent's", re.I)
DECIDES = re.compile(r"\byour opponent (?:randomly )?(?:chooses|picks|selects|adds)\b", re.I)
COMPARES = re.compile(r"\b(?:more|less|fewer|higher|lower|same number)\b[^.:;]*\bthan\b[^.:;]*opponent|"
                      r"opponent[^.:;]*\b(?:more|fewer|less|higher|lower)\b[^.:;]*\bthan you|difference|\bLP (?:is|are)\b", re.I)
LATER = re.compile(r"\b(?:End|Standby|Draw|Battle|Main) Phase\b|\bnext turn\b|\botherwise\b|\beach time\b", re.I)
LASTS = re.compile(r"until the end of your opponent's (?:next )?turn|your opponent's (?:next|\d\w\w)\b", re.I)
EVERY_FIELD = re.compile(r"\b(?:both|each|either) (?:fields?|GYs?|Graveyards?|sides?)\b|\beach other\b|\bthe other player\b|"
                         r"\bcolumn\b|\bplayer's\b(?! (?:turn|Main|Battle|End|Standby|Draw))", re.I)
# a state that several opponents can be in at once, or an event that can come from someone else
STANDING = re.compile(r"opponent (?:has|have|controls?)\b|opponent's (?:LP|hand|GY)\b|\bthis turn\b|"
                      r"\bby battle or\b|\bwhile your opponent\b", re.I)
SENTENCE = re.compile(r"(?<=[.])(\s+)(?=[A-Z(●\x01])|(\r?\n)")


def mask(text):
	"""Card names in quotes are never changed."""
	names = []

	def keep(m):
		names.append(m[0])
		return f"\x01{len(names) - 1}\x02"
	return re.sub(r'"[^"\n]*"', keep, text), names


def unmask(text, names):
	return re.sub(r"\x01(\d+)\x02", lambda m: names[int(m[1])], text)


def like(m, new):
	return new[0].upper() + new[1:] if m[0][0].isupper() else new


def named(text, first="that opponent"):
	"""The first "your opponent" becomes `first`, the others "that opponent"."""
	words = [first]
	return YOURS.sub(lambda m: like(m, words.pop() if words else "that opponent"), text)


def lower_start(text):
	return text[0].lower() + text[1:]


def on_activation(head, body):
	"""Raigeki: the opponent is targeted on activation, right before the colon."""
	body = named(body)
	optional = re.match(r"\s*You can (?!activate this effect)", body)
	if optional:
		body = body[optional.end():]
	body = body.strip()
	body = body[0].upper() + body[1:]
	if head is None or head.strip() == "FLIP" or head.strip().endswith("●"):
		start = "" if head is None else head + ": "
		return start + ("You can target" if optional else "Target") + " an opponent: " + body
	if re.search(r"\byou can$", head):
		return head + " target an opponent: " + body
	return head + (", you can" if optional else ",") + " target an opponent: " + body


def resolving(head, body, was_named, targets_first=True):
	"""The part after the colon, or a whole sentence without one."""
	start = "" if head is None else head + ":"
	if not YOURS.search(body):
		return start + body
	if was_named:
		return start + named(body)
	first = YOURS.search(body).start()
	before = body[:first]
	if re.search(r"\btarget(?:ing)?\b[^;]*$", before, re.I) and ";" in body[first:]:
		return start + named(body, "an opponent")
	if COMPARES.search(body) or LATER.search(body) or LASTS.search(body):
		raise NeedsReading("comparison, later phase or duration")
	if DECIDES.search(body) and DECIDES.search(body).start() == first:
		return start + named(body, "an opponent")
	then = re.search(r"\bthen,?( you can)? (?!if\b)(?=[^,;]*$)", before)
	if re.search(r"\bthen\b", before):
		if not then:
			raise NeedsReading("after \"then\"")
		return start + body[:then.end()] + "choose an opponent and " + named(body[then.end():])
	return on_activation(head, body)


def sentence(s, card):
	if not s.startswith("●"):
		card["named"] = False  # bullets go on with the opponent of the sentence before them, other effects don't
	s = re.sub(r"\bneither player\b", lambda m: like(m, "no player"), s, flags=re.I)
	s = re.sub(r"\beither player\b", lambda m: like(m, "any player"), s, flags=re.I)
	if EVERY_FIELD.search(s):
		raise NeedsReading("several fields or players")
	s = re.sub(r"\bboth players\b", lambda m: like(m, "all players"), s, flags=re.I)
	# newer cards say only "inflict piercing battle damage"
	s = re.sub(r"(piercing battle damage) to your opponent\b", r"\1", s, flags=re.I)
	if not OPP.search(s):
		return s
	if not re.search(r":\s+[A-Z]", s) and LOCK.search(s) and not LATER.search(s):
		s = re.sub(r"\byour opponent's\b", lambda m: like(m, "your opponents'"), s, flags=re.I)
		return YOURS.sub(lambda m: like(m, "your opponents"), s)
	# "● Warrior: Once per turn, if ...: You can ...": the last colon starts the effect
	colon = [m.start() for m in re.finditer(r":(?=\s+[A-Z])", s)]
	head, body = (s[:colon[-1]], s[colon[-1] + 1:]) if colon else (None, s)
	if head is not None:
		if COMPARES.search(head) or LASTS.search(head):
			raise NeedsReading("comparison in a condition")
		involved = bool(OPP.search(head))
		if involved and YOURS.search(body) and STANDING.search(head):
			raise NeedsReading("condition that several opponents can meet")
		if involved and LASTS.search(body):
			raise NeedsReading("duration")
		head = YOURS.sub(lambda m: like(m, "an opponent"), head)
		out = resolving(head, body, involved)
		card["named"] = bool(OPP.search(out))
		return out
	if not YOURS.search(s):
		return s
	if re.match(r"(?:You can )?(?:only )?activate (?:this card )?only\b|You can only activate\b", s, re.I):
		raise NeedsReading("condition of an old text")
	if s.startswith("●") and not re.search(r"\btarget\b[^;]*;", s, re.I):
		if not card["named"]:
			raise NeedsReading("bullet without an opponent before it")
		return named(s)
	# a sentence without a colon: an old text, a summoning condition, a continuous effect or a whole Spell
	if re.search(r"\btarget\b[^;]*\byour opponent\b[^;]*;", s, re.I):
		card["named"] = True
		return resolving(None, s, False)
	if re.match(r"If your opponent controls [^,]*, you can (?:Special|Normal) Summon this card\b", s) and len(YOURS.findall(s)) == 1:
		return named(s, "an opponent")
	if card["type"] & (TYPE_SPELL | TYPE_TRAP) and not card["type"] & LASTING and card["first"]:
		card["named"] = True
		return resolving(None, s, False)
	raise NeedsReading("no colon")


def by_rule(text, kind):
	masked, names = mask(text)
	parts = [p for p in SENTENCE.split(masked) if p]
	card = {"type": kind, "named": False, "first": True}
	out = []
	for p in parts:
		if p.strip():
			out.append(sentence(p, card))
			card["first"] = False
		else:
			out.append(p)
	return unmask("".join(out), names)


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
		if edit:
			if edit["official"] != fingerprint(text):
				return text, "outdated"
			return apply_edits(text, edit["edits"]), "edit"
		try:
			return by_rule(text, kind), "rule"
		except NeedsReading as e:
			return text, f"needs reading: {e}"


# ---- checks ----
PLAYER_WORDS = re.compile(
	r"(?:,? ?you can)? ?(?:choose|target) an opponent(?: and)?|\((?:your choice, if more than 1)\)|"
	r"\b(?:the next|your|an|the|that|each|no|any|all|both|neither|either) (?:opponents?|players?)(?:'s?)?(?!\w)|"
	r"\byou can\b|[,:]", re.I)
VERBS = re.compile(r"\b(control|take|pay)s\b", re.I)  # "your opponents control"


def bare(text):
	"""The text without the words about players, to see that nothing else changed."""
	text = re.sub(r"(piercing battle damage) to your opponent\b", r"\1", mask(text)[0], flags=re.I)
	text = VERBS.sub(r"\1", PLAYER_WORDS.sub(" ", text))
	return re.sub(r"\s+", " ", text).strip().lower()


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


def read_list(path):
	return [int(line.split()[0]) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip() and line[0] != "#"]


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("command", choices=("show", "check", "build"))
	ap.add_argument("passcodes", nargs="*", type=int)
	ap.add_argument("--cdb", required=True)
	ap.add_argument("--cards")
	ap.add_argument("--rules")
	ap.add_argument("--out")
	a = ap.parse_args()
	texts = Texts(a.cdb)
	cards = a.passcodes or read_list(a.cards)
	if a.command == "show":
		for i in cards:
			new, how = texts.new(i)
			print(f"== {i} {texts.cards[i][0]} ({how})\n{new}\n")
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
	if a.command == "build":
		Path(a.out).unlink(missing_ok=True)
		db = sqlite3.connect(a.out)
		db.execute("create table texts (id integer primary key, desc text not null, official text not null)")
		db.executemany("insert into texts values (?, ?, ?)",
		               [(i, new, fingerprint(texts.cards[i][1])) for i, new in sorted(changed.items())])
		db.commit()
	return 0


if __name__ == "__main__":
	sys.exit(main())

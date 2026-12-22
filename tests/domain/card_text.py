"""What a card text says about whom each of its actions reaches. Reads the text only, never the script.

actions(text) gives [(action, reach, sentence)]. `action` is what a duel can show: destroy, banish, hand,
deck, gy, summon, control, position, damage, recover, draw, look, limit (what players or cards can't do),
stat (ATK/DEF/Level and so on). `reach` is one of
  own    only the player's own cards or the player
  one    one opponent ("your opponent" in an effect that resolves)
  all    every opponent, or every player ("all monsters on the field", "each player")
  any    cards that the player picks from the whole field or all GYs
  None   the sentence doesn't say it in a way this file understands
"""
import re

VERBS = [
	("destroy", r"\bdestroy(?:s|ing)?\b(?! by)"),
	("banish", r"\bbanish(?:es)?\b"),
	("hand", r"\b(?:return|add)s?\b(?=[^.;:]*\bhands?\b)"),
	("deck", r"\b(?:shuffle|return|place)s?\b(?=[^.;:]*\bDecks?\b)"),
	("gy", r"\b(?:send|sends|discard|discards|Tribute|Tributes)\b"),
	("control", r"\b(?:take|gain|switch)s? control\b"),
	("position", r"\bchange\b(?=[^.;:]*(?:Position|face-))"),
	("damage", r"\binflicts?\b(?=[^.;:]*damage)|\btakes?\b(?=[^.;:]*damage)"),
	("recover", r"\bgains?\b(?=[^.;:]*\bLP\b)"),
	("draw", r"\bdraws?\b"),
	("summon", r"\bSpecial Summons?\b"),
	("look", r"\b(?:look at|reveals?)\b"),
	("stat", r"\b(?:gains?|loses?|becomes?)\b(?=[^.;:]*(?:ATK|DEF|Level|Rank))"),
	("limit", r"\b(?:cannot|can only)\b"),
]
PLACE = r"(?:field|GY|GYs|hand|hands|Deck|Decks|Graveyard|banishment)"
ALL_WORD = r"\b(?:all|every|each|as many)\b"
REFERENCE = r"\b(?:it|its|them|that|those|they|the same|this card|the (?:other|destroyed|banished|targeted|equipped|attacking|attacked|summoned))\b"


def clauses(text):
	"""[(clause, condition before it)]: the text cut at . ; : and "then"."""
	text = re.sub(r'"[^"]*"', '"X"', text.replace("\r\n", " \n "))
	text = re.sub(r"\([^()]*\)", " ", text)
	out = []
	for sentence in re.split(r"(?<=[a-z\")A-Z0-9])\.(?=\s|$)|\n|●", text):
		head = ""
		if ":" in sentence:
			head, sentence = sentence.split(":", 1)
		first = True
		for part in re.split(r";|, (?:and )?then,? |, also,? |, and if you do,? ", sentence):
			out.append((part.strip(), head if first or head else "", sentence.strip()))
			first = False
	return [c for c in out if c[0]]


def reach_of(action, subject, rest, clause):
	"""subject: the words before the verb, rest: the words after it."""
	who = subject.lower()
	everybody = re.search(r"\b(?:both players|each player|all players|either player|neither player)\b", who)
	opponent = re.search(r"\b(?:your opponent|opponents)\b(?!')[^,]*$", who)
	r = rest.split(" equal to ")[0].split(" for each ")[0].split(" for every ")[0]
	r = re.split(r"\b(?:until|during|when|if|except|by the|whose|with)\b", r)[0] if action in ("stat", "limit") else r
	if action == "summon":
		r = re.sub(r"\b(?:to|on) (?:your|the|either|any|their) (?:side of the )?field\b", "", r)
	low = r.lower()
	if everybody:
		return "all" if "either" not in everybody.group() else None
	if action in ("damage", "recover", "draw"):
		if re.search(r"\b(?:both|each|all) players?\b", low):
			return "all"
		if re.search(r"\b(?:to|for) your opponent\b", low) or opponent:
			return "one"
		if re.match(r"\s*you\s*$|.*\byou (?:immediately |then )?$", who):
			return "own"
		if action != "damage" and not re.search(REFERENCE + r"|opponent|player", who):
			return "own"
		return None
	sides = [bool(re.search(p, low)) for p in (
		rf"\byou control\b|\byour (?!opponent)[^,]*?\b{PLACE}\b|\bcontrols? by you",
		rf"opponents? controls?|opponent currently controls|opponent's (?:side|{PLACE})|opponent's (?:[\w/-]+ ){{0,4}}(?:monsters?|cards?|spells?|traps?)\b|\btheir {PLACE}",
		rf"\b(?:on|from) the field\b|\b(?:either|any|both|each|all) (?:player's )?{PLACE}\b|either player")]
	if sides[2] and not sides[1] and not sides[0]:
		if re.search(ALL_WORD + r"(?! (?:to|up to))[^,]*?\b(?:on|from) the field", low) or re.search(rf"\b(?:both|each|all) (?:player's )?{PLACE}\b", low):
			return "all"
		return "any"
	if not any(sides) and not opponent and re.match(r"\s*(?:this card|\d+ |all |up to |the top |that many |any number )", low) and re.search(rf"^\s*this card\b|\byour? ?{PLACE}", low, re.I):
		return "own"
	if action == "destroy" and not any(sides) and not opponent and re.match(r"\s*(?:all|every)\b", low) and not re.search(r"\byou\b|\b(?:them|those|these)\b", low):
		return "all"
	if sum(sides) != 1:
		if sides == [True, True, False]:
			return "one"
		return None
	if sides[1]:
		return "one"
	if opponent:
		return "one"
	return "own"


def actions(text):
	out = []
	for clause, head, sentence in clauses(text):
		for action, pattern in VERBS:
			for m in re.finditer(pattern, clause, re.I):
				subject, rest = clause[:m.start()], clause[m.end():]
				# up to the next action of the clause
				cut = re.search(r", (?:and |or )?(?=(?:destroy|banish|send|discard|inflict|draw|Special Summon|add|return|shuffle|gain|your)\b)", rest)
				rest = rest[:cut.start()] if cut else rest
				subject = re.split(r", ", subject)[-1]
				out.append((action, reach_of(action, subject, rest, clause), clause))
	return out


def continuous(text):
	return [a for a in actions(text) if a[0] in ("stat", "limit")]


if __name__ == "__main__":
	import os
	import sqlite3
	import sys
	from collections import Counter
	con = sqlite3.connect(os.environ["EDOPRO_CDB"] + "/cards.cdb")
	if len(sys.argv) > 1:
		for code in sys.argv[1:]:
			text = con.execute("select desc from texts where id=?", (code,)).fetchone()[0]
			print(text, *actions(text), sep="\n   ")
	else:
		count = Counter()
		sample = {}
		import random
		random.seed(4)
		rows = con.execute("select desc from texts join datas using(id) where alias=0 and (type&0x4020=0x20 or type&6)").fetchall()
		random.shuffle(rows)
		for (text,) in rows:
			for a, r, c in actions(text):
				count[a, r] += 1
				sample.setdefault((a, r), [])
				if len(sample[a, r]) < 4:
					sample[a, r].append(c[:150])
		for k, n in sorted(count.items(), key=lambda x: (x[0][0], -x[1])):
			print(n, *k)
			for s in sample[k]:
				print("      ", s)

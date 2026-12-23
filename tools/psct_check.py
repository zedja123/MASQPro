#!/usr/bin/env python3
"""Compares the scripts of cards with the rules of Problem-Solving Card Text (PSCT).

The rules are those of chapter 02 of the scripting handbook (CardScripts, docs/02-psct-to-lua.md). Each
activated effect of the text (a sentence with ":" or ";") is paired with one of the script, and compared:

  kind      "(Quick Effect)", "If/When ...:", or an effect of the Main Phase
  chain     a text with ":" or ";" starts a Chain, a text without them doesn't (number of effects)
  optional  "You can" against a mandatory effect
  timing    "If ...: You can" can't miss the timing, "When ...: You can" can (EFFECT_FLAG_DELAY)
  cost      what stands before the ";" and isn't a target is a cost, nothing after it is
  target    "target" before the ";" against EFFECT_FLAG_CARD_TARGET
  then      ", then" separates the parts (Duel.BreakEffect); "also", "and if you do" and "and" don't
  that      "that target" is checked again when it resolves, "it" only has to be still there
  both      "both"/"all" of the targets: nothing happens unless all of them still qualify
  limit     "once per turn" of one copy, of the name, for each effect, or for the activation
  summon    "Must be Special Summoned ...", "Must first be ..." and "Cannot be Special Summoned"

A finding is a difference to look at, not an error: some official scripts differ from the articles on
purpose. Cards whose effects can't be paired with certainty are counted as not compared, never as passed.

  python3 tools/psct_check.py --scripts DIR --cdb FILE [--cdb FILE] [--out FILE.jsonl] [--show PASSCODE]
"""
import argparse
import itertools
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from seat_rules import Card  # noqa: E402

TYPE_MONSTER, TYPE_SPELL, TYPE_TRAP, TYPE_NORMAL, TYPE_PENDULUM = 0x1, 0x2, 0x4, 0x10, 0x1000000
TYPE_QUICK_PLAY = 0x10000
TYPE_CONTINUOUS_CARD = 0x20000 | 0x40000 | 0x80000  # Continuous, Equip, Field
# what an effect does: (words of the text, functions or categories of the script)
DOES = [
	(r"\bdraws?\b", r"Duel\.Draw\(|CATEGORY_DRAW"),
	(r"\bdestroy", r"Duel\.Destroy\(|CATEGORY_DESTROY"),
	(r"\bbanish", r"Duel\.Remove\(|CATEGORY_REMOVE|SelfBanish"),
	(r"\bSpecial Summon\b", r"SpecialSummon|SPECIAL_SUMMON|SummonEff"),
	(r"\bnegate\b", r"Negate|CATEGORY_DISABLE|EFFECT_DISABLE"),
	(r"\badd\b|\bto the hand\b", r"SendtoHand|CATEGORY_TOHAND"),
	(r"\bsend\b|\bdiscard", r"SendtoGrave|TOGRAVE|Discard|HANDES"),
	(r"\bdamage\b", r"Duel\.Damage|CATEGORY_DAMAGE"),
	(r"\bATK\b|\bDEF\b", r"ATTACK|DEFENSE|UpdateAttack"),
	(r"\bequip\b", r"Duel\.Equip|CATEGORY_EQUIP"),
	(r"\bcontrol of\b", r"GetControl|SwapControl"),
	(r"\bgains? \d* ?(?:LP|Life)", r"Duel\.Recover"),
	(r"\bDefense Position\b|\bAttack Position\b|\bbattle position\b", r"ChangePosition|POS_"),
	(r"\bshuffle\b|\binto the Deck\b|\bbottom of the Deck\b", r"SendtoDeck|TODECK|ShuffleDeck"),
	(r"\bTribute\b", r"Release|SelfTribute"),
	(r"\bSet\b", r"SSet|CATEGORY_SET|MSet"),
	(r"\bCounters?\b", r"Counter"),
	(r"\bNormal Summon\b", r"Duel\.Summon\(|SUMMON_SUCCESS"),
	(r"\bsent to the (?:GY|Graveyard)\b", r"EVENT_TO_GRAVE|EVENT_BE_MATERIAL"),
	(r"\bEnd Phase\b", r"PHASE_END"),
	(r"\bStandby Phase\b", r"PHASE_STANDBY"),
	(r"\bBattle Phase\b", r"BATTLE"),
	(r"\bdestroyed by battle\b", r"EVENT_BATTLE_DESTROY|REASON_BATTLE|EVENT_DESTROYED|EVENT_TO_GRAVE"),
	(r"\bin (?:the|your) GY\b|\bfrom (?:the|your) GY\b", r"LOCATION_GRAVE"),
	(r"\bfrom your hand\b|\bin your hand\b|\bdiscard this\b", r"LOCATION_HAND|Discard"),
	(r"\bfrom your Deck\b", r"LOCATION_DECK"),
	(r"\bactivates? a\b|\bis activated\b", r"EVENT_CHAINING|EVENT_BECOME_TARGET"),
	(r"\battack", r"ATTACK|BATTLE"),
]


# ---------------------------------------------------------------- the text
class Text:
	"""One activated effect of a card text."""

	def __init__(self, sentence, after=""):
		self.sentence, self.after = sentence, after
		self.next = ""  # another sentence about what it does: "Destroy it. If it was a monster, inflict ..."
		colon = re.search(r":\s", sentence)
		self.condition = sentence[:colon.start()] if colon else ""
		rest = sentence[colon.end():] if colon else sentence
		parts = rest.split(";")
		self.activation = ";".join(parts[:-1])
		self.resolution = parts[-1]
		cond = self.condition
		self.quick = "Quick Effect" in cond or bool(re.search(r"\bduring either player's\b", cond, re.I))
		words = re.sub(r"^(?:\W|FLIP$|Once per turn,?|Once per Chain,?)+", "", cond).strip()
		self.flip = cond.strip().upper().startswith("FLIP")
		first = re.search(r"\b(If|When|Each time|During|At the (?:start|end|beginning))\b", words)
		self.opens = first.group(1) if first else ""
		self.can = bool(re.search(r"\byou can\b", rest, re.I) or re.search(r"\byou can(?: \([^)]*\))?\W*$", cond, re.I))
		# "You can X; Y, and you can Z": only what comes first is about activating it
		self.may = bool(re.match(r"\s*(?:\([^)]*\)\s*)?you can\b|[^;,.]*?\byou can\b", rest, re.I)) or bool(re.search(r"\byou can(?: \([^)]*\))?\W*$", cond, re.I))

	def cost(self):
		"""The part before ';' without the choice of targets."""
		part = re.sub(r"\([^)]*\)", "", self.activation)
		pieces = re.split(r",? (?:then|and|to)\b(?= (?:target|declare))|; ", part)
		return " ".join(p for p in pieces if (re.search(r"\bby\b", p) or not re.match(r"\s*(?:you can )?(?:also )?(?:target|declare|activate|choose|select|except)\b", p, re.I) or re.search(r"\bsend\b", p))).strip()


def clean(text):
	text = text.replace("\r", "").replace("’", "'")
	text = re.sub(r"\n?\* ?The above text is unofficial.*", "", text, flags=re.S)
	return re.sub(r"\"[^\"\n]*\"", lambda m: '"' + re.sub(r"[.:;●]", " ", m.group()[1:-1]) + '"', text)


def blocks(text):
	"""[(is it the Pendulum Effect, text)]"""
	m = re.search(r"\[ ?Pendulum Effect ?\](.*?)(?:-{5,}|\[ ?(?:Monster Effect|Flavor Text) ?\])(.*)", text, re.S)
	return [(True, m.group(1)), (False, m.group(2))] if m else [(False, text)]


def sentences(text):
	text = re.sub(r"\b(min|max|No)\.(?= )", r"\1", text)
	return [s.strip() for s in re.split(r"(?<=[.!?])\s+|(?<=\.\))\s*|\n|●", text) if s.strip(" .\n")]


def text_effects(text, kind):
	"""Activated effects of a text, or None when it is written in a way that isn't read here."""
	text = clean(text)
	if re.search(r"\b1 of (?:these|the following) effects|\bthese effects\b.*●|\bfollowing effects?\b(?! of)[^.]*[;:]\s*\n?●|\bbased on\b.*●|\beffects? based on\b|●[^:;]*:", text, re.S) and "●" in text \
			and not re.search(r"use (?:only )?(?:each|1) of the following effects of", text):
		return None
	out = []
	for _, block in blocks(text):
		for s in sentences(block):
			bare = re.sub(r"\([^)]*\)", "", s)
			if re.match(r"\W*\d*\+? ?[^.;:]*(?:monsters?|Tuners?)\W*$", bare) and ";" not in bare:
				continue
			if re.search(r":\s|;", bare):
				out.append(Text(s))
			elif out and re.match(r"(?:\(?This|\(?These|Those|If (?:this|you) )", s):
				out[-1].after += " " + s
			if out and not re.search(r":\s|;", bare) and not re.match(r"\W*(?:You can only|Cannot|Must|This card is|\(?This card's)", s):
				out[-1].next += " " + s
	is_card = kind & (TYPE_SPELL | TYPE_TRAP) and not kind & TYPE_CONTINUOUS_CARD
	if is_card:
		whole = sentences(blocks(text)[-1][1])
		if whole and not re.search(r":\s|;", re.sub(r"\([^)]*\)", "", whole[0])) and not re.search(r"\bcannot activate\b|\bactivate this card\b|\bonly activate\b|\bIf you control\b.*\bcan activate\b", whole[0], re.I):
			out.insert(0, Text(whole[0]))
	return out


# ---------------------------------------------------------------- the script
SET = re.compile(r"(\w+):Set(\w+)\((.*)\)\s*;?\s*$")
ACTIVATED = re.compile(r"EFFECT_TYPE_(ACTIVATE|IGNITION|TRIGGER_O|TRIGGER_F|QUICK_O|QUICK_F|FLIP)\b")
HELPERS = re.compile(r"\b(?:Fusion\.(?:CreateSummonEff|RegisterSummonEff)|Ritual\.(?:Create|Add)\w*Proc\w*|aux\.CreateUrsarctic\w*|Spirit\.|aux\.Add\w*Union\w*|aux\.AddUnionProcedure|"
                     r"aux\.AddEquipProcedure|aux\.AddPersistentProcedure|aux\.AddWitchcrafter|aux\.AddLabrynth|aux\.AddLavaCheck|Gemini|aux\.CreateWitchcrafter\w*|aux\.\w*Effect\w*\(c)")


class Script(Card):
	def __init__(self, code, source, text):
		super().__init__(code, source, text)
		self.own = [e for e in self.initial() if ACTIVATED.search(e.get("Type", ""))]
		self.helper = HELPERS.search(self.functions.get("initial_effect", "") or self.source)

	def initial(self):
		"""Effects registered by s.initial_effect, one for each thing the card does (clones only add events)."""
		out, cur = [], {}
		for line in self.functions.get("initial_effect", "").split("\n"):
			if m := re.search(r"local\s+(\w+)\s*=\s*(\w+):Clone\(\)", line):
				cur[m.group(1)] = dict(cur.get(m.group(2), {}), clone=True)
				out.append(cur[m.group(1)])
			elif m := re.search(r"local\s+(\w+)\s*=\s*Effect\.CreateEffect", line):
				cur[m.group(1)] = {}
				out.append(cur[m.group(1)])
			elif (m := SET.search(line)) and m.group(1) in cur:
				cur[m.group(1)][m.group(2)] = m.group(3)
		seen, res = {}, []
		for e in out:
			if "EFFECT_TYPE_ACTIVATE" in e.get("Type", "") and "Operation" not in e and "Target" not in e:
				continue
			key = (e.get("Operation"), e.get("Target"), e.get("Cost"))
			if e.get("clone") and key in seen:
				seen[key].setdefault("events", []).append(e.get("Code", ""))
				seen[key].setdefault("types", []).append(e.get("Type", ""))
				continue
			seen[key] = e
			res.append(e)
		return res

	def code_of(self, e):
		return " ".join(str(v) for v in e.values()) + "".join(self.of(e, p) for p in ("Condition", "Cost", "Target", "Operation"))


def script_kind(e):
	t = " ".join([e.get("Type", "")] + e.get("types", []))
	if "FLIP" in t:
		return "flip"
	for name in ("ACTIVATE", "TRIGGER", "QUICK", "IGNITION"):
		if name in t:
			return name.lower()
	return "?"


# something that happens, against a state of things ("If you control ...", "If your LP are lower ...")
HAPPENS = re.compile(r"\b(?:is|are|was|were|would be|being|becomes?) (?:\w+ ){0,3}?(?:Summoned|Set|excavated|destroyed|sent|banished|added|returned|flipped|Tributed|targeted|discarded|drawn|removed|placed|activated|"
                     r"detached|equipped|inflicted|negated|shuffled|revealed|attacked|changed|selected|used|paid|resolved|moved|turned)\b|"
                     r"\b(?:leaves?|left|equips?|declares?|battles?|battled|attacks?|attacked|activates?|inflicts?|draws?|Summons?|Sets?|adds?|sends?|takes?|gains?|loses?|destroys?|Tributes?|banish(?:es)?|resolves?|"
                     r"changes?|moves?|discards?|uses?|returns?|pays?|toss(?:es)?|rolls?|detach(?:es)?|switch(?:es)?|flips?)\b")
PHASE = re.compile(r"\b(?:Draw|Standby|End|Battle) Phases?\b|\bat the (?:start|end|beginning) of\b|\bend of the (?:Damage Step|turn)\b", re.I)


STATE = re.compile(r"^\W*(?:Once per turn, )?(?:during your Main Phase, )?If (?:(?:you|your opponent) (?:controls?|have|has)\b(?!.*\bwhile\b)|this card (?:is in|is currently|was)\b|the total\b|exactly\b)|"
                   r"\b(?:Summoned|activated|flipped)[^,]*\bthis turn\b(?!.*\battack\b)|^[^,]*, except the turn it was\b", re.I)


def text_kind(t, kind):
	if t.flip:
		return "flip"
	if t.quick:
		return "quick"
	cond = re.sub(r"\([^)]*\)", "", re.sub(r'"[^"]*"', "X", t.condition))
	# a state of things, although something happened to bring it about
	phase = PHASE.search(cond) and not re.search(r"\bMain Phase\b", cond)
	if not phase and STATE.search(cond):
		return "ignition"
	if re.search(r"\bthis way\b|^\W*(?:If|When) (?:you|they) do\W*$", cond):
		return "trigger"
	main = re.search(r"^\W*(?:Once per turn, )?(?:During|In) (?:your|either player's|the) (?:Main Phase|turn)", cond)
	if re.search(r"\b(?:If|When|Each time|After|Before)\b", cond, re.I) and HAPPENS.search(cond) and not (main and re.search(r"\bthis turn\b|\bis (?:a|treated)\b", cond)):
		return "trigger"
	if phase:
		return "trigger"
	return "ignition"


def likeness(t, e, script, kind):
	code = script.code_of(e)
	words = t.sentence
	score = 0.0
	for said, done in DOES:
		a, b = bool(re.search(said, words)), bool(re.search(done, code))
		score += (1 if a and b else -0.6 if a != b else 0)
	tk, sk = text_kind(t, kind), script_kind(e)
	score += 2 if tk == sk or (sk == "activate" and kind & (TYPE_SPELL | TYPE_TRAP)) else -1
	for event, phrase in (("EVENT_SPSUMMON_SUCCESS", r"Special Summoned"), ("EVENT_SUMMON_SUCCESS", r"Normal\b.*Summoned|Summoned"), ("EVENT_LEAVE_FIELD", r"leaves the field"),
	                      ("EVENT_BE_MATERIAL", r"material"), ("EVENT_REMOVE", r"banished"), ("EVENT_CHAINING", r"activat"), ("EVENT_BATTLE_DAMAGE", r"battle damage"), ("EVENT_ATTACK_ANNOUNCE", r"attack")):
		if event in " ".join([e.get("Code", "")] + e.get("events", [])):
			score += 1.5 if re.search(phrase, t.condition, re.I) else -1.5
	return score


def pair(texts, effects, script, kind):
	"""[(text, effect)] or None when another pairing is about as good."""
	if len(texts) != len(effects) or not texts or len(texts) > 6:
		return None
	table = [[likeness(t, e, script, kind) for e in effects] for t in texts]
	if len(texts) == 1:
		return list(zip(texts, effects))
	options = sorted(((sum(table[i][j] for i, j in enumerate(p)) + (0.75 if list(p) == sorted(p) else 0), p) for p in itertools.permutations(range(len(effects)))), reverse=True)
	if options[0][0] - options[1][0] < 1:
		return None
	return [(texts[i], effects[j]) for i, j in enumerate(options[0][1])]


# ---------------------------------------------------------------- the rules
LIMIT = re.compile(r"^\s*(\d+)\s*(?:,\s*(\{?[^|{}]*(?:\{[^}]*\})?\}?)\s*(?:,\s*(.*))?)?$")


def compare(t, e, script, kind):
	"""[(rule, what was found)] for one effect."""
	out = []
	tk, sk = text_kind(t, kind), script_kind(e)
	type_, prop = " ".join([e.get("Type", "")] + e.get("types", [])), e.get("Property", "")
	on_field = sk != "activate"
	target = script.of(e, "Target")
	operation = script.of(e, "Operation")
	cost = e.get("Cost")
	known = "s." in e.get("Operation", "") and operation
	# Traps and Quick-Play Spells, attacks and activations, and the Battle Phase or Damage Step are quick by themselves
	# one effect with two forms: an Ignition Effect that something else makes a Quick Effect
	two_forms = "IGNITION" in type_ and "QUICK" in type_
	quick = two_forms or sk == "quick" and (kind & (TYPE_TRAP | TYPE_QUICK_PLAY) or "Quick Effect" in script.text or
	                           re.search(r"\battack|\bactivat|\bBattle Phase\b|\bdamage calculation\b|\bopponent's (?:turn|Main|End|Standby)|\bwould\b|\bbattl|\bContinuous Trap\b", t.condition, re.I))
	in_damage = sk == "trigger" and re.search(r"\bdamage calculation\b|\bDamage Step\b", t.condition, re.I)
	if on_field and tk != sk and not quick and not in_damage:
		out.append(("kind", f"text reads as {tk}, script is {sk}"))
	if sk == "trigger":
		optional = "TRIGGER_O" in type_
		if t.may and not optional:
			out.append(("optional", "text says \"You can\", script is mandatory"))
		elif not t.can and optional:
			out.append(("optional", "text has no \"You can\", script is optional"))
		if optional and t.may and "EVENT_PHASE" not in e.get("Code", ""):
			delay = "EFFECT_FLAG_DELAY" in prop
			opens = re.sub(r"^\W*(?:Once per turn,?\s*)?", "", t.condition)
			if opens.startswith("If ") and not delay and not re.search(r"\battack|\bbattle|\bdamage\b", t.condition, re.I):
				out.append(("timing", "\"If ...: You can\" without EFFECT_FLAG_DELAY (can miss the timing)"))
			elif opens.startswith("When ") and delay:
				out.append(("timing", "\"When ...: You can\" with EFFECT_FLAG_DELAY (can't miss the timing)"))
	said_cost = t.cost()
	pays = re.search(r"\b(?:pay|discard|Tribute|banish|send|banishing|paying|discarding|Tributing|sending|revealing|returning|detach|reveal|remove|return|shuffle|destroy|place|skip|give up|change|equip|chain|take|Set|lose|switch|excavate|move|draw|add|show)\b", said_cost, re.I)
	has_cost = bool(cost) and not re.search(r"^aux\.(?:dxmcostgen)?$", cost or "")
	cost_code = (cost or "") + script.of(e, "Cost")
	really = re.search(r"IsPublic|(?<!Oncer)Cost\.\w+|\b(?!s\b|Cost\b)[A-Z]\w*\.\w*Cost|ChangePosition|REASON_COST|PayLP|Cost\.(?!Soft|Hard)|RemoveOverlayCard|RemoveCounter|Discard|Release|SendtoGrave|Remove\(|SendtoDeck|SendtoHand|ConfirmCards|DetachFromSelf|SelfTribute|bfgcost|Destroy", cost_code)
	paid = re.search(r"REASON_COST|PayLP|Cost\.(?:Self|Discard|Detach|Reveal|Remove|Tribute)\w*", cost_code)
	really = really and not re.fullmatch(r"\s*Cost\.(?:Soft|Hard)\w+\([^)]*\)\s*", cost_code)
	in_target = re.search(r"REASON_COST|PayLPCost", target)
	if pays and not (has_cost and really) and not in_target:
		out.append(("cost", f"before the \";\": {said_cost[:90]!r}, but the script has no cost"))
	elif not pays and has_cost and paid and ";" not in t.sentence and not re.search(r"\bby\b|\bcosts?\b", t.sentence):
		out.append(("cost", "the text has nothing before a \";\", the script has a cost"))
	elif not pays and has_cost and paid and ";" in t.sentence and not re.search(r"\bcosts?\b", t.sentence + t.after):
		out.append(("cost", "nothing is paid before the \";\", the script has a cost"))
	targets = bool(re.search(r"\btarget(?:ing)?\b(?! of)", re.sub(r"\([^)]*\)", "", t.activation), re.I))
	flagged = "EFFECT_FLAG_CARD_TARGET" in prop or "EFFECT_FLAG_CARD_TARGET" in target
	if targets and not flagged:
		out.append(("target", "the text targets, the script doesn't"))
	elif not targets and flagged and "target" not in t.sentence.lower() and not (t.flip and ";" not in t.sentence):
		out.append(("target", "the script targets, the text doesn't"))
	if known:
		resolution = re.sub(r"\([^)]*\)", "", t.resolution)
		breaks = "BreakEffect(" in operation
		later = resolution + t.after
		# nothing happens yet when cards are only looked at or chosen, and what comes "immediately after
		# this effect resolves" is separated by itself
		parts = re.split(r"[,;] then,? ", resolution)
		only_looks = re.compile(r"^(?:[^,;]*\b(?:you can|You can|and|or)\b )*\s*(?:look|reveal|excavate|choose|select|declare|roll|toss|count|call|guess|flip a coin|apply|activate)\b", re.I)
		moves = re.compile(r"\b(?:draw|destroy|banish|Special Summon|add|send|discard|inflict|return|shuffle|place|negate|equip|take control|Tribute|gains? \d+ LP|Set|change)", re.I)
		separate = any(moves.search(" ".join(parts[:i])) and not only_looks.match(parts[i - 1]) and moves.search(parts[i]) and
		               not re.match(r"(?:immediately after|during|at the|perform|proceed|conduct|calculate)", parts[i], re.I) for i in range(1, len(parts)))
		if breaks and not t.next and not re.search(r"\bthen\b|\bafter\b|\bimmediately\b|\bby using (?:it|that)\b|\bField (?:Zone|Spell)\b|\bfollowing effect", later + t.sentence, re.I):
			out.append(("then", "the script separates the parts, the text has no \"then\""))
		elif not breaks and separate:
			out.append(("then", "the text says \"then\", the script doesn't separate the parts"))
		if targets and flagged:
			checks = re.search(r"IsRelateToEffect|GetTargetCards|GetsRelated|GetTargetsRelateToChain|IsRelateToChain|IsRelateToEffect", operation)
			if not checks:
				out.append(("that", "the script doesn't check that the target is still there"))
	if re.search(r":\s|;", re.sub(r"\([^)]*\)", "", t.sentence)):
		return out
	# a Spell or Trap in the old wording ("Select 1 monster ...", "Discard 1 card. Draw ...") doesn't show its cost, targets or parts
	return [(rule, what) for rule, what in out if rule not in ("cost", "target", "then")]


def card_rules(script, texts, effects, kind):
	"""Rules about the whole card: usage limits and summon conditions."""
	out, text, source = [], clean(script.text), script.functions.get("initial_effect", "") + script.source
	flat = re.sub(r"\s+", " ", text)
	coded = [x for x in re.findall(r"CountLimit\(([^\n]*)\)", script.source) if re.match(r"\s*\d+\s*,\s*(?:id|\{id|\d{4,})", x)]
	lent = re.search(r"\baux\.Add\w+Effect\(|\bVernusylph\.|\bRunick\b|aux\.AddAmazement\w+", source)
	keys = {re.sub(r"\s", "", x.split(",", 1)[1]) for x in coded}
	keys = {re.sub(r"\{id,0\}", "id", k) for k in keys}
	custom = re.search(r"RegisterFlagEffect\(tp,id|HasFlagEffect\(tp,id|GetFlagEffect\(tp,id|HardOncePer", script.source)
	# "each of the following effects": the ones written after that sentence
	each = re.search(r"\byou can only use each of the following effects?\b[^.]*\.", flat, re.I)
	due = sum(1 for t in texts if flat.find(re.sub(r"\s+", " ", t.sentence)[:40]) > each.start()) if each else len(effects)
	if re.search(r"\byou can only use each (?:of the following )?effects?\b[^.]*\bonce per turn\b", flat, re.I) and texts and len(effects) > 1 and not custom:
		if len(coded) < due:
			out.append(("limit", f"\"each effect ... once per turn\": {len(coded)} of {due} effects have a limit by name"))
		elif len(keys) < due:
			out.append(("limit", "\"each effect ... once per turn\", but effects share one count"))
	if re.search(r"\byou can only use 1 \"[^\"]*\" effect per turn, and only once that turn", flat, re.I) and not custom:
		if len(coded) < len(effects) or len({k.split(",EFFECT")[0] for k in keys}) > 1:
			out.append(("limit", "\"use 1 effect per turn\": the effects don't share one count"))
	if re.search(r"\byou can only use this effect of \"[^\"]*\" once per turn", flat, re.I) and not coded and not custom and not lent:
		out.append(("limit", "\"this effect of (name) once per turn\", but no limit by name"))
	if re.search(r"\byou can only activate 1 \"[^\"]*\" per turn", flat, re.I) and not custom and not lent and "Runick" not in script.text:
		if not re.search(r"CountLimit\(1,(?:id|\{id,\d\}),EFFECT_COUNT_CODE_OATH", source):
			out.append(("limit", "\"activate 1 (name) per turn\", without EFFECT_COUNT_CODE_OATH"))
	named = re.search(r"\bonly (?:use|activate|Special Summon|Normal Summon|control)\b", flat)
	if coded and not named and not re.search(r"\bonce per (?:turn|Duel|Chain)\b.*\bper\b|\bper Duel\b|\bper turn\b", flat, re.I):
		out.append(("limit", "limit by name in the script, none in the text"))
	soft = re.search(r"\bOnce per turn\b", flat)
	if coded and soft and not named:
		out.append(("limit", "\"Once per turn\" of each copy, but the script counts by name"))
	if kind & TYPE_MONSTER:
		only = re.search(r"\bMust be (?:Special|Ritual|Fusion|Synchro|Xyz|Link)[^.]*\bSummoned\b[^.]*\band cannot be Special Summoned by other ways\b|\bMust be Special Summoned\b", flat)
		first = re.search(r"\bMust first be\b", flat)
		never = re.search(r"\bCannot be Special Summoned\b(?! by| from| except| while| if)", flat)
		condition = bool(re.search(r"EFFECT_SPSUMMON_CONDITION|AddMustBe|AddCannotBeSpecialSummoned|AddContactProc\([^\n]*,[^\n]*,[^\n]*,|Infernoid\.Register", source))
		if only and not condition:
			out.append(("summon", "\"Must be ... Summoned\", without a summon condition"))
		if first and not only and not condition and "EnableReviveLimit" not in source:
			out.append(("summon", "\"Must first be ...\", without EnableReviveLimit"))
		if first and not only and "AddMustBeSpecialSummoned" in source:
			out.append(("summon", "\"Must first be\", but the script never allows another way"))
		if never and not condition and not re.search(r"SPIRIT|Spirit\.", source):
			out.append(("summon", "\"Cannot be Special Summoned\", without a summon condition"))
	return out


def check(code, source, text, kind):
	"""{'status', 'findings': [[rule, what, sentence]], 'effects'}"""
	script = Script(code, source, text)
	texts = text_effects(text, kind)
	result = {"code": code, "findings": [], "effects": 0}
	if texts is None:
		result["status"] = "choices"  # bullets
	elif script.helper and len(texts) != len(script.own):
		result["status"] = "helper"
	else:
		pairs = pair(texts, script.own, script, kind)
		if pairs:
			result["status"], result["effects"] = "compared", len(pairs)
			for t, e in pairs:
				result["findings"] += [[rule, what, t.sentence[:300]] for rule, what in compare(t, e, script, kind)]
		elif not texts and not script.own:
			result["status"] = "no activated effects"
		elif len(texts) == len(script.own):
			result["status"] = "not paired"
		else:
			result["status"] = "count"
			result["counts"] = [len(texts), len(script.own)]
	result["findings"] += [[rule, what, ""] for rule, what in card_rules(script, texts or [], script.own, kind)]
	return result


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--scripts", type=Path, required=True)
	ap.add_argument("--cdb", type=Path, action="append", default=[])
	ap.add_argument("--out", type=Path)
	ap.add_argument("--show", type=int, action="append")
	ap.add_argument("--rule")
	args = ap.parse_args()
	rows = {}
	for f in args.cdb:
		with sqlite3.connect(f) as db:
			rows.update({r[0]: r[1:] for r in db.execute("select t.id, t.name, t.desc, d.type from texts t join datas d on d.id=t.id")})
	results = []
	for f in sorted(args.scripts.glob("c*.lua")):
		if not f.stem[1:].isdigit() or int(f.stem[1:]) not in rows:
			continue
		code = int(f.stem[1:])
		if args.show and code not in args.show:
			continue
		name, text, kind = rows[code]
		r = check(code, f.read_text(encoding="utf-8", errors="replace"), text, kind)
		r["name"] = name
		results.append(r)
		if args.show:
			print(json.dumps(r, indent=1, ensure_ascii=False))
	if args.out:
		args.out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in results) + "\n", encoding="utf-8")
	print(len(results), "cards;", dict(Counter(r["status"] for r in results)))
	print("effects compared:", sum(r["effects"] for r in results))
	found = defaultdict(list)
	for r in results:
		for rule, what, _ in r["findings"]:
			found[rule, what.split(":")[0] if rule in ("cost",) else re.sub(r"\d+ of \d+", "N of M", what)].append(r["code"])
	for (rule, what), codes in sorted(found.items()):
		if not args.rule or rule == args.rule:
			print(f"{len(codes):5} {rule:9} {what}  e.g. {codes[:: max(1, len(codes) // 4)][:4]}")


if __name__ == "__main__":
	main()

#!/usr/bin/env python3
"""Rules of card effects for Domain duels with 3 or 4 players.

Card scripts are written for two players. In most of them the engine can tell what "your opponent"
means with more players, from the way the script uses it. This tool finds the effects where it can't,
by comparing the script with the card text, and writes them to ocgcore/seat_rules.lua:

  one         the opponent is chosen when this part of the effect applies
  chosen      what the effect leaves for a later phase is about the same opponent
  compare     the cards of all the players are compared at once ("compare_numbers": only by a number)
  activation  the effect does something to the opponent, but only shows it while resolving:
              the opponent is declared on activation
  anyone      the same for "when a monster declares an attack": also in a battle that isn't theirs
  everyone    "each player ...": all players do it
  each        a function of the script called for one player and then for the other
  together    the same, when the script does exactly the same for both players: the operation runs
              once for each player
  again       "each player ..." after something that only the player does: the operation runs once for each
              opponent, and what the player does by themselves only counts the first time
  around      "each player ..." where cards go from one player to another: each player acts on the
              next one in turn order
  all         the text doesn't mention an opponent: the script only looks at whose turn it is or who
              controls a card, so nobody is chosen; or the effect only protects from the opponents
  each_opponent  "each time ..., your opponent ...", written as an effect that is activated by itself: every opponent
  battled     about the opponent that the monster battled
  then_everyone  "your opponent ..., then each player ...": the chosen opponent, and everyone after the "then"
  or_everyone    "your opponent can ... to negate this effect, otherwise both players ..."
  or_around      the same, where cards then go from one player to another
  all_everyone   one operation for "your opponent" and for "both players": everyone when it is about PLAYER_ALL
  facing      about a column of the opponent: the player in front
  any         only a condition about "your opponent": one opponent who meets it is enough
  every       a condition about both players: every opponent has to meet it
  another     "applied to the other player instead": any other player
  look_ahead  "..., then ... your opponent ...", when the target function already looks at the opponent's cards: it asks
              nothing, and the opponent is chosen while resolving
  add_up      "if there are more cards in your Deck than your opponent's: ... the difference": once for each opponent
  lp_difference  the same with LP, when the script needs one number
  two_or_more  "if there are 2 cards in the Field Zones", written as a number equal to 2: also with 3 or 4 of them
  in_their_turn  "during your opponent's turn" on a card whose script only checks that it isn't the player's own:
              it is about the turn player
  in_response  "if you activated this effect in response to your opponent's activation": the player of that chain link
  each_side   "an equal number of monsters on each side": every field gets one each time
  after_loss  "if your monster was destroyed by battle this turn": the opponent it battled ("notes_losses" remembers them,
              for monsters of the archetype in "lost")
  own_part    "each player ... for each of the cards they controlled": each player only does the part of the
              script about themselves
  apart       an effect that isn't activated ("each time your opponent ...") and does something to
              the opponent: it runs for each opponent that meets the condition
  their_opponent  "its controller's opponent": the player of the effect chooses one ("chooses_their_opponent" is its
              target function, where they do it)
  noted       the same, when it is done after the chain, from flags left on the card ("notes")

"players" marks scripts that keep a player in the label of an effect or in the value of an event.
("masks": as 1 for one player and 2 for the other.) Where such a script looks at both players and keeps 0, 1 or PLAYER_ALL, its condition is
"condition_alone" and the functions that use the result are "alone": they run for each player.
"turns" marks "until your next turn" written as a number of phases of anyone's turn.
"opponent_turns" and "controller_turns" mark the same for "until the end of your opponent's/its controller's next turn".
"turn_number" marks "your next turn", written as the number of that turn ("this turn + 2").
"mixed" marks "1 card you control and 1 card your opponent controls" chosen from a single group: the
cards of the opponents are of the same one.
"line_N" is a function without a name, written on line N of the script inside the call that uses it.
"summon" is the rule of an effect whose target function and operation are in the helper files.
"resolving" marks "your opponent's first Trap Card that resolves each turn": the first of each opponent.
"summons" marks "the first time a monster is Summoned to your opponent's side each turn": on the side of each opponent.
"shared" marks scripts that keep one counter for the whole duel where others keep one per player.

Effects where text and script don't agree are listed in the report, for a person to look at.
Run it when the card databases or the scripts are updated; server and clients use the same file.

  python3 tools/seat_rules.py --scripts DIR --cdb FILE [--cdb FILE] [--out FILE] [--report FILE] [--show PASSCODE]
"""
import argparse
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FUNCTION = re.compile(r"^function s\.(\w+)\s*\(([^)]*)\)(.*?)^end\b", re.S | re.M)
SETTER = re.compile(r"(\w+):Set(Operation|Target|Condition|Cost|Type|Code|Value)\((.*)\)\s*$", re.M)
CLONE = re.compile(r"local\s+(\w+)\s*=\s*(\w+):Clone\(\)")
# the opponent only answers, or is only told something
ANSWERS = {"Select", "SelectMatchingCard", "SelectYesNo", "SelectEffectYesNo", "SelectOption", "SelectEffect",
           "SelectPosition", "SelectTarget", "SelectCardsFromCodes", "FilterSelect", "RandomSelect", "SelectUnselect",
           "SelectSubGroup", "SelectWithSumEqual", "SelectWithSumGreater", "AnnounceNumber", "AnnounceNumberRange",
           "AnnounceLevel", "AnnounceCard", "AnnounceType", "AnnounceRace", "AnnounceAttribute", "AnnounceCoin",
           "AnnounceAnotherAttribute", "AnnounceAnotherRace", "Hint", "ConfirmCards", "SelectUnselectGroup",
           "ConfirmDecktop", "SelectReleaseGroup", "ShuffleHand", "ShuffleDeck", "RockPaperScissors"}
ACTIONS = ("Draw", "DiscardHand", "DiscardDeck", "Damage", "Recover", "SendtoGrave", "SendtoHand", "SendtoDeck",
           "Remove", "Destroy", "Release", "SpecialSummon", "SpecialSummonStep", "SelectMatchingCard", "Select",
           "GetControl", "SetLP", "SwapDeckAndGrave", "PayLPCost", "SSet", "MoveToField")
EACH = re.compile(r"\b(each player|both players|each of you|all players|each duelist|both duelists|any player|a player|"
                  r"the player\(s\)|either player controls)(?!\w)", re.I)
THEIRS = re.compile(r"\btheir opponent\b|\bturn player's opponent\b", re.I)
EITHER = re.compile(r"\beither (field|side)|\b(?:both|each) players?'s? (?:field|side)|\bother player\b|\bcontroller\b", re.I)
TO_EITHER = re.compile(r"\bSpecial Summon\b[^.]*\bto either (?:field|player's (?:field|side))", re.I)
EACH_PART = re.compile(r"Duel\.\w+\((?:1-\w+|opp),")
# "your opponent draws 1 card, ..., then each player ...", "your opponent can ... to negate this effect, otherwise both players"
THEN_EACH = re.compile(r"\bopponent\b[^.;:●]*(?:;[^.:●]*)?\b(?:then|and if (?:they|he/she) do(?:es)?)\b,? (?:each|both) players?\b(?! that)", re.I)
OR_EACH = re.compile(r"\bopponent can\b[^.;●]*\bnegate\b[^.;●]*\botherwise,? (?:each|both) players?\b(?! that)", re.I)
# Cards whose script doesn't show what their text says, read one by one
CORRECTIONS = {
	34124316: {"operation": "together"},	# Cyber Jar: each player does it with their own Deck
	79106360: {"operation": "together"},	# Morphing Jar #2
	9627468: {"spop": "together"},			# Humongous Hive Hegemon - Zexstagger
	73443672: {"spop": "together"},			# Underworld Circle
	69840739: {"effop": "together"},		# Artifact Durendal: as many cards as that player shuffled
	61622107: {"activate": "together"},		# Bubble Crash: down to 5 cards for each player
	78679226: {"activate": "again"},		# Future Silence: up to 6 cards in each hand
	59094601: {"activate": "again"},		# The Revived Sky God: the same
	83888009: {"damop": "together"},		# Rebirth of the Seventh Emperors: for each card in that player's hand
	# one card of each player, all of them compared at once (ruling of 2026-12-22)
	94446564: {"activate": "compare"},		# Matching Outfits
	89928517: {"operation": "compare"},		# Two-for-One Team
	34236961: {"activate": "compare_numbers"},	# Ante: the levels, 0 for cards that aren't monsters
	54927180: {"operation": "compare"},		# Fukubiki
	89693655: {"activate": "compare"},		# Subspace Battle
	57666212: {"operation": "own_part"},	# Kuraz the Light Monarch: for each of the cards that player controlled
	98139712: {"operation": "again"},		# Skull Invitation: the owner of each card
	35772782: {"operation": "all"},			# Number 67: the script rolls the dice of only two players; the opponents share theirs
	20899496: {"sptg": None, "spop": "then_fields", "mixed": None},	# Ice Dragon's Prison: one monster of the opponent first, then one of each field
	80230510: {"otcon": "fields", "sumtg": "fields"},	# Tribute Burial: a Tribute Summon, not an effect
	30752324: {"actop": "activation"},		# Ancient Secrets: two of its effects are about an opponent
	49407319: {"damop1": "activation", "damop2": "activation"},	# Star Mine: destroyed by an effect, its condition names nobody
	10925955: {"activate": "activation"},	# Contact with the Aquamirror: its other effect is about either player
	25964547: {"operation": "activation"},	# Dream Mirror Hypnagogia: one card for each Field Zone, in a loop
	81332143: {"activate": "activation"},	# Yu-Jo Friendship: the handshake is with one opponent (ruling of 2026-12-23)
	35563539: {"activate": "another"},		# Mystical Refpanel: "the other player" is anyone else
	6659193: {"reflectvalue": "anyone"},	# Performage Trapeze High Magician: an opponent of their choice takes the damage
	71545247: {"atkop": "add_up"},			# Cursed Bride Doll
	85787173: {"target": "lp_difference", "activate": "lp_difference"},	# Generation Next
	59419719: {"stage2": "fields"},			# Fossil Fusion: what happens after the Fusion Summon
	71863024: {"atkop": "field_pairs", "atkop2": "field_pairs"},	# Performapal Radish Horse: my target and theirs
	88482761: {"atkop": "field_pairs"},		# Dice Roll Battle: the two battle
	93655221: {"activate": "field_pairs"},	# Shield Handler: theirs is negated, mine is equipped
	5141117: {"mixed": "one"},				# "1 card in the Field Zone and 1 monster your opponent controls or in their GY"
	15967552: {"spop": "facing"},			# Small Scuffle: 2 zones in the same column
	40343749: {"target": "each_side", "operation": "each_side"},	# House Duston: "an equal number of monsters on each side"
	81167171: {"condition": "after_loss", "checkop1": "notes_losses", "lost": "0x3008"},	# Hero Spirit
	86682165: {"immop": "in_response"},		# Icejade Gymir Aegirine: "in response to your opponent's activation"
	14425515: {"effop": "activation"},		# Infernity Doom Slinger: that opponent may take the damage
	92394653: {"operation": "activation"},	# Spirit's Invitation: a monster of that opponent
	# "each player ... their opponent's GY": the next player (manual p. 14)
	76297408: {"rmtg": "around_targets", "rmop": "everyone"},	# Soul Demolition
	25209168: {"tgop": "around"},			# Exchange of Despair and Hope
	3549275: {"operation": "highest_roll"},	# Dice Jar: the highest roll wins, all others lose
	# "its controller's opponent": chosen by the player of the effect (ruling of 2026-12-23)
	91706817: {"target": "chooses_their_opponent", "activate": "their_opponent"},	# Angel of Blue Tears
	94384774: {"shinsensptg": "chooses_their_opponent", "shinsenspop": "their_opponent"},	# Ebisu Shinsen Matsuri
	89493368: {"summons": "first_of_each"},	# Summon Reactor ・SK: the first time on the side of each opponent
}
# a target function that chooses among the opponent's cards or players
SELECTS_THEIRS = re.compile(r"\bSelect\w*\([^\n]*(?:\b1-tp\b|\btp,(?:0|[\w|]*LOCATION_[\w|]*),[\w|]*LOCATION_)|SetTargetPlayer\(1-tp\)|:Select")
# "if there are 2 cards in the Field Zones": as many as two players can have, but not with more players
BOTH_FIELD_ZONES = re.compile(r"\bGetFieldGroupCount\([^,()]+(?:\(\))?,LOCATION_FZONE,LOCATION_FZONE\)==2\b")
# "during your opponent's turn", written as "it isn't my turn"
DURING_THEIRS = re.compile(r"\bduring your opponent's (?!next\b)", re.I)
NOT_MINE = re.compile(r"\bnot Duel\.IsTurnPlayer\((?:tp|e:Get\w+\(\))|Duel\.GetTurnPlayer\(\)~=(?:tp|e:Get)")
OWN_TURN_NUMBER = re.compile(r"Duel\.GetTurnCount\(\)\+(?:[2-9]|[a-z]+)\b|\+[2-9]==Duel\.GetTurnCount\(\)"
                             r"|\w\+Duel\.GetTurnCount\(\)|Duel\.GetTurnCount\(\)-[\w:()]+==[2-9]")
THEIR_TURN = re.compile(r"\b(?:(?:your|the) opponent's|its controller's) next (?:turn|(?:draw|standby|main|battle|end) phase)", re.I)
OWN_TURN = re.compile(r"\byour next (?:turn|(?:\d )?(?:draw|standby|main|battle|end) phase)", re.I)
# "cannot target monsters you control for attacks", not "while you control ..., cannot target monsters for attacks"
WHILE = re.compile(r"\b(?:while|if|as long as|when) [^,.;]*,", re.I)
OWN_MONSTERS = re.compile(r"\b(?:target|attack|select)\b.*\b(?:monsters?\b.*\byou control\b|your monster)|\bmonsters?\b.*\byou control cannot be targeted", re.I | re.S)
# "1 card you control and 1 card your opponent controls"
MINE = re.compile(r"\byou control\b|\byour (?!opponent)[^,]*?\b(?:hand|field|GY|Graveyard|Zone)\b", re.I)
AND_THEIRS = re.compile(r"\bopponents? controls\b|\bopponent's (?:field|GY|Graveyard)\b", re.I)
BOTH_FIELDS = re.compile(r"\bfrom both players' fields\b", re.I)
YOURS = re.compile(r"\b(your|the) opponents?\b|\bopponent's\b", re.I)


def strip_comments(source):
	source = re.sub(r"--\[\[.*?\]\]", lambda m: "\n" * m.group().count("\n"), source, flags=re.S)
	return re.sub(r"--[^\n]*", "", source)


def name_inline_functions(source):
	"""Moves the functions written inside a call to the end of the script, as s.line_N."""
	out, functions, names, at = [], [], set(), 0
	for m in re.finditer(r":Set(?:Operation|Target|Condition|Cost|Value)\((?=function\s*\()", source):
		if m.start() < at:
			continue
		depth, end = 1, m.end()
		while end < len(source):
			depth += (source[end] in "([{") - (source[end] in ")]}")
			if depth == 0:
				break
			end += 1
		f = re.fullmatch(r"function\s*\(([^)]*)\)(.*)\bend\s*", source[m.end():end], re.S)
		name = f"line_{source.count(chr(10), 0, m.end()) + 1}"
		if not f or name in names:
			continue
		names.add(name)
		out += [source[at:m.end()], "s." + name]
		functions.append(f"\nfunction s.{name}({f.group(1)})\n{f.group(2)}\nend\n")
		at = end
	return "".join(out) + source[at:] + "".join(functions)


def calls(body):
	"""(function name, [arguments]) of every call, from the text of a function."""
	for m in re.finditer(r"([\w.:]+)\(", body):
		depth, start, args = 1, m.end(), []
		for i in range(m.end(), len(body)):
			c = body[i]
			if c in "([{":
				depth += 1
			elif c in ")]}":
				depth -= 1
				if depth == 0:
					args.append(body[start:i].strip())
					break
			elif c == "," and depth == 1:
				args.append(body[start:i].strip())
				start = i + 1
		yield re.split(r"[.:]", m.group(1))[-1], args, m.group(1)


class Card:
	def __init__(self, code, source, text):
		self.code, self.text = code, text or ""
		self.source = name_inline_functions(strip_comments(source.replace("\r", "")))
		self.functions = {m.group(1): m.group(3) for m in FUNCTION.finditer(self.source)}
		self.effects = self.read_effects()

	def read_effects(self):
		"""{variable: {Operation: name, Target: name, ...}} in order of creation."""
		effects, cur = [], {}
		for line in self.source.split("\n"):
			if m := CLONE.search(line):
				cur[m.group(1)] = dict(cur.get(m.group(2), {}))
				effects.append(cur[m.group(1)])
			elif m := re.search(r"local\s+(\w+)\s*=\s*Effect\.CreateEffect", line):
				cur[m.group(1)] = {}
				effects.append(cur[m.group(1)])
			elif (m := SETTER.search(line)) and m.group(1) in cur:
				cur[m.group(1)][m.group(2)] = m.group(3)
		return effects

	def operation(self, effect, name):
		"""The same as body(), with "tp" in place of the player that the target function sets."""
		text = self.body(name)
		if "Duel.SetTargetPlayer(tp)" in self.of(effect, "Target"):
			for v in re.findall(r"local (\w+)(?:,\w+)?=Duel\.GetChainInfo\(0,CHAININFO_TARGET_PLAYER\b", text):
				text = re.sub(rf"\b{v}\b", "tp", text)
		return text

	def body(self, name, seen=None):
		"""Text of s.name and of the functions of the script that it calls."""
		seen = set() if seen is None else seen
		if name in seen or name not in self.functions:
			return ""
		seen.add(name)
		# functions given to another effect run later, not here
		text = re.sub(r":Set(?:Condition|Target|Operation|Cost|Value)\((?!Duel\.)[^\n]*", "", self.functions[name])
		return text + "".join(self.body(n, seen) for n in re.findall(r"\bs\.(\w+)", text))

	def of(self, effect, part):
		value = effect.get(part, "")
		return "".join(self.body(n) for n in re.findall(r"\bs\.(\w+)", value))


def opponent_uses(body, conditions=False):
	"""How a function uses "my opponent": 'answers' or 'affects', one per use ("conditions": also what it only checks)."""
	uses = []
	# "local p=won and 1-tp or tp", or "p=1-tp" in one branch
	maybe = set(re.findall(r"\b(\w+)\s*=[^=\n][^\n]*\b(?:and|or)\s+1-tp\b", body)) | set(re.findall(r"\b(\w+)\s*=\s*1-tp\b", body))
	for name, args, _ in calls(body):
		if name in ("Damage", "Recover", "Draw", "DiscardDeck") and args[0] in maybe:
			uses.append("affects")
		if not conditions and name in ("IsExistingMatchingCard", "IsExistingTarget"):
			continue  # only a condition: any opponent who meets it is enough, and nobody is declared
		for i, a in enumerate(args):
			if re.fullmatch(r"1-(tp|p)|1-e:GetHandlerPlayer\(\)", a):
				uses.append("answers" if name in ANSWERS and i <= 1 else "affects")
		if any(x == "tp" and y == "0" and re.match(r"LOCATIONS?_|loc", z) for x, y, z in zip(args, args[1:], args[2:])):
			uses.append("affects")
		if name == "SetTargetRange" and len(args) == 2 and args[0] == "0" and args[1] != "0":
			uses.append("affects")
		if name == "IsControler" and args and args[0] == "1-tp":
			uses.append("affects")
	return uses


def turn_player_first(body):
	"""Scripts that do the same for both players often start with the turn player: same as tp and 1-tp."""
	for v in set(re.findall(r"local (\w+)\s*=\s*1-Duel\.GetTurnPlayer\(\)", body)):
		body = re.sub(rf"\b{v}\b", "1-tp", body)
	for v in set(re.findall(r"local (\w+)\s*=\s*Duel\.GetTurnPlayer\(\)", body)):
		body = opponent_by_name(re.sub(rf"\b{v}\b", "tp", body))
	return body


BOTH_MEET = re.compile(r"\b(?:both|all) players (?:have|control)\b", re.I)


def checked(target):
	"""What a target function checks before the activation."""
	return "".join(re.findall(r"\bif chk==0 then(.*?)\bend\b", target, re.S))


def checks_both(check):
	"""Whether a condition asks the same of tp and of 1-tp."""
	def alike(text):
		text = re.sub(r"\btp,0,(LOCATION[\w|+]*)", r"tp,\1,0", text.replace("1-tp", "tp"))
		return re.sub(r"\s|^return|\bend$", "", text.strip())
	for sentence in re.findall(r"return ([^\n]*(?:\n\s*and [^\n]*)*)", check):
		if " or " in sentence:
			continue
		parts = re.split(r"\band\b|==(?!0)", sentence)
		if any(a != b and alike(a) == alike(b) for i, a in enumerate(parts) for b in parts[:i]):
			return True
	return False


# ("2 cards (1 on each field)" is one of the player and one of an opponent)
OPPONENT = re.compile(r"\bopponents?\b|\(1 on each field\)", re.I)
# conditions that only check something about an opponent: nobody is chosen for them
IF_OPPONENT = re.compile(
	r"\b(?:if|while|and) (?:only )?(?:your|an) opponent (?:controls?|has|have)\b[^,.;:()]*+(?!, (?:make them|[^.;]*\bthey (?:currently )?control|[^.;]*\bequal number)\b)"
	r"|\b(?:if|while) you control (?:fewer|less|more)[^,.;:]*than your opponent[^,.;:]*"
	r"|\bif your LP (?:is|are)[^,.;:]*than your opponent's"
	r"|\b(?:during|in|if it is) (?:your|an) opponent's (?:turn|(?:Main|Battle|Draw|Standby|End) Phase(?: [12])?)", re.I)


def resolutions(text):
	"""The parts of each effect in the text: what comes before it resolves, and what it does then."""
	text = re.sub(r"\s+", " ", text)
	# ("... from your Deck. Then, you can ..." is still the same effect)
	for effect in re.split(r"(?<=[.●])\s+(?!Then\b)|●", text):
		# a colon or semicolon in a card name is inside quotes
		plain = re.sub(r'"[^"]*"', lambda name: "_" * len(name[0]), effect)
		at = max(plain.rfind(":"), plain.rfind(";")) + 1
		yield effect[:at], effect[at:]


def later_part(text):
	"""When an effect gets to its opponent: "then" (after that word, so the opponent is chosen there) or "if" (only a condition)."""
	found, involved = None, False
	for before, effect in resolutions(text):
		# (a sentence without a colon goes on with the effect before it)
		if before:
			involved = bool(OPPONENT.search(IF_OPPONENT.sub("", before + effect)))
		elif involved:
			continue
		if not OPPONENT.search(effect) or OPPONENT.search(IF_OPPONENT.sub("", before)):
			continue
		left = IF_OPPONENT.sub("", effect)
		first = OPPONENT.search(left)
		if not first:
			found = found or "if"
		elif re.search(r"\bthen\b", left[:first.start()], re.I):
			return "then"
	return found


def only_counts(op):
	"""Whether the operation only counts cards of the opponent."""
	return "affects" not in opponent_uses(re.sub(r"\bDuel\.Get(?:LP|(?:FieldGroup|MatchingGroup|CustomActivity|Activity)Count)\(", "Duel.IsExistingMatchingCard(", op))


def helpers_for_each(op):
	"""Functions of the script that the operation calls once for tp and once for 1-tp, and otherwise alike."""
	called = {}
	for name, args in re.findall(r"\bs\.(\w+)\(([^()]*)\)", op):
		called.setdefault(name, set()).add(args)
	return [name for name, args in called.items()
	        if any(re.search(r"\b1-tp\b", a) and a.replace("1-tp", "tp", 1) in args for a in args)]


def sides(op):
	"""Actions named for tp and for 1-tp."""
	mine, theirs = Counter(), Counter()
	for name, args, _ in calls(op):
		if name in ACTIONS:
			mine[name] += "tp" in args
			theirs[name] += "1-tp" in args
			# "Duel.DiscardDeck(0,1) Duel.DiscardDeck(1,1)"
			mine[name] += args[:1] == ["0"]
			theirs[name] += args[:1] == ["1"]
	return +mine, +theirs


def same_cards(op):
	"""Whether the operation looks at the same cards of tp and of 1-tp, on their own, to do the same with both."""
	groups = set(re.findall(r"Duel\.(Get\w*Group\((?:tp|1-tp),(?!0)[^()]*\))", op))
	return any(g.replace("1-tp", "tp") in groups for g in groups if "1-tp" in g)


def same_targets(target):
	"""Whether both players target the same among their own cards."""
	picks = {re.sub(r"\s", "", ",".join(args)) for name, args, _ in calls(target) if name == "SelectTarget"}
	return any(p.replace("1-tp", "tp") in picks for p in picks if p.startswith("1-tp"))


def is_symmetric(op):
	"""Whether both players do the same: the same action for tp and for 1-tp, or a loop over both."""
	if re.search(r"\bfor\s+\w+\s*=\s*0\s*,\s*1\b", op) or re.search(r"aux\.TurnPlayers|Duel\.GetTurnPlayer\(\)\s*,\s*1-", op):
		return True
	mine, theirs = sides(op)
	return bool(mine & theirs)


def is_identical(op):
	mine, theirs = sides(op)
	return bool(mine) and mine == theirs


def only_life_points(op):
	"""Whether what the players do alike is only damage, LP or draws: nothing to choose, nothing that depends on the player."""
	rest = re.sub(r"Duel\.(?:Damage|Recover|Draw)\((?:1-)?tp,|IsControler\(1-tp\)|Duel\.Hint\([^)]*\)", "", op)
	return not re.search(r"1-tp|\btp,0,LOCATION|PLAYER_ALL|Toss|GetLP|GetFieldGroup|GetOperatedGroup|Select|Filter|Previous", rest)


def goes_around(op):
	"""Whether each player chooses, and cards or choices go from one player to the other."""
	theirs = set(re.findall(r"(\w+)\s*=\s*Duel\.Get\w*Group\((?:[\w.]+,)?tp,0,LOCATION_\w+", op))
	mine = set(re.findall(r"(\w+)\s*=\s*Duel\.Get\w*Group\((?:[\w.]+,)?tp,LOCATION_\w+,0\b", op))
	theirs |= set(re.findall(r"(\w+)\s*=\s*Duel\.Get\w*Group\((?:[\w.]+,)?1-tp,LOCATION_\w+,0\b", op))
	picks = re.findall(r"(\w+):(?:Filter)?Select\((1-tp|tp)\b", op)
	crossed = {p for g, p in picks if (p == "tp" and g in theirs) or (p == "1-tp" and g in mine)}
	for p, _, a, b in re.findall(r"SelectMatchingCard\((1-tp|tp),([^,]+),\1,(\w+),(\w+)", op):
		if a == "0" and b.startswith("LOCATION"):
			crossed.add(p)
	if crossed == {"tp", "1-tp"}:
		return True
	each_picks = {p for p in re.findall(r"Select\w*\((1-tp|tp)\b", op)} == {"tp", "1-tp"}
	if "SwapControl(" in op and each_picks:
		return True
	given = {re.sub(r".*,", "", a) for a in re.findall(r"GetControl\((\w+,(?:1-tp|tp))\b", op)}
	return each_picks and given == {"tp", "1-tp"}


def any_turn_count(source):
	"""Whether an effect lasts more than one phase, not counted in the turns of one player."""
	for reset, count in re.findall(r"\b((?:RESET\w*\|?)[\w|+]*PHASE\w*[\w|+]*)\)?,(?:0,|EFFECT_\w+,)?(\w+)", source):
		if not re.search(r"RESET_(SELF|OPPO)_TURN", reset) and count not in ("0", "1"):
			return True
	return False


# "1 monster on each field", "1 Token to both players' fields"; not the fixed total of "2 cards (1 on each field)"
EACH_FIELD = re.compile(r"(?<!\()\b(?:(?<!equal the )same number of|(?:equal|same) number of|1(?: or more)?) (?!on\b|to\b|from\b|in\b)(?:[^.;:()●]|\([^()]*\))*?"
                        r"\b(?:on|in|from|to) (?:each|both)(?: players?'?s?'?)? ?(?:side of the )?(?:fields?|GYs?|Graveyards?)\b", re.I)


def field_functions(card, effect):
	"""Functions of an effect that take or place one card on my side and one on the other."""
	names = [m.group(1) for part in ("Target", "Operation") if (m := re.fullmatch(r"s\.(\w+)", effect.get(part, "")))]
	res = []
	for name in names:
		body = turn_player_first(opponent_by_name(card.body(name)))
		picks = [args for call, args, _ in calls(body) if call in ("SelectTarget", "SelectMatchingCard")]
		mine = any(re.match(r"LOCATION", a) and b == "0" for args in picks for a, b in zip(args[3:], args[4:]))
		theirs = any(a == "0" and re.match(r"LOCATION", b) for args in picks for a, b in zip(args[2:], args[3:]))
		pair = re.search(r"SelectUnselectGroup\(\w+,e,tp,2,(?:2|#\w+),", body) and re.search(r"GetControler|IsControler", body)
		tokens = "CreateToken" in body and re.search(r"SpecialSummonStep\([^\n]*tp,tp,", body) and re.search(r"SpecialSummonStep\([^\n]*tp,1-tp,", body)
		tokens = tokens or "CreateToken" in body and re.search(r"for p=tp,1-tp", body)
		if mine and theirs or pair or tokens:
			res.append(name)
	return names if res else []


def is_mixed(card):
	"""Whether cards of the player and of one opponent are chosen from a single group."""
	places = r"[\w|]*LOCATIONS?_[\w|]*"
	groups = re.findall(rf"(\w+)\s*=\s*Duel\.Get\w*Group\([^\n]*?\btp,{places},{places}", card.source)
	if not any(re.search(rf"SelectUnselectGroup\({g}\b", card.source) for g in groups):
		return False
	text = re.sub(r'"[^"]*"', "X", card.text)
	return any((MINE.search(c) and AND_THEIRS.search(c) and re.search(r"\band\b", c)) or BOTH_FIELDS.search(c)
	           for c in re.split(r"[.;:●]", text))


FLAG = re.compile(r"(?<!Duel)[.:](Register|Get|Has)FlagEffect\((id(?:\+\d+)?)\b")


# "if not tc:IsRelateToEffect(e) or tc:IsControler(1-tp) then return end": a card of the player that changed hands
LOST = re.compile(r"\bor \w+:IsControler\(1-tp\)(?=[^\n]*\bthen(?: return\b|[ \t]*\n\s*Duel\.SendtoGrave\(c,))")
# "your opponent cannot activate cards or effects until the end of the Damage Step/in response to .../when ... is Summoned":
# a protection, unlike "your opponent cannot activate Trap Cards this turn"
NO_ACTIVATION = re.compile(r"\bopponent(?:'s [^.;:]*?)? cannot (?:activate|be activated)\b", re.I)
PROTECTS = re.compile(r"\buntil the end of the Damage Step\b|\bin response to\b|\bwhen (?:an? |your )?[^.;:]*(?:Summoned|declares? (?:an|their) attacks?)", re.I)
# a battle that can be between others
ANY_ATTACK = re.compile(r"\b(?:when|if) (?:an?|any player's) monster declares an attack\b", re.I)
# "each time you gain LP, inflict 500 damage to your opponent", with nothing that is activated
EACH_TIME = re.compile(r"\beach time (?:(?!opponent|they )[^.:;●,])*,[^.:;●]*\bopponent\b|\bopponent\b[^.:;●]*\beach time (?:(?!opponent|they )[^.:;●])*(?=[.:;●]|$)", re.I)
THEIR_DOING = re.compile(r"\b[er]p(?:~=tp|==1-tp)|IsTurnPlayer\(1-tp\)")


def without_protections(card, op):
	"""The operation without the effects that only protect from the opponents."""
	said = [s for s in re.split(r"[.;:●]", card.text) if NO_ACTIVATION.search(s)]
	kinds = ["EFFECT_CANNOT_SELECT_BATTLE_TARGET"]
	if said and all(PROTECTS.search(s) for s in said):
		kinds.append("EFFECT_CANNOT_ACTIVATE")
	parts = re.split(r"(?=\blocal \w+\s*=\s*(?:Effect\.CreateEffect|\w+:Clone))", op)
	return "".join(re.sub(r":SetTargetRange\(0,[^)]*\)", "", p) if re.search(rf":SetCode\((?:{'|'.join(kinds)})\)", p) else p for p in parts)


def opponent_by_name(body):
	"""The same with "1-tp" in place of the variables that hold it."""
	for v in set(re.findall(r"local (\w+)=1-tp\b", body)):
		body = re.sub(rf"(?<!local )\b{v}\b", "1-tp", body)
	return body


def continuous_rule(card, effect, name):
	"""{operation name: rule} of an effect that applies without being activated."""
	op, condition = opponent_by_name(card.body(name)), card.of(effect, "Condition")
	if is_symmetric(op):
		return {}
	acts = bool(sides(op)[1])
	about_opponent = opponent_uses(condition, True) or ("Condition" not in effect and re.search(r"\beg\b", op) and "affects" in opponent_uses(op))
	# what it leaves for the end of the chain
	later = "".join(card.body(n) for n in re.findall(r":SetOperation\(s\.(\w+)", card.functions[name] if name in card.functions else ""))
	if about_opponent and (acts or sides(opponent_by_name(later))[1]):
		return {name: "apart"}
	used = {n for kind, n in FLAG.findall(op) if kind != "Register"}
	if acts and used and not re.search(r"\b[er]p\b", re.sub(r"\bfunction\b.*", "", condition + op)):
		for other in card.effects:
			m = re.fullmatch(r"s\.(\w+)", other.get("Operation", ""))
			if m and m.group(1) != name and "CONTINUOUS" in other.get("Type", "") and opponent_uses(card.of(other, "Condition"), True):
				if used & {n for kind, n in FLAG.findall(card.body(m.group(1))) if kind == "Register"}:
					return {name: "noted", "notes": "flags"}
	return {}


def choosing(target):
	"""The part of a target function that can declare the opponent."""
	# (the announced operation asks nothing: many effects announce "damage to 1-tp" without declaring anyone)
	# (nor does a message to 1-tp)
	target = re.sub(r"Duel\.(?:Set(?:Possible)?OperationInfo|Hint)\([^\n]*", "", re.sub(r"\bif chk==0 then.*?\bend\b", "", target, flags=re.S))
	# (nor do questions about cards)
	target = re.sub(r":(?:FilterCount|IsExists)\([^\n]*", "", target)
	return re.sub(r"\b\w*:Is\w+|\bCard\.Is\w+", "", target)


def delayed_functions(card, name):
	"""Operations that an activated effect leaves for a later phase, once, and that use the opponent."""
	text = card.functions.get(name, "")
	res = []
	for part in re.split(r"(?=\blocal \w+\s*=\s*(?:Effect\.CreateEffect|\w+:Clone))", text):
		m = re.match(r"local (\w+)", part)
		if not m or not re.search(r":SetCode\(EVENT_PHASE", part) or not re.search(rf"Duel\.RegisterEffect\({m.group(1)},tp\b", text):
			continue
		if op := re.search(r":SetOperation\(s\.(\w+)\)", part):
			body = turn_player_first(opponent_by_name(card.body(op.group(1))))
			if "affects" in opponent_uses(body) and not is_symmetric(body) and not re.search(r"\bfor \w+=0,1 do", body):
				res.append(op.group(1))
	return res


def classify(card):
	"""({operation name: rule}, [notes])"""
	rules, notes = {}, []
	# "your opponent wins the Duel" means "you lose the Duel": no opponent is declared for it
	wins = "Duel.Win(e:GetLabel()" in card.source
	# "to both players' fields" is a number of cards across fields: yours and the one of a chosen opponent
	each_text = bool(EACH.search(re.sub(r"\b(?:to|on) (?:both players'|each player's) fields?\b", "", card.text)))
	for effect in card.effects:
		kind = effect.get("Type", "")
		m = re.fullmatch(r"s\.(\w+)", effect.get("Operation", ""))
		if not m:
			continue
		name = m.group(1)
		if "CONTINUOUS" in kind:
			rules.update(continuous_rule(card, effect, name))
			continue
		op = card.operation(effect, name)
		if wins:
			op = op.replace("SetLabel(1-tp)", "")
		op = turn_player_first(opponent_by_name(op))
		kept = LOST.sub("", op)
		if "affects" in opponent_uses(op) and not opponent_uses(kept) and (not card.text or YOURS.search(card.text)):
			op = kept
		target, condition = opponent_by_name(card.of(effect, "Target")), card.of(effect, "Condition")
		rule = None
		uses = opponent_uses(op)
		declared = opponent_uses(choosing(target)) or opponent_uses(condition)
		if "affects" in opponent_uses(card.of(effect, "Cost")) and not opponent_uses(condition):
			# the cost depends on the opponent, so the opponent is declared before paying
			check = re.search(r"\bif chk==0 then(.*?)\bend\b", target, re.S)
			declared = opponent_uses(check.group(1)) if check else declared
		symmetric = is_symmetric(op)
		if helpers := each_text and not symmetric and helpers_for_each(op):
			rules.update({h: "each" for h in helpers})
			symmetric = True
		looks_alike = each_text and not symmetric and same_cards(op)
		if symmetric and goes_around(op) and each_text:
			rule = "around"
		elif symmetric and (each_text or not card.text or ("PLAYER_ALL" in target and not YOURS.search(card.text) and "to both players' fields" not in card.text)):
			rule = "all_everyone" if re.search(r"==\s*PLAYER_ALL\s*then", op) else "together" if is_identical(op) and not only_life_points(op) else "everyone"
			if not each_text:
				notes.append(f"{name}: both players in the script, but the text doesn't say \"each player\"")
		elif looks_alike:
			rule = "together" if re.search(r"GetFirst|Select", op) else "everyone"
		elif each_text and not uses and same_targets(target):
			rule = "everyone"  # "each player targets 1 monster in their GY"
		elif re.search(r"GetBattledGroup", condition + target + op) and (uses or declared):
			rule = "battled"
		elif "SINGLE" in kind and ("affects" in uses or declared) and re.fullmatch(r"EVENT_(?:LEAVE_FIELD|TO_GRAVE|DESTROYED)", effect.get("Code", "")) \
				and re.search(r"IsReason\(REASON_BATTLE\)", condition) and not re.search(r"\bor\b|REASON_EFFECT|\brp\b", condition):
			rule = "battled"  # "if this card is destroyed by battle", whatever the event
		elif "affects" in uses and not declared:
			rule = "activation"
			if card.text and (THEIRS.search(card.text) or re.search(r"\beither player's Deck\b|\bmake 1 player\b", card.text) and not YOURS.search(card.text)):
				rule = None
			elif "SpecialSummon" in op and TO_EITHER.search(card.text):
				rule = None  # that opponent is only needed when the monster goes to the other field
			elif card.text and not YOURS.search(card.text) and not EITHER.search(card.text):
				# (a monster can't be summoned to several fields)
				rule = None if re.search(r"SpecialSummon(?:Step)?\([^\n]*\b1-tp\b", op) else "all"
			elif card.text and not YOURS.search(card.text):
				notes.append(f"{name}: the script affects the opponent, but the text doesn't mention one")
			if rule == "activation" and "ColumnGroup" in op and re.search(r"\bcolumns?\b", card.text) and "turn player" not in card.text:
				rule = "facing"
			elif rule == "activation" and (later := later_part(card.text)):
				if later == "if" and only_counts(op):
					rule = "any"
				elif later == "then" and "BreakEffect" in op:
					rule = "one"
		elif each_text and goes_around(op):
			notes.append(f"{name}: cards change hands, but the script isn't the same for both players")
		if rule is None and "affects" in uses and declared and not symmetric and card.text and not opponent_uses(condition, True) \
		   and "Cost" not in effect and (look := re.fullmatch(r"s\.(\w+)", effect.get("Target", ""))) \
		   and not SELECTS_THEIRS.search(target) and not TO_EITHER.search(card.text) and later_part(card.text) == "then":
			rules.setdefault(look.group(1), "look_ahead")
		if rule in ("activation", "one") and "affects" not in opponent_uses(without_protections(card, op)):
			rule = "all"
		if effect.get("Code") == "EVENT_ATTACK_ANNOUNCE" and ANY_ATTACK.search(card.text) and ("affects" in uses or declared):
			if rule == "one" or later_part(card.text) == "then":
				rules[re.fullmatch(r"s\.(\w+)", effect["Target"]).group(1)] = "look_ahead"
			else:
				rule = "anyone"
		if "TRIGGER_F" in kind and EACH_TIME.search(card.text) and not THEIR_DOING.search(condition):
			if rule == "activation":
				rule = "each_opponent"
			elif rule is None and "Duel.SetTargetPlayer(1-tp)" in target and (aims := re.fullmatch(r"s\.(\w+)", effect.get("Target", ""))):
				rule, rules[aims.group(1)] = "each_opponent", "all"
		if rule == "around" and OR_EACH.search(card.text) and "SelectYesNo(1-tp" in op:
			rule = "or_around"
		if rule in (None, "everyone", "together", "activation"):
			if THEN_EACH.search(card.text) and re.search(r"Duel\.(?:BreakEffect|Recover)\(", op) and EACH_PART.search(op):
				rule = "then_everyone"
			elif OR_EACH.search(card.text) and "SelectYesNo(1-tp" in op:
				rule = "or_everyone"
		if rule and rules.setdefault(name, rule) != rule:
			notes.append(f"{name}: {rules[name]} or {rule}, depending on the effect")
		# "if both players have 5 or more monsters in their GYs"
		for part in ("Condition", "Target"):
			n = re.fullmatch(r"s\.(\w+)", effect.get(part, ""))
			if n and n.group(1) not in rules and (part == "Condition" and BOTH_MEET.search(card.text) or rule in ("around", "together", "everyone")):
				looks = opponent_by_name(card.functions.get(n.group(1), ""))
				if checks_both(looks if part == "Condition" else checked(looks)):
					rules[n.group(1)] = "every"
	# "that effect becomes 'each player draws 1 card'"
	for name in re.findall(r"ChangeChainOperation\([^()]*,s\.(\w+)\)", card.source):
		op = turn_player_first(card.body(name))
		if each_text and is_symmetric(op):
			rules[name] = "everyone" if only_life_points(op) else "together"
	if re.search(r"\bev[=~]=(1-)?tp\b|\{0,1,PLAYER_ALL\}|SetLabel\((1-tp|tp|ep|rp|[^()]*Controler\(\))\)", card.source) and not wins:
		rules["players"] = "label"
	for effect in card.effects:
		m = re.fullmatch(r"s\.(\w+)", effect.get("Condition", ""))
		looks = card.functions.get(m.group(1), "") if m else ""
		if "SetLabel(" in looks and ("PLAYER_ALL" in looks or re.search(r"(\w+)=\1[+|]2\b", looks)):
			rules["players" if "PLAYER_ALL" in looks else "masks"] = "label"
			rules[m.group(1)] = "condition_alone"
			for part in ("Target", "Operation"):
				if n := re.fullmatch(r"s\.(\w+)", effect.get(part, "")):
					rules[n.group(1)] = "alone"
	for effect in card.effects:
		m = re.fullmatch(r"s\.(\w+)", effect.get("Value", ""))
		if m and effect.get("Code") == "EFFECT_CANNOT_SELECT_BATTLE_TARGET":
			said = [WHILE.sub("", s) for s in re.split(r"[.;:●]", card.text) if "attack" in s.lower()]
			if any(OWN_MONSTERS.search(s) for s in said):
				rules[m.group(1)] = "own_monsters"
		value = card.functions.get(m.group(1), "") if m else ""
		if re.search(r"\bGetLP\((?:1(?=\))|1-)", value) and not re.search(r"GetBaseAttack|return \d{2,}|GetLabel", value):
			# "gains ATK equal to the difference" in LP
			rules[m.group(1)] = "sum"
			if limit := re.search(r"\(max\. (\d+)\)", card.text):
				rules["max"] = limit.group(1)
	# "during the End Phase of this turn, destroy all monsters your opponent controls": about the opponent of the effect,
	# or one chosen in that phase if nothing before was about one
	for effect in card.effects:
		m = re.fullmatch(r"s\.(\w+)", effect.get("Operation", ""))
		if not m or "CONTINUOUS" in effect.get("Type", ""):
			continue
		op = opponent_by_name(card.body(m.group(1)))
		before = re.search(r"\brp[=~]=(?:1-)?tp\b", card.of(effect, "Condition")) or "affects" in opponent_uses(op + card.of(effect, "Condition") + choosing(opponent_by_name(card.of(effect, "Target"))))
		for name in delayed_functions(card, m.group(1)):
			if rules.get(name) in (None, "apart", "noted") and rules.get(m.group(1)) in (None, "activation"):
				rules[name] = "chosen" if before else "one"
	# "Fusion Summon ..., then, you can destroy cards your opponent controls": the helper files run the operation
	for name in re.findall(r"\bstage2=s\.(\w+)", card.source):
		if rules.get(name) is None and "affects" in opponent_uses(opponent_by_name(card.body(name))) and YOURS.search(card.text):
			if later_part(card.text) != "then":
				rules["summon"] = "activation"
			else:
				rules["summon"] = "look_ahead"
	if "Effect.CreateMysteruneQPEffect(" in card.source and later_part(card.text) == "then":
		rules["summon"] = "look_ahead"
	# "Set 1 card, then you can negate ...", and the script doesn't separate the parts
	asks = [name for name, rule in rules.items() if rule == "activation" and name != "summon"]
	if len(asks) == 1 and "one" not in rules.values() and later_part(card.text) == "then":
		rules[asks[0]] = "one"
	if not re.search(r"\bexactly 2\b", card.text, re.I):
		for effect in card.effects:
			name = re.fullmatch(r"s\.(\w+)", effect.get("Condition", ""))
			if name and BOTH_FIELD_ZONES.search(card.functions.get(name.group(1), "")):
				rules.setdefault(name.group(1), "two_or_more")
	if DURING_THEIRS.search(card.text):
		for effect in card.effects:
			name = re.fullmatch(r"s\.(\w+)", effect.get("Condition", ""))
			if name and NOT_MINE.search(card.functions.get(name.group(1), "")):
				rules.setdefault(name.group(1), "in_their_turn")
	if OWN_TURN.search(card.text) and any_turn_count(card.source):
		rules["turns"] = "own"
	elif any_turn_count(card.source) and (m := THEIR_TURN.search(card.text)):
		rules["controller_turns" if "controller" in m[0] else "opponent_turns"] = "own"
	if (OWN_TURN.search(card.text) or re.search(r"\byour (?:\d\w\w|second|third) (?:Draw|Standby|End) Phase", card.text)) and OWN_TURN_NUMBER.search(card.source):
		rules["turn_number"] = "own"
	if re.search(r"\bopponent's first [^.:;]*\bresolves\b", card.text) and any(
			"CONTINUOUS" in e.get("Type", "") and e.get("Code") == "EVENT_CHAIN_SOLVING" for e in card.effects):
		rules["resolving"] = "first_of_each"
	keys = set(re.findall(r"\bs\[([^\]]+)\]", card.source))
	if keys and all(k.isdigit() for k in keys):
		# numbered values of the script, not one value for each player
		rules["shared"] = "shared"
		if m := re.search(r"\bs\[(\d)\]=(?:ep|rp|tp|1-tp)\b", card.source):
			rules["player_slot"] = m.group(1)
	if EACH_FIELD.search(card.text):
		for effect in card.effects:
			for name in field_functions(card, effect):
				rules[name] = "fields"
	if is_mixed(card) and "fields" not in rules.values():
		rules["mixed"] = "one"
	if fixed := CORRECTIONS.get(card.code):
		rules.update(fixed)
		rules = {n: r for n, r in rules.items() if r}
		notes = [n for n in notes if n.split(":")[0] not in fixed]
	notes = [n for n in notes if rules.get(n.split(":")[0]) != "alone"]
	return rules, notes


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--scripts", type=Path, required=True)
	ap.add_argument("--cdb", type=Path, action="append", default=[])
	ap.add_argument("--out", type=Path, default=ROOT / "ocgcore/seat_rules.lua")
	ap.add_argument("--report", type=Path)
	ap.add_argument("--show", type=int, action="append")
	args = ap.parse_args()
	texts = {}
	for f in args.cdb:
		with sqlite3.connect(f) as db:
			texts.update(db.execute("select id, desc from texts"))
	lines, report, count = [], [], Counter()
	files = sorted(args.scripts.glob("c*.lua"), key=lambda f: int(re.sub(r"\D", "", f.stem) or 0))
	for f in files:
		if not f.stem[1:].isdigit():
			continue
		code = int(f.stem[1:])
		if args.show and code not in args.show:
			continue
		rules, notes = classify(Card(code, f.read_text(encoding="utf-8", errors="replace"), texts.get(code)))
		if args.show:
			print(code, rules, notes)
			continue
		count.update(rules.values())
		if rules:
			lines.append(f"R[{code}]={{{','.join(f'{k}={chr(34)}{v}{chr(34)}' for k, v in sorted(rules.items()))}}}")
		report += [f"{code}\t{n}" for n in notes]
	if args.show:
		return 0
	args.out.write_text("-- Generated by tools/seat_rules.py from the card databases and scripts. Don't edit.\n"
	                    "local R=Seat.Rules\n" + "\n".join(lines) + "\n", encoding="utf-8", newline="\n")
	if args.report:
		args.report.write_text("\n".join(report) + "\n", encoding="utf-8", newline="\n")
	print(f"{len(files)} scripts, {len(lines)} cards with rules: {dict(count)}; {len(report)} to look at")
	return 0


if __name__ == "__main__":
	sys.exit(main())

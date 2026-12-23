"""Rules that write the Domain text of a card, sentence by sentence.

Each rule files what it wrote under a group ("later part", "protection (every opponent)" ...), so cards with
similar effects can be read and ruled together: `domain_text.py groups`.
"""

import re

SENTENCE = re.compile(r"(?<=[.])(\s+)(?=[A-Z(●\x01])|(\r?\n)")
DECIDES = re.compile(r"\byour opponent (?:randomly )?(?:chooses|picks|selects|adds)\b", re.I)


class NeedsReading(Exception):
	"""The rules can't write this text with certainty."""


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


OPP = r"(?:[Yy]our|[Tt]he) opponent\b(?!s)"
YOURS = re.compile(OPP)


def cap(m, new):
	return new[0].upper() + new[1:] if m[0][0].isupper() else new


def one(s, first="an opponent", rest="that opponent"):
	"""The first "your opponent" becomes `first`, the others `rest`."""
	n = [0]

	def f(m):
		n[0] += 1
		return cap(m, first if n[0] == 1 else rest)

	return YOURS.sub(f, s)


VERB = r"(?:controls|takes|has|pays|discards|skips|draws|plays|activates|adds|owns|gains|loses|sends|is|was|does|banishes|receives|chooses|selects|shuffles|returns|places|reveals|destroys|Summons|inflicts|declares|uses|wins|moves|keeps|conducts|applies|Sets|Tributes|picks|shows|calls|equips|attacks|excavates|detaches|makes|guesses|rolls|tosses)"
IRREGULAR = {
	"has": "have",
	"is": "are",
	"was": "were",
	"does": "do",
	"applies": "apply",
	"banishes": "banish",
	"tosses": "toss",
	"discharges": "discharge",
}


def plural_verbs(s):
	f = lambda m: m[1] + IRREGULAR.get(m[2], m[2][:-1])
	s = re.sub(
		r"\b([Yy]our opponents (?:(?:currently|also|then|randomly|either|only|immediately|Normal|Special|or|and) ){0,3})("
		+ VERB
		+ r")\b",
		f,
		s,
	)
	return s


def every(s):
	""" "your opponents", with the verbs in the plural."""
	s = re.sub(r"\b(attacks?) " + OPP + r"('s (?:LP|Life Points))? directly", r"\1 an opponent\2 directly", s)
	s = re.sub(
		r"(\b(?:select|destroy|banish|return|target|send|negate|change|take control of|look at|discard) (?:up to )?(?:1|2|3)(?: random)?(?: [\w/-]+){1,5}) "
		+ OPP
		+ " controls",
		r"\1 an opponent controls",
		s,
		flags=re.I,
	)
	s = re.sub(
		r"\b((?:inflicts?|inflicted) to) " + OPP + r"(?=[^.;]*\b(?:is|becomes|doubled|halved))", r"\1 an opponent", s
	)
	s = re.sub(
		r"\b([Dd]uring|[Ii]n) " + OPP + r"'s (?=(?:next )?(?:turn|[A-Z]\w+ (?:Phase|Step)))", r"\1 an opponent's ", s
	)
	s = re.sub(OPP + r"'s\b", lambda m: cap(m, "your opponents'"), s)
	return plural_verbs(YOURS.sub(lambda m: cap(m, "your opponents"), s))


QUICK = re.compile(r"Quick Effect|either player's|opponent's (turn|Main|Battle)", re.I)
DURATION = re.compile(
	r"(until (?:the end of )?|for the duration of )(your|the) opponent's (next )?(turn|End Phase|Standby Phase|Battle Phase)\b"
)
CONTINUES = re.compile(
	r"^(Then\b|The (?:banished|targeted|destroyed|returned) |For (?:a|each|every)\b|Change|Switch|Equip (?:it|that)|Take|If (?:you do|they do|it (?:is|was|does)|you (?:call|guess|win|banish|chose|used|destroy)|that|not|the|its?\b|all|any|both|either|at least|a card|Heads|Tails)|When you do|After (?:that|this)|These |They |It |That |Those |Otherwise|Also\b|Inflict|Destroy|Look|Send|Return|Banish|Remove|Add|Negate|Special Summon|Discard|Shuffle|Draw|Give|Your opponent (?:then|randomly|selects|chooses|discards|draws|adds|Special|can )|Apply|For the rest|During the End|During your|Until|This turn)"
)
I = re.I
YOUR_CHOICE = " (your choice, if more than 1)"
that = lambda s: one(s, "that opponent")


class Card:
	"""What the sentences before this one said: `named` = an opponent is already involved."""

	def __init__(c, kind):
		c.kind = kind
		c.monster = not kind & 6
		c.lasting = bool(kind & 0xE0000)
		c.out = []
		c.start = None
		c.named = False
		c.menu = None
		c.menunamed = False
		c.byhead = False
		c.newline = False
		c.first = True
		c.groups = []
		c.head = None
		c.prev = ""
		c.condnamed = False
		c.intro = ""


def norm(s):
	"""Player words that don't depend on the sentence."""
	lk = lambda n: (lambda m: like(m, n))
	s = re.sub(r"\bneither player\b", lk("no player"), s, flags=I)
	s = re.sub(r"\beither player\b", lk("any player"), s, flags=I)
	s = re.sub(r"\bboth players\b", lk("all players"), s, flags=I)
	s = re.sub(r"\beither (field|GY|Graveyard|side|Pendulum)", r"any \1", s)
	s = re.sub(r"\beither of the Graveyards", r"any Graveyard", s)
	s = re.sub(r"\bboth (GYs|Graveyards|Field Zones|sides)", r"all \1", s)
	s = re.sub(r"\bthe other player (cannot)", r"the other players \1", s)
	s = re.sub(r"\b[Yy]our opponent wins the (Duel|Match)", lambda m: like(m, "you lose the " + m[1]), s)
	return re.sub(
		r"(piercing battle damage|inflict the difference as Battle Damage) to your opponent\b(?:'s Life Points)?",
		r"\1",
		s,
		flags=I,
	)


SEVERAL_FIELDS = re.compile(
	r"\b1 (?:on|to) each field|equal number of cards on each|each other's hand|control of those monsters with each other|\bthe other player\b(?! cannot)|(?:any|all) sides?\b.*Normal Summon|all players' fields",
	I,
)
STATE = re.compile(
	r"opponents? (?:currently )?(?:has|have|controls?)\b(?!.*(?:is|are|would be) (?:destroyed|changed|flipped))|opponent's (?:LP|Life|hand|GY|Spell|Extra)|\bthis turn\b",
	I,
)


def qualify(head, body):
	"""several opponents can meet the condition, and something is then done to one of them without a target"""
	if not re.search(r"\bthat opponent", body):
		return head
	if re.search(r"\btarget(?:ing)? [^;:]*that opponent", body, I):
		return head
	ev = re.search(r"\(s\)[^,:]*(?:sent|to) [^,:]*an opponent's", head)
	if (STATE.search(head) or ev) and not re.search(
		r"\b(?:when|each time) an opponent (?:activ|declar)|\b(?:is|was|are) activated (?:on|in)", head, I
	):
		m = re.search(r"\b(?:an|that) opponent('s (?:LP|Life Points|hand|GY|Graveyard|Extra Deck|field))?", head, I)
		if (
			m
			and not head[m.end() :].startswith("'s")
			and not re.match(
				r" (?:currently )?controls?(?:\(s\))? (?:activ|declar|is |are |in )|[^,]*(?:activates its|activated|declares|with an effect)",
				head[m.end() :],
			)
		):
			return head[: m.end()] + YOUR_CHOICE + head[m.end() :]
	return head


def durations(s, c, named):
	""" "Until the end of your opponent's turn": the opponent involved, otherwise the next one to play."""

	def f(m):
		if named:
			return m[1] + "that opponent's " + (m[3] or "") + m[4]
		extra = ""
		if (
			not m[3]
			and not re.search(r"^\W*(Once per turn, )?During your ", c.head or "")
			and (
				QUICK.search((c.head or "") + s)
				or c.kind & 4
				or c.kind & 0x10000
				or re.search(r"\b(If|When)\b", c.head or "")
			)
		):
			extra = " (or this turn, if it is an opponent's)"
		return m[1] + "the next opponent's " + m[4] + extra

	return DURATION.sub(f, s)


SHIELD = re.compile(
	OPP
	+ r" cannot (?:(?:activate|respond)[^,.;]*(?:in response|\bto this|to (?:the|that) (?:activation|effect)))|"
	+ OPP
	+ r" cannot chain",
	I,
)
IN_RESPONSE = re.compile(r"[Ii]n response to (?:this|the|that) [^,;.]*(?:activation|effect), $")
BATTLE = re.compile(
	r"(?:\bif (?:it|this card|that monster|a[^,]*monster[^,]*) (?:attacks|battles)|\bwhen (?:it|this card|that|your|a)[^,]* (?:attacks|declares an attack|battles))[^,;.]*, $",
	I,
)
LOCKS = re.compile(OPP + r"(?:'s)?(?: [\w-]+){0,3} (?:cannot|can only|must)\b", I)


def plural_at(s, m):
	seg = s[m.start() :]
	n = YOURS.search(seg, m.end() - m.start())
	cut = n.start() if n else len(seg)
	return s[: m.start()] + every(seg[:cut]) + seg[cut:]


CLAUSE = re.compile(r"[.;](?=\s|$)|\x03")


def shield(s, c):
	"""protections of your cards work against every opponent (manual p. 18: Rune-Eyes, Dark Magic Expanded, Borreload,
	Tyranno), unless the activation requires an opponent"""
	if c.byhead:
		return s
	pos = 0
	while True:
		m = YOURS.search(s, pos)
		if not m:
			return s
		b = CLAUSE.split(s[: m.start()])[-1]
		a = CLAUSE.split(s[m.end() :])[0]
		ok = (
			re.search(
				r"\b(?:unaffected by|cannot be [^,]*\bby|(?:is|are) not (?:destroyed|affected) by|cannot be [^,]*\bby [^,]*(?: or|, or))\b(?: [\w-]+){0,4} ?$",
				b,
			)
			and a.startswith("'s")
			or re.match(
				r"(?:'s (?:monsters|cards)(?: and effects)?)? cannot (?:target\b(?! an? (?:other|different))|chain\b|respond\b)",
				a,
			)
			or re.match(
				r" cannot (?:activate|use)[^;]*(?:in response|to th(?:is|at|e) (?:card|effect|activation)|\b(?:when|if) (?:a|an|your|this|it|that|the|\x01)[^,;]*(?:Summon|attack|battle|activat|target)|until (?:the end of |after )the Damage Step)",
				a,
			)
			and not re.search(r"\bwhen (?:that|an) opponent", a)
			or a.startswith(" cannot activate")
			and (
				BATTLE.search(b)
				or IN_RESPONSE.search(b)
				or re.search(
					r"in response to [^,;]*, $|\b(?:when|if) (?:you |a monster is|your monster|a[^,]*you control|it|this card|that (?:monster|target)|the targeted|the equipped|\x01)[^,;]*(?:Summon|attack|battl|activat)[^,;]*, $",
					b,
				)
			)
			or re.match(r"(?:'s (?:monsters))? (?:currently )?(?:controls )?(?:[^,;]* )?cannot target", a)
			and re.search(r"(?:monsters|cards) $", b)
			or re.search(r"attack (?:all|every|each of the|each) (?:[\w-]+ )*(?:monsters? )?(?:that )?$", b)
			or re.match(r"'s (?:[\w/-]+ ){1,5}cannot be activated[^,;]*(?:Damage Step|in response)", a)
			or a.startswith("'s monsters")
			and re.search(r"attack all (?:of )?$", b)
		)
		if ok:
			s = plural_at(s, m)
			c.groups.append("protection (every opponent)")
			pos = m.start() + 8
		else:
			pos = m.end()


BATTLES = re.compile(
	r"\b(?:battle[sd]?|battling|attacks?|attacked|an attack (?:is )?declared|attack (?:involving|target))\b", I
)
NOT_ONLY_BATTLE = re.compile(
	r"battle or|or (?:by|is|if|when)\b|, or |or card eff|Battle Phase|\bcannot attack|can(?:not)? attack|direct attack position|or leaves|and/or",
	I,
)


NO_BATTLE = re.compile(
	r"\b(?:Battle Phase|Battle Step|Battle Damage|battle positions?|(?:Attack|Defense) Position)\b"
	r"|\(except during the Damage Step\)|\bexcept by battle",
	I,
)
# a battle that may be between two other players involves no opponent of yours
ANY_BATTLE = re.compile(
	r"\b(?:when|if) (?:a|any player's|\d) (?!(?:.*?\b(?:you control|your|this card|involving|equipped)\b))[^,:]*"
	r"(?:declares? an attack|destroyed by battle)",
	I,
)


def battle(h):
	"""The condition is a battle that involves you, and nothing else."""
	h = NO_BATTLE.sub("", h or "")
	if ANY_BATTLE.search(h):
		return False
	return bool(BATTLES.search(h)) and not NOT_ONLY_BATTLE.search(h)


DURING = re.compile(
	r"(\b(?:during|at the start of|at the end of) (?:the \w+ Phase of )?)(your|the) opponent's (next )?(turn|\w+ Phase)\b"
)


def resolve(body, c, head):
	"""resolution of an activated effect: (new body, 'act' if an opponent has to be declared on activation)"""
	if not YOURS.search(body):
		return body, None
	body = shield(body, c)
	if not YOURS.search(body):
		return body, None
	named = c.named
	if named:
		return that(body), None
	dd = DURING.sub("@", DURATION.sub("@", body))
	if DURING.search(body) and not YOURS.search(dd):
		c.groups.append("duration")
		return DURING.sub(lambda m: m[1] + "the next opponent's " + m[4], durations(body, c, False)), None
	# only durations are left
	if not YOURS.search(DURATION.sub("@", body)):
		c.groups.append("duration")
		return durations(body, c, False), None
	f = YOURS.search(DURATION.sub(lambda m: "@" * len(m[0]), body)).start()
	before = body[:f]
	rest = body[f:]
	if re.search(r"\b(?:target|targeting|select)\b[^;]*$", before, I) and (";" in rest or "select" in before.lower()):
		c.named = True
		return one(body), None
	# locks and shields given to your own card: every opponent
	cl = re.split(r"[;,:]| and | also ", before)[-1] + rest
	if re.search(
		r"in response to (?:this|the) (?:card|effect)'s activation|in response to this|cannot (?:activate|respond)[^.;]*(?:in response|when this)",
		rest,
		I,
	) and re.match(OPP + " (?:cannot)", rest):
		c.groups.append("continuous")
		return every(body), None
	if re.search(r"attack(?:s)? $", before) or re.match(OPP + r"(?:'s (?:LP|Life Points))? directly", rest):
		c.groups.append("attack")
		c.named = True
		return one(body, "an opponent"), None
	if re.search(r"attack all (?:the )?(?:face-up |Defense Position )?(?:monsters )?$", before):
		c.groups.append("attack")
		return every(body), None
	if re.search(r"damage (?:it|this card|they|that monster)? ?inflicts to $", before):
		c.groups.append("attack")
		return one(body), None
	if SHIELD.match(rest) or IN_RESPONSE.search(before):
		c.groups.append("protected from every opponent")
		return every(body), None
	if re.search(r"\beach time\b[^.;]*$", before, I):
		c.groups.append("lasting each time")
		cl = re.split(r"\beach time\b", before, flags=I)[-1]
		if "," in cl and re.search(r"\bopponent\b", cl):
			c.named = True
			return that(body), None
		if "," in cl:
			return (
				re.sub(
					"your opponents",
					"each opponent",
					re.sub(r"\byour opponents\b(?=[^.;]*)", "each opponent", OPP and YOURS.sub("each opponent", body)),
				),
				None,
			)
		c.named = True
		return one(body), None
	if (
		LOCKS.match(rest)
		or re.search(r"(?:monsters?|cards?|effects) $", before)
		and re.match(OPP + r" (?:currently )?controls[^.;]* (?:cannot|can only|must)\b", rest)
	):
		c.groups.append("LOCK")
	# conditions and comparisons inside the resolution
	if re.search(
		r"\b(?:if|while|when|than|unless)\b(?: only)? ?(?:all |any |the |that of |a monster |[\w-]+ ){0,12}$", before, I
	) or re.search(r"\b(?:lower|higher|more|less|fewer)\b[^.;]*\bthan $", before):
		c.groups.append("condition while resolving")
		after = re.split(r"\b(?:if|while|when|unless)\b", body[f:], 1)[0]
		tt = [m for m in re.finditer(r"\bthen\b,? ?", before)]
		if (
			tt
			and re.search(r"\bif $", before)
			and re.search(OPP + r"|\b(?:they|their|them)\b", (after.split(",", 1) + [""])[1])
			and ";" not in body[tt[-1].end() : f]
			and not re.search(r"\btarget\b", body[tt[-1].end() :], I)
		):
			p = tt[-1].end()
			c.named = True
			return body[:p] + "choose an opponent and " + that(body[p:]), None
		if not re.search(r"\bthan\b[^,;]*$", before) and (
			len(YOURS.findall(after)) > 1
			or re.search(
				r", (?:they|their|(?:destroy|send|banish|discard|inflict|take|return|look)\b[^.;]*\b(?:they|their|them)\b)",
				after,
			)
		):
			return that(body), "act"
		return one(body), None
	if DECIDES.search(body) and DECIDES.search(body).start() == f:
		c.groups.append("opponent decides")
		c.named = True
		return one(body), None
	lp = re.search(
		r"\bduring (?:the End Phase|(?:your|the) next (?:\w+ )?(?:Standby|End|Battle|Main) Phase|the next (?:Standby|End) Phase|your \d\w+ (?:Standby|End) Phase)[^,.;]*, (?=[^;.]*$)",
		before,
		I,
	)
	th = [m for m in re.finditer(r"\b[Tt]hen\b,?", before)]
	th = [m for m in th if ";" not in body[m.end() : f]]
	if lp and re.match(r"also\b", body[lp.end() :]):
		lp = None
	th = [m for m in th if not re.search(r"\btarget\b", body[m.end() : m.end() + 9])]
	if (lp or th) and not (lp and th and lp.start() < th[-1].start()):
		at = lp.end() if lp else th[-1].end()
		seg = body[at:f]
		yc = [m.end() for m in re.finditer(r"\byou can ", seg)]
		cm = [m.end() for m in re.finditer(r"^ ?(?:if|during|immediately|when)\b[^,]*, (?:immediately [^,]*, )?", seg)]
		p = at + (yc[-1] if yc else cm[-1] if cm else (1 if seg[:1] == " " else 0))
		c.groups.append("later part")
		c.named = True
		return body[:p] + "choose an opponent and " + that(body[p:]), None
	return that(body), "act"


def on_activation(text):
	"""put 'target an opponent' before the colon (or before a text without one)"""
	if "target an opponent" in text.lower():
		return text
	m = [x.start() for x in re.finditer(r":(?=\s+[A-Z●\x01(])", text)]
	m = [
		x
		for x in m
		if not re.match(r"\s*(?:●(?! ?(?:If|When|During|Once|Twice|At|Each|Up to)\b)[^:.;]{0,60}|FLIP)$", text[:x])
	]
	if m:
		h, b = text[: m[0]], text[m[0] + 1 :]
		opt = re.match(r"\s*You can (?!activate this effect)", b)
		if re.search(r"\byou can$", h):
			return h + " target an opponent:" + b
		if opt:
			b = " " + b[opt.end()].upper() + b[opt.end() + 1 :]
			return h + ", you can target an opponent:" + b
		return h + ", target an opponent:" + b
	lab = re.match(r"\s*● ?[^:.;]{1,60}(?=:\s)", text)
	if (
		lab
		and "(Quick" not in lab[0]
		and not re.search(r":(?=\s+[A-Z\x01(])", text[lab.end() + 1 :])
		and not re.match(r"\s*● ?(?:If|When|During|Once)\b", lab[0])
	):
		rest = text[lab.end() + 1 :].lstrip()
		opt = re.match(r"You can ", rest)
		if opt:
			rest = rest[opt.end() :]
		return lab[0] + (", you can" if opt else ",") + " target an opponent: " + rest[0].upper() + rest[1:]
	m = re.match(r"(\s*(?:\([^)]*\) )?(?:● ?)?(?:[\w, -]{0,30}: )?(?:FLIP: )?)(.*)", text, re.S)
	pre, b = m[1], m[2]
	m = (
		re.match(
			r"((?:(?:Once|Twice|Up to twice) per turn|(?:During|If|When|While|At|After|By|Once)\b[^.;]*?), )(you can (?:also )?)?(?=\w|\x01)",
			b,
			I,
		)
		if re.match(r"(?:Once|Twice|Up|During|If|When|While|At|After|By)\b", b)
		else None
	)
	if m:
		# the last comma before the main clause
		h, x = split_main(b)
		opt = re.match(r"you can (?:also )?", x, I)
		if opt:
			x = x[opt.end() :]
		return pre + h + (" you can" if opt else "") + " target an opponent: " + x[0].upper() + x[1:]
	opt = re.match(r"You can (?:also )?", b)
	if opt:
		b = b[opt.end() :]
		return pre + "You can target an opponent: " + b[0].upper() + b[1:]
	return pre + "Target an opponent: " + b


MAIN_CLAUSE = re.compile(
	r", (?=(?:you can|inflict|destroy|look|send|return|your opponent|that opponent|banish|discard|change|gain|draw|take|place|negate|all |this card|toss|roll|special summon|select|double|halve|skip|both|switch|the |it |remove|reveal|make|put|pick|pay|each|monsters|any|give|equip|reduce|decrease|increase|that monster|1 ))",
	I,
)


def split_main(b):
	"""(condition with its comma, main clause)"""
	ms = list(MAIN_CLAUSE.finditer(b))
	yc = [m for m in ms if b[m.end() :].lower().startswith("you can")]
	m = yc[0] if yc else ms[0] if ms else None
	if not m:
		i = b.index(", ")
		return b[: i + 1], b[i + 2 :]
	return b[: m.start() + 1], b[m.end() :]


def condition(h):
	"""The part before the colon."""
	h = (
		re.sub(r"(?<=[^:]) during (?:your|the) opponent's turn", " during an opponent's turn", h)
		if len(YOURS.findall(h)) > 1
		else h
	)
	ps = re.split(r"((?:, | )or (?=when|if|during |an opponent|your opponent|the opponent))", h)
	if len(ps) > 1 and not re.match(r"your opponent's Battle|the opponent's Battle", ps[2]):
		return "".join(one(p) for p in ps)
	return one(h)


def sentence(s, c, idx):
	"""One sentence or bullet; `c` remembers the ones before it."""
	bullet = s.startswith("●")
	if SEVERAL_FIELDS.search(s):
		c.groups.append("several fields")
		raise NeedsReading("several fields")
	lb = re.match(r"● ?(?:Your opponent|You|The opponent)(?=:)", s)
	if lb:
		c.groups.append("depends on who controls it")
		body = s[lb.end() :]
		return re.sub(OPP, "An opponent", lb[0]) + (one(body) if "You" == lb[0][-3:] else that(body))
	colon = [m.start() for m in re.finditer(r":(?=\s+[A-Z\x01])", s)]
	if (
		colon
		and re.match(r"●(?! ?(?:If|When|During|Once|Twice|At|Each|Up to)\b)[^:.;]{0,60}$", s[: colon[-1]])
		and "(Quick" not in s[: colon[-1]]
	):
		colon = []  # "● Heads: ..."
	if not bullet and not re.match(r"(?:\([^)]*\) )?You can only (?:use|activate)|\(", s):
		c.menu = None
	if colon:
		x = colon[-1]
		head, body = s[:x], s[x + 1 :]
		c.start = idx
		c.named = False
		c.head = head
		he = re.search(
			r"\b(?:your|the|an|that) opponent\b(?!s)",
			DURATION.sub("@", head) if not re.search(r"\b[Dd]uring (?:your|the) opponent", head) else head,
			I,
		)
		head = condition(head)
		c.named = c.byhead = bool(he)
		if not he and battle(s[:x]) and YOURS.search(DURATION.sub("@", shield(body, c))):
			c.named = True
			c.groups.append("battle condition without the word opponent")
			he = True
		b, act = resolve(body, c, head)
		if he and ("that opponent" in b):
			c.groups.append("condition with an opponent")
		out = qualify(head, b) + ":" + b
		if act:
			out = on_activation(out)
			c.named = True
			c.groups.append("chosen on activation")
		c.menunamed = bool(he)
		c.menu = (
			"act"
			if re.search(r"activate (?:1|one|up to|either|any|the following|the appropriate)", body, I)
			or re.search(r"activate 1", head, I)
			else "res"
		)
		return out
	if re.match(
		r"(?:You can )?(?:only )?activate (?:this card )?only\b|You can only activate\b|You can activate this card|Activate this card only|Activate by\b",
		s,
		I,
	):
		named = bool(YOURS.search(s))
		out = one(s)
		if re.search(r";", s) and not c.monster and YOURS.search(s):
			a, b = s.split(";", 1)
			if YOURS.search(a):
				out = one(s)
			else:
				out = "Target an opponent: " + that(s)
		c.start = None
		c.cond = idx
		c.condnamed = named
		c.groups.append("old activation condition")
		c.head = s
		c.named = named
		return out
	lastS = not c.monster and not c.lasting
	if bullet:
		menu = c.menu
		solo = (
			re.search(
				r"gains? (?:this|these|the following)|with (?:this|the following|these) effect|additional effect|treated as an Effect|become an Effect|following effect\(s\) to|OR$",
				c.intro or "",
				I,
			)
			if hasattr(c, "intro")
			else False
		)
		txt = s[1:].lstrip()
		if solo or menu is None:
			return "● " + plain_sentence(txt, c, idx, True)
		sv = c.named
		if menu == "act":
			if re.match(r"(?:When|If|During) (?:your|the) opponent", txt):
				return "● " + plain_sentence(txt, c, idx, True)
			c.named = c.menunamed
			c.head = None
			b, act = resolve(txt, c, None)
			out = "● " + b
			if act:
				out = on_activation(out)
				c.groups.append("chosen on activation")
			c.named = False
			return out
		lm = re.match(r"([^:.;]{0,60}: )?(.*)", txt, re.S)
		if re.search(r"^(Each time|During (?:your|the turn|each)|If (?:your|an)|Once|When (?:your|an))", lm[2]):
			return "● " + (lm[1] or "") + plain_sentence(lm[2], c, idx, True)
		b, act = resolve(txt, c, None)
		if act:
			declare_before(c)
			c.named = True
		elif not sv and not DECIDES.search(txt):
			c.named = False
		return "● " + b
	c.intro = s
	if re.search(
		r"(?:activate|choose|apply|applies)\b.{0,40}\b(?:of these|of the following|of its effects|these effects|the following|the appropriate|this effect|1 effect|the effect)",
		s,
		I,
	):
		c.menu = (
			"act"
			if re.search(r"activate (?:1|one|up|the following|the appropriate) (?!of its effects by)", s, I)
			else "res"
		)
	# a sentence that goes on with the effect before it
	goes = (
		lastS
		and not c.first
		and c.start is not None
		and not re.match(r"(?:You can (?:banish|only)|If this card is in)", s)
	) or (
		CONTINUES.match(s)
		and c.start is not None
		and (
			c.monster is False
			or re.match(
				r"(Then|If you (?:do(?! not)|call|guess|used)|When you do|After|Otherwise|These|If (?:the result|Heads|Tails|it is|they)|Also|It\b|(?:Return|Destroy|Change|Switch|Give|Send|Equip|Add|Take) (?:it|that|them|those|control of (?:it|that))\b|That (?:monster|card)|The (?:banished|targeted|destroyed|returned) |For (?:a|each|every|the rest)\b)",
				s,
			)
		)
	)
	if goes and c.monster and c.newline and not bullet:
		goes = False
	if goes:
		s = shield(s, c)
		if c.named:
			c.groups.append("goes on with the same opponent")
			return that(s)
		if re.match(r"(?:Monsters|All (?:face-up )?monsters) " + OPP + " control", s) and not lastS:
			return every(s)
		b, act = resolve(s, c, c.head)
		if act:
			declare_before(c)
			c.named = True
			c.groups.append("chosen on activation")
		return b
	if re.match(r"(?:During the turn in which|This card can only be activated)", s) and YOURS.search(s):
		return plain_sentence(s, c, idx, False)
	if (
		lastS
		and YOURS.search(s)
		and (
			c.first
			or c.start is None
			and not re.match(
				r"(?:You can (?:also )?activate|If [^,]*, you can (?:also )?activate|While |As long|Each time|Must)", s
			)
		)
	):
		c.start = idx
		c.head = None
		c.named = c.byhead = c.condnamed
		b, act = resolve(s, c, None)
		if act and not re.match("Equip only", s):
			b = on_activation(b)
			c.named = True
			c.groups.append("chosen on activation")
		elif act:
			b = one(s)
			c.named = True
		return b
	return plain_sentence(s, c, idx, False)


def declare_before(c):
	j = c.start
	if j is None or j >= len(c.out):
		raise NeedsReading("no start of the effect")
	c.out[j] = on_activation(c.out[j])


OLD_ACTIVATION = re.compile(
	r"(?:^|, )(?:you can (?!attack|only|also (?:use|Xyz|Link|Synchro|Fusion)|(?:Special|Normal|Tribute|Set|Xyz|Link|Synchro|Fusion) Summon|use|treat|choose)|(?:you must )?(?:inflict|destroy|look at|send|return|discard|halve|change|banish|select|remove|shuffle|draw|special summon|add|give|make|reveal|excavate|toss|roll|skip|negate|place)\b)",
	I,
)


def plain_sentence(s, c, idx, bullet):
	"""A sentence without a colon: a continuous effect, a summoning condition or an old text."""
	"""a sentence without a colon that stands alone"""
	if not YOURS.search(s):
		if re.match("Equip only", s):
			return s
		if OLD_ACTIVATION.search(s) or (
			not c.monster
			and not c.lasting
			and c.start is None
			and not re.match(
				r"\(|You can only|You can (?:also )?activate|If [^,]*, you can (?:also )?activate|Must|This card can only|Activate|During the turn you",
				s,
			)
		):
			c.start = idx
			c.head = s
			c.named = False
		return s
	c.named = c.byhead = False
	c.newline = False
	c.head = s
	s = shield(s, c)
	if (
		re.search(r"you can (?:also )?(?:Normal|Special) Summon this card\b", s)
		and YOURS.search(s)
		and not YOURS.search(s[re.search(r"you can (?:also )?(?:Normal|Special) Summon this card", s).end() :])
		and ":" not in s
	):
		c.groups.append("Summoning procedure")
		return one(s)
	if not YOURS.search(s):
		if OLD_ACTIVATION.search(s):
			c.start = idx
		return s
	G = c.groups.append
	pm = re.match(r"(\((?:[^()]|\([^)]*\))*\) |[^()]*[^(]\) )(?=[A-Z])(.+)", s, re.S)
	if pm and not YOURS.search(pm[1]):
		return pm[1] + plain_sentence(pm[2], c, idx, bullet)
	if (
		bullet
		and (w := re.match(r"((?:While|If)[^:.;]*: )(.+)", s, re.S))
		and not YOURS.search(w[1])
		and w[1].startswith("While")
	):
		return w[1] + plain_sentence(w[2], c, idx, bullet)
	if not YOURS.search(DURATION.sub("@", s)):
		G("duration")
		return durations(s, c, False)
	if re.search(r"\b(?:than|between your LP and)\b[^,.;]*" + OPP, s) and re.search(r"\bdifference|deficit", s):
		G("LP or card difference (adds up)")
		return one(s)
	# each time / while / continuous
	ev = re.search(
		r"\b(?:[Ee]ach time|[Ww]hen|[Ww]henever|[Ii]f|[Aa]fter|[Ww]hile|[Aa]s long as)\b[^,;]*?(?:[Yy]our|[Tt]he|[Aa]n) opponent\b(?!s)",
		s,
	)
	ig = re.match(
		r"(?:\([^)]*\) )?(?:(?:Once|Twice|Up to \w+) per turn(?: during [^,]*)?, )?(?:(?:During|While|If|When|At|By|After)\b[^;]*?, )?you can (?!attack|only|also (?:use|Xyz|Link|Synchro|Fusion)|(?:also )?(?:Special|Normal|Tribute|Set|Xyz|Link|Synchro|Fusion) Summon|use|treat|choose the|Tribute Summon)",
		s,
		I,
	)
	if ev and (not ig or ev.start() < ig.end()):
		h = s[: ev.end()]
		state = re.search(
			r"(?:[Ww]hile|[Aa]s long as|[Ii]f) (?:only |the only cards |all monsters |any )?"
			+ OPP
			+ r"(?:'s (?:LP|hand|Life|field|GY))? ?(?:controls|has|have|currently|LP|is|are|only)?",
			h,
		)
		n = len(YOURS.findall(s))
		r = that(s) if re.search(r"\ban opponent\b", h[:-1] + "x") or re.search(r"\ban opponent$", h) else one(s)
		c.start = idx
		c.named = True
		if n == 1 and re.search(r"cannot be destroyed by " + OPP, s):
			return every(s)
		G("event of an opponent" if not state else "state of an opponent")
		if n > 1 and state and not re.search(r"Each time|While|As long", s) and OLD_ACTIVATION.search(s):
			a, b = split_main(s) if ", " in s else (s, "")
			r = one(a)
			b = that(b)
			r = qualify(r, b) + " " + b
		return r
	if (SHIELD.search(s) or re.match("In response", s)) and len(YOURS.findall(s)) == 1:
		G("continuous")
		return every(s)
	if re.search(r"\b[Ee]ach time\b|^\W*(?:While|As long as)\b", s) and not ig:
		r = re.sub(r"(damage) to " + OPP, r"\1 to each opponent", s)
		G("continuous")
		return every(r)
	if (
		re.search(r"(?:unaffected by|cannot be (?:targeted|destroyed)[^.;]*by) (?:[\w-]+ ){0,4}" + OPP + "'s", s, I)
		and len(YOURS.findall(s)) == 1
	):
		G("protected from every opponent")
		return every(s)
	if re.search(r"\b1 (?:face-up )?(?:monster|card) " + OPP + " controls loses", s) and not re.match(
		r"(?:Once per turn, )?you can", s, I
	):
		s = re.sub(OPP, "an opponent", s)
		return s
	if (
		(ig or re.match("This card can only be activated during", s))
		and ", " in s
		or re.match(r"During the turn in which", s)
	):
		h, b = split_main(s) if ", " in s else (s, "")
		if YOURS.search(DURATION.sub("@", h)) and re.match(r"\W*(?:During|If|When|Once|At|After|This)", h):
			c.start = idx
			c.named = c.byhead = True
			G("condition with an opponent")
			b2 = that(b)
			return qualify(one(h), b2) + (" " + b2 if b else "")
	fx = [
		(r"(attacks?|attacked|attacking) " + OPP + r"('s (?:LP|Life Points))? directly", r"\1 an opponent\2 directly"),
		(r"(damage (?:[\w\x01\x02\" -]+ )?(?:inflicts?|inflicted)(?: this way)? to) " + OPP, r"\1 an opponent"),
		(r"([Dd]amage) " + OPP + " takes", r"\1 an opponent takes"),
		(r"(also inflicted to) " + OPP, r"\1 each opponent"),
		(r"(does not prevent) " + OPP, r"\1 your opponents"),
	]
	t = s
	for a, b in fx:
		t = re.sub(a, b, t)
	if t != s and not YOURS.search(t):
		G("attack")
		return t
	s = t
	if (
		re.search(
			r"Must (?:first )?be |^You can (?:also )?(?:Special|Normal|Tribute|Set|Xyz|Link|Synchro|Fusion) |Equip only|cannot be (?:Normal|Special)|\bto Special Summon this card|you can (?:also )?(?:Special|Normal|Tribute|Xyz|Link|Synchro|Fusion) Summon|as (?:\w+ )?[Mm]aterial",
			s[: YOURS.search(s).end() + 40].split(";")[0],
		)
		and YOURS.search(s.split(";")[0])
		and not re.search(r"^All|^Monsters|inflict", s)
	):
		G("Summoning procedure")
		return one(s)
	if re.search(r"(?<!attack )\b(?:target(?:ing)?|select)\b[^;]*$", s[: YOURS.search(s).start()], I) and not re.search(
		r"cannot", s[: YOURS.search(s).start()]
	):
		G("the target fixes the opponent")
		c.start = idx
		c.named = True
		return one(s)
	if DECIDES.search(s) and DECIDES.search(s).start() == YOURS.search(s).start() and not ig:
		G("opponent decides")
		return one(s)
	if re.match(r"When [^,]*Summoned[^,]*, " + OPP + " cannot", s):
		c.named = True
		c.start = idx
		return on_activation(that(s))
	m = re.match(r"(?:\([^)]*\) )?(?:When|If|At|After|During|Once per turn, when|Once per turn, if)\b", s)
	trig = (
		m
		and ", " in s
		and re.search(
			r", (?:you can )?(?:inflict|destroy|look at|send|return|discard|halve|change|banish|take|remove|shuffle|special summon|give|place|put|reveal|excavate|increase|decrease|make|choose|skip|equip|"
			+ OPP
			+ r" (?:discards|draws|skips|sends|loses|must|selects|cannot conduct))",
			s,
			I,
		)
	)
	if (
		ig
		or trig
		or (re.match(r"By ", s))
		or re.match(
			r"(?:Inflict|Destroy|Look|Send|Return|Banish|Discard|Skip|Halve|Change|Take|Special Summon|Negate the (?:battle|activation))\b",
			s,
		)
		and not re.search("each time", s)
	):
		c.start = idx
		if DECIDES.search(s) and DECIDES.search(s).start() == YOURS.search(s).start():
			G("opponent decides")
			return one(s)
		if ";" in s and YOURS.search(s.split(";")[0]):
			c.named = True
			G("cost with an opponent's card")
			return one(s)
		if ", " in s and re.match(r"(?:\([^)]*\) )?(?:When|If|At|After)", s):
			h0 = split_main(s)[0]
			if battle(h0) and not YOURS.search(h0):
				G("battle condition without the word opponent")
				c.named = True
				return that(s)
		b, act = resolve(s, c, None)
		if act:
			b = on_activation(b)
			c.named = True
			G("chosen on activation")
		return b
	if re.search(r"\b(?:than|if|while|unless|when) [^.;]*" + OPP, s):
		G("state of an opponent")
		return one(s)
	G("continuous")
	s = re.sub(r"(damage) to " + OPP, r"\1 to each opponent", s)
	return every(s)


# the damage goes to the opponent of that battle, like every other result of a battle
REFLECTED = re.compile(
	OPP + r" takes? any battle damage you would have taken from [^.;]*|"
	r"\bbattle damage you take from [^.;]*(?:inflicted|damage) to " + OPP, re.I)


def by_group(text, kind):
	masked, names = mask(text)
	c = Card(kind)
	for p in [p for p in SENTENCE.split(masked) if p]:
		if not p.strip():
			c.out.append(p)
			c.newline = c.newline or "\n" in p
			continue
		q = norm(p)
		if REFLECTED.search(q):
			q = REFLECTED.sub(lambda m: YOURS.sub(lambda o: like(o, "that opponent"), m[0]), q)
			c.groups.append("reflected battle damage (the opponent battled)")
		r = sentence(q, c, len(c.out))
		c.out.append(r)
		c.first = c.first and bool(re.match(r"\(|Activate only|You can only activate|\x01? ?\d", p))
		c.prev = p
		c.newline = False
	return unmask("".join(c.out), names), c.groups

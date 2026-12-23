#!/usr/bin/env python3
"""Turns the Domain texts of tools/domain_text into card descriptions for ygocarder.

  python3 tools/domain_images/cards.py --cdb cards.cdb --out jobs.json [PASSCODE ...]

Without passcodes: every card whose text changes for 3 and 4 players. Each job has a fingerprint of all that is
drawn, so that draw.mjs only draws again the cards that changed.
"""
import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "domain_text"))
from domain_text import Texts  # noqa: E402

LOOK = 1  # raise it when draw.tsx or this file changes the look of every card

MONSTER, SPELL, TRAP, NORMAL, EFFECT, FUSION, RITUAL = 0x1, 0x2, 0x4, 0x10, 0x20, 0x40, 0x80
TOKEN, QUICKPLAY, CONTINUOUS, EQUIP, FIELD, COUNTER = 0x4000, 0x10000, 0x20000, 0x40000, 0x80000, 0x100000
SYNCHRO, XYZ, PENDULUM, LINK = 0x2000, 0x800000, 0x1000000, 0x4000000
SUMMON = ((RITUAL, "ritual"), (FUSION, "fusion"), (SYNCHRO, "synchro"), (XYZ, "xyz"), (LINK, "link"))
ABILITY = ((0x200, "Spirit"), (0x400, "Union"), (0x800, "Gemini"), (0x200000, "Flip"), (0x400000, "Toon"),
           (0x1000, "Tuner"))
ICON = ((QUICKPLAY, "QUICK-PLAY"), (CONTINUOUS, "CONTINUOUS"), (EQUIP, "EQUIP"), (FIELD, "FIELD"),
        (COUNTER, "COUNTER"), (RITUAL, "RITUAL"))
ATTRIBUTE = {1: "EARTH", 2: "WATER", 4: "FIRE", 8: "WIND", 16: "LIGHT", 32: "DARK", 64: "DIVINE"}
RACE = ("Warrior", "Spellcaster", "Fairy", "Fiend", "Zombie", "Machine", "Aqua", "Pyro", "Rock", "Winged Beast",
        "Plant", "Insect", "Thunder", "Dragon", "Beast", "Beast-Warrior", "Dinosaur", "Fish", "Sea Serpent",
        "Reptile", "Psychic", "Divine-Beast", "Creator God", "Wyrm", "Cyberse", "Illusion")
# bits of the database -> ygocarder's arrows, numbered from the top left
ARROWS = ((0x40, "1"), (0x80, "2"), (0x100, "3"), (0x8, "4"), (0x20, "6"), (0x1, "7"), (0x2, "8"), (0x4, "9"))
GODS = {10000000: "obelisk", 10000010: "ra", 10000020: "osiris"}
# lines after which the bracket syntax would squeeze the materials too much
LONG_MATERIALS = 90

HEADER = re.compile(r"\[ Pendulum Effect \]\s*(.*?)\s*-{5,}\s*\[ (?:Monster Effect|Flavor Text) \]\s*(.*)", re.S)
UNOFFICIAL = re.compile(r"\n+\* ?The above text is unofficial.*", re.S)


def pic_name(passcode, text):
	"""<passcode>-<FNV-1a of the Domain text>, as in ImageDownloader::GetDomainPicName of the client"""
	value = 0x811c9dc5
	for byte in text.encode():
		value = (value ^ byte) * 0x01000193 & 0xffffffff
	return f"{passcode}-{value:08x}"


def stat(value):
	return "?" if value < 0 else str(value)


def describe(passcode, name, text, kind, atk, defense, level, race, attribute):
	text = UNOFFICIAL.sub("", text.replace("\r\n", "\n")).strip()
	card = {"name": name, "password": f"{passcode:08}", "effect": text, "setId": "DOMAIN"}
	if not kind & MONSTER:
		frame = "spell" if kind & SPELL else "trap"
		icon = next((i for bit, i in ICON if kind & bit), "NO ICON")
		return {**card, "frame": frame, "attribute": frame.upper(), "subFamily": icon, "atk": "", "def": "",
		        "typeAbility": [f"{frame.capitalize()} Card"]}
	summon = next((n for bit, n in SUMMON if kind & bit), None)
	frame = summon or ("token" if kind & TOKEN else "effect" if kind & EFFECT else "normal")
	types = [next((n for i, n in enumerate(RACE) if race >> i & 1), "?")]
	types += [summon.capitalize() if summon != "xyz" else "Xyz"] if summon else []
	types += ["Pendulum"] if kind & PENDULUM else []
	types += [n for bit, n in ABILITY if kind & bit]
	types += ["Token"] if kind & TOKEN else ["Effect"] if kind & EFFECT else ["Normal"] if kind & NORMAL else []
	card.update(frame=GODS.get(passcode, frame), attribute=ATTRIBUTE.get(attribute, "NONE"), typeAbility=types,
	            star=level & 0xff, atk=stat(atk), **{"def": stat(defense)})
	if kind & LINK:
		card.update(isLink=True, linkMap=[n for bit, n in ARROWS if defense & bit], linkRating=str(level & 0xff),
		            star=0, **{"def": ""})
	if kind & PENDULUM:
		parts = HEADER.fullmatch(text)
		if parts:
			card.update(pendulumEffect=parts[1], effect=parts[2])
		card.update(isPendulum=True, pendulumScaleBlue=str(level >> 24 & 0xff), pendulumScaleRed=str(level >> 16 & 0xff))
	materials, _, rest = card["effect"].partition("\n")
	if summon and summon != "ritual" and rest and len(materials) <= LONG_MATERIALS and not materials.startswith("["):
		card["effect"] = f"[{materials}]\n{rest}"
	return card


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("passcodes", nargs="*", type=int)
	ap.add_argument("--cdb", required=True)
	ap.add_argument("--out", required=True)
	a = ap.parse_args()
	texts = Texts(a.cdb)
	db = sqlite3.connect(f"file:{a.cdb}?mode=ro", uri=True)
	datas = {r[0]: r[1:] for r in db.execute("select id, type, atk, def, level, race, attribute from datas")}
	jobs = []
	for i in a.passcodes or sorted(texts.all()):
		name, old, _ = texts.cards[i]
		new, how = texts.new(i)
		if how not in ("rule", "edit") or new == old:
			if a.passcodes:
				print(f"{i} {name}: printed text kept, no image needed", file=sys.stderr)
			continue
		card = describe(i, name, new, *datas[i])
		mark = hashlib.sha256(json.dumps([LOOK, card], sort_keys=True).encode()).hexdigest()[:16]
		jobs.append({"id": i, "name": pic_name(i, new), "mark": mark, "card": card})
	Path(a.out).write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
	print(f"{len(jobs)} cards to draw")


if __name__ == "__main__":
	main()

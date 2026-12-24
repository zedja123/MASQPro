#!/usr/bin/env python3
"""Headless duels with 3 or 4 players (seats 0, 1, 6 and 7) for the multiplayer Domain tests.

Builds on duelsim.py of the CardScripts tools: same prompts and policies, but the duel is made
with OCG_CreateMultiplayerDuel, places can belong to any opponent, and the state is read with
the query functions of the engine instead of a two-player Lua probe.
"""
import ctypes as C
import os
import struct
import sys
from pathlib import Path

TOOLS = Path(os.environ.get("EDOPRO_TOOLS",
             Path(__file__).resolve().parents[3] / "CardScripts/.claude/skills/edopro-card-scripting/tools"))
sys.path.insert(0, str(TOOLS))
import duelsim  # noqa: E402
from duelsim import (DUEL_MODE_MR5, DUEL_PSEUDO_SHUFFLE, LOC, MSG, MSG_NAME, PROMPTS, Duel, Msg, Player, Policy,  # noqa: E402,F401
                     RandomPolicy, i32, lib, resp_cards, resp_idle)

SEATS = {2: (0, 1), 3: (0, 1, 6), 4: (0, 1, 6, 7), 5: (0, 1, 6, 7, 8)}  # 5: only against a boss
SEATS_LUA = Path(__file__).resolve().parents[2] / "ocgcore/seats.lua"
DUEL_DOMAIN = 0x2000000000
QUERY_CODE, QUERY_POSITION, QUERY_OWNER = 0x1, 0x2, 0x40000
MSG_SELECT_OPPONENT = 212
MSG["SELECT_OPPONENT"] = MSG_SELECT_OPPONENT
MSG_NAME[MSG_SELECT_OPPONENT] = "SELECT_OPPONENT"
PROMPTS.add(MSG_SELECT_OPPONENT)
MSG_ELIMINATED = 213
MSG["ELIMINATED"] = MSG_ELIMINATED
MSG_NAME[MSG_ELIMINATED] = "ELIMINATED"


class MultiplayerOptions(C.Structure):
	_fields_ = [("players", C.c_uint32), ("team3", Player), ("team4", Player), ("team5", Player)]


class QueryInfo(C.Structure):
	_fields_ = [("flags", C.c_uint32), ("con", C.c_uint8), ("loc", C.c_uint32), ("seq", C.c_uint32),
	            ("overlay_seq", C.c_uint32)]


lib.OCG_CreateMultiplayerDuel.argtypes = [C.POINTER(C.c_void_p), C.POINTER(duelsim.DuelOptions),
                                          C.POINTER(MultiplayerOptions)]
lib.OCG_DuelRemovePlayer.argtypes = [C.c_void_p, C.c_uint8, C.c_uint8]
lib.OCG_DuelRemovePlayer.restype = C.c_int
lib.OCG_DuelQueryLocation.argtypes = [C.c_void_p, C.POINTER(C.c_uint32), C.POINTER(QueryInfo)]
lib.OCG_DuelQueryLocation.restype = C.c_void_p
lib.OCG_DuelQueryField.argtypes = [C.c_void_p, C.POINTER(C.c_uint32)]
lib.OCG_DuelQueryField.restype = C.c_void_p

# ---------------------------------------------------------------- prompts with more than one opponent
_decode, _opponent = duelsim.decode, {}


def decode(mtype, raw):
	m = _decode(mtype, raw)
	if mtype == MSG_SELECT_OPPONENT:
		m.data.update(player=raw[0], seats=list(raw[2:2 + raw[1]]))
	elif mtype in (MSG["SELECT_PLACE"], MSG["SELECT_DISFIELD"]) and len(raw) > 6:
		_opponent[m.data["player"]] = m.data["opponent"] = raw[6]
	return m


def free_places(flag, player):
	out = []
	for side, p in enumerate((player, _opponent.get(player, 1 - player))):
		for loc, base, n in ((LOC["mzone"], 0, 7), (LOC["szone"], 8, 8)):
			out += [(p, loc, s) for s in range(n) if not flag >> (16 * side + base + s) & 1]
	return out


duelsim.decode, duelsim.free_places = decode, free_places
Policy.on_select_opponent = lambda self, duel, m: i32(0)
RandomPolicy.on_select_opponent = lambda self, duel, m: i32(self.rng.randrange(len(m.data["seats"])))


class SeatDuel(Duel):
	def __init__(self, players=4, seed=1, flags=DUEL_MODE_MR5 | DUEL_PSEUDO_SHUFFLE | DUEL_DOMAIN, lp=8000):
		_opponent.clear()
		self.seats = SEATS[players]
		self.log = []
		extra = MultiplayerOptions(players, *[Player(lp, 0, 1)] * 3)
		plain = lib.OCG_CreateDuel
		try:
			lib.OCG_CreateDuel = lambda out, opts: lib.OCG_CreateMultiplayerDuel(out, opts, C.byref(extra))
			super().__init__(seed=seed, flags=flags, lp=lp)
		finally:
			lib.OCG_CreateDuel = plain

	def _read_script(self, payload, duel, name):
		if name.decode() in ("seats.lua", "seat_rules.lua"):
			data = (SEATS_LUA.parent / name.decode()).read_bytes()
			return 1 if lib.OCG_LoadScript(duel, data, len(data), name) > 0 else 0
		return super()._read_script(payload, duel, name)

	def cards_raw(self, seat, loc):
		"""The answer of the engine for one location, as bytes."""
		n = C.c_uint32()
		info = QueryInfo(QUERY_CODE | QUERY_POSITION | QUERY_OWNER, seat, LOC[loc], 0, 0)
		ptr = lib.OCG_DuelQueryLocation(self.ptr, C.byref(n), C.byref(info))
		return C.string_at(ptr, n.value)

	def cards(self, seat, loc):
		"""[(sequence, code, position, owner)] of the cards in one location."""
		raw = self.cards_raw(seat, loc)[4:]
		out, i, seq, cur = [], 0, 0, {}
		while i + 2 <= len(raw):
			size = struct.unpack_from("<H", raw, i)[0]
			i += 2
			if size == 0:
				seq += 1
				continue
			flag = struct.unpack_from("<I", raw, i)[0]
			body = raw[i + 4:i + size]
			i += size
			if flag == 0x80000000:
				out.append((seq, cur.get(QUERY_CODE), cur.get(QUERY_POSITION), cur.get(QUERY_OWNER)))
				cur, seq = {}, seq + 1
			else:
				cur[flag] = int.from_bytes(body, "little")
		return out

	def step(self):
		m = super().step()
		return None if self.ended else m

	def leave(self, seat, reason=0):
		"""The player surrenders or disconnects. Returns how many players are left."""
		self._answered = self._last_prompt.player == seat
		self.log.append((seat, reason))
		return lib.OCG_DuelRemovePlayer(self.ptr, seat, reason)

	def respond(self, data):
		if getattr(self, "_answered", False):
			self._answered = False
			return
		self.log.append(data)
		super().respond(data)

	def replay(self, log):
		"""Repeat a duel from its log, as a replay file holds it: responses (bytes) and players who left (seat, reason)."""
		log = iter(log)
		while (m := self.step()) is not None:
			for entry in log:
				if isinstance(entry, bytes):
					self.respond(entry)
					break
				self.leave(*entry)
				if self._answered:
					self._answered = False
					break
			else:
				return

	def eliminated(self):
		"""{seat: reason} of the players who were taken out of the duel."""
		return {m.raw[0]: m.raw[1] for m in self.messages if m.type == MSG_ELIMINATED}

	def lost(self):
		"""Seats that lost by the effect of a card."""
		self.lua("for _,s in ipairs(Seat.Lost()) do Debug.Message('lost '..s) end")
		return [int(x[5:]) for x in self.script_log if x.startswith("lost ")]

	def codes(self, seat, loc):
		return [c[1] for c in self.cards(seat, loc)]

	def lp(self):
		n = C.c_uint32()
		raw = C.string_at(lib.OCG_DuelQueryField(self.ptr, C.byref(n)), n.value)
		out, i = {}, 4
		for s in self.seats:
			out[s] = struct.unpack_from("<i", raw, i)[0]
			i += 4
			for _ in range(15):
				i += 6 if raw[i] else 1
			i += 24
		return out

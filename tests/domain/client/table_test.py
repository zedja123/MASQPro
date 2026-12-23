#!/usr/bin/env python3
"""Compares the client's table with the engine at the end of replays with 3 or 4 players.

  table_test.py <table_test program> <Multirole dir> <replays (.yrpX)...>

Build the program with TEST=table_test KEEP=<dir> run_dmz_ui_test.sh <client build root>.
Needs EDOPRO_* like the other tests of tests/domain.
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), os.environ["EDOPRO_TOOLS"], str(Path(sys.argv[2], "test/multiplayer"))]
import server_test as T  # noqa: E402
import seats  # noqa: E402

T.PROMPTS = seats.PROMPTS


def engine(path):
	"""{seat: table} after the messages of the replay; None if the server ended the duel before the engine did."""
	replay = T.Replay(Path(path).read_bytes())
	d = replay.repeat()
	skipped = T.SKIPPED | {T.WIN}
	if sum(m.type not in skipped and m.type not in T.PROMPTS for m in d.messages) > sum(m[0] not in skipped for m in replay.messages):
		return None
	lp, out, table = d.lp(), d.eliminated(), {}
	for s in d.seats:
		def zone(loc):
			return ",".join(f"{i}:{code}" for i, code, *_ in d.cards(s, loc)) or "-"
		n = {loc: len(d.cards(s, loc)) for loc in ("deck", "extra")}
		table[s] = dict(lp=max(lp[s], 0), out=int(s in out), deck=n["deck"], extra=n["extra"], hand=zone("hand"), mzone=zone("mzone"),
		                szone=zone("szone"), grave=zone("grave"), removed=zone("removed"))
	return table


def main():
	files = [f for f in sys.argv[3:] if T.Replay(Path(f).read_bytes()).flags & 0x800]
	run = subprocess.run([sys.argv[1], *files], capture_output=True, text=True)
	bad, views, name, expected = 0, 0, None, None
	# Irrlicht's console device writes escape codes before the first line
	for line in run.stdout[max(run.stdout.find("replay "), 0):].splitlines():
		if line.startswith("FAIL"):
			bad += 1
			print(name, line)
		elif line.startswith("replay "):
			name = line[7:]
			expected = engine(name)
		elif line.startswith("viewer"):
			viewer = line
			views += expected is not None
		elif line.startswith("seat") and expected:
			words = line.split()
			got = dict(zip(words[::2], words[1::2]))
			seat = int(got.pop("seat"))
			for key, want in expected[seat].items():
				if got[key] != str(want):
					bad += 1
					print(f"{Path(name).name} {viewer}, seat {seat}, {key}: client {got[key]}, engine {want}")
	if run.returncode:
		bad += 1
		print("exit code", run.returncode, run.stderr[-500:])
	print(f"{len(files)} replays, {views} tables, {bad} differences")
	return 1 if bad else 0


if __name__ == "__main__":
	sys.exit(main())

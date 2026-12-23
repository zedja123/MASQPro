#!/usr/bin/env python3
"""Downloads the art of the cards once, from YGOPRODeck, which asks not to be used as an image server.

  python3 tools/domain_images/art.py --jobs jobs.json --out ART_FOLDER

Art that is already in the folder is never asked for again.
"""
import argparse
import http.client
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

URL = "https://images.ygoprodeck.com/images/cards_cropped/{}.jpg"
PER_SECOND = 8


def get(passcode, out):
	for attempt in range(4):
		try:
			ask = urllib.request.Request(URL.format(passcode), headers={"User-Agent": "domain-images/1.0"})
			data = urllib.request.urlopen(ask, timeout=30).read()
			if not data.startswith(b"\xff\xd8\xff"):
				return f"{passcode}: not a JPEG"
			part = out / f"{passcode}.part"
			part.write_bytes(data)
			part.rename(out / f"{passcode}.jpg")
			return None
		except urllib.error.HTTPError as e:
			if e.code == 404:
				return f"{passcode}: not found"
			error = e
		except (OSError, http.client.HTTPException) as e:
			error = e
		time.sleep(5 * 2 ** attempt)
	return f"{passcode}: {error}"


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--jobs", required=True)
	ap.add_argument("--out", required=True, type=Path)
	a = ap.parse_args()
	a.out.mkdir(parents=True, exist_ok=True)
	wanted = [j["id"] for j in json.loads(Path(a.jobs).read_text(encoding="utf-8"))]
	missing = [i for i in wanted if not (a.out / f"{i}.jpg").exists()]
	print(f"{len(missing)} of {len(wanted)} to download", flush=True)
	with ThreadPoolExecutor(8) as pool:
		tasks = []
		for i in missing:
			tasks.append(pool.submit(get, i, a.out))
			time.sleep(1 / PER_SECOND)
		errors = [e for e in (t.result() for t in tasks) if e]
	print(f"{len(missing) - len(errors)} downloaded, {len(errors)} failed", *errors, sep="\n")


if __name__ == "__main__":
	main()

#!/usr/bin/env python3
"""updates.py <version> - offers a published release to the players of every system.

Downloads the files of the release from GitHub and writes updates/update*.json with their MD5. A system whose file is
not in the release keeps its list, so its players are not offered anything. Players receive the update when the lists
are in master (GitHub Pages).
"""
import hashlib
import json
import pathlib
import sys
import urllib.error
import urllib.request

RELEASES = "https://github.com/zedja123/MASQPro/releases"
LISTS = pathlib.Path(__file__).resolve().parent.parent / "updates"
# list: (file of the release, name for the updater). The updater for Android adds ".apk" to the name.
SYSTEMS = {
    "update.json": ("MASQPro.zip", "MASQPro.zip"),
    "update-linux.json": ("MASQPro-linux.zip", "MASQPro-linux.zip"),
    "update-macos.json": ("MASQPro-macos.zip", "MASQPro-macos.zip"),
    "update-android.json": ("MASQPro.apk", "MASQPro"),
    # iOS only opens this address.
    "update-ios.json": ("MASQPro-ios.ipa", "MASQPro-ios.ipa"),
}


def md5(url):
    digest = hashlib.md5()
    with urllib.request.urlopen(url) as reply:
        while block := reply.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    version = sys.argv[1]
    for name, (file, local) in SYSTEMS.items():
        url = f"{RELEASES}/download/{version}/{file}"
        try:
            entry = {"md5": md5(url), "url": url, "name": local}
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            print(f"{name}: unchanged, {file} is not in release {version}")
            continue
        (LISTS / name).write_text(json.dumps({"version": version, "files": [entry]}, indent=4) + "\n")
        print(f"{name}: {entry['md5']} {file}")


if __name__ == "__main__":
    main()

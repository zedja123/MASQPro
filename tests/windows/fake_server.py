#!/usr/bin/env python3
"""fake_server.py - stands in for the server of MASQPro, to look at the windows for bots and bosses without an account.

Answers the accounts service, the list of rooms (both on port 8001) and a room that the client hosts (port 8002). The
player is always signed in as "Tester". Bots never come: the room only has its host. Start the client with the
configuration that --configure writes into its folder.
"""
import http.server
import json
import pathlib
import re
import socketserver
import struct
import sys
import threading

HTTP_PORT, ROOM_PORT = 8001, 8002
SERVER = "Test of the windows"
STATUS = {
    "profile": {"name": "Tester", "photo": "", "rankings": []},
    "pass": {"text": "pass", "seconds": 600, "host": "127.0.0.1", "port": ROOM_PORT},
    "match": None, "queue": None, "playing": False, "banned": False, "wait": 0,
}
BOTS = {"bots": [
    {"id": "one", "name": "Blue-Eyes", "fits": True, "boss": False},
    {"id": "two", "name": "Sky Striker", "fits": True, "boss": False},
    {"id": "boss", "name": "Code Talker", "fits": True, "boss": True},
    {"id": "none", "name": "Wiccanthrope", "fits": False, "boss": False},
]}
boss_room = False


def configure(folder):
    folder = pathlib.Path(folder) / "config"
    (folder / "user_configs.json").write_text(json.dumps({
        "rankedService": f"http://127.0.0.1:{HTTP_PORT}",
        "servers": [{"name": SERVER, "address": "127.0.0.1", "roomaddress": "127.0.0.1", "roomlistport": HTTP_PORT,
                     "duelport": ROOM_PORT, "roomlistprotocol": "http"}],
    }))
    settings = folder / "system.conf"
    lines = [line for line in settings.read_text(encoding="utf-8").splitlines()
             if not re.match(r"(dpi_scale|windowStruct|fullscreen|lastServer|rankedSession)\s*=", line)]
    lines += ["dpi_scale = 1.0", f"lastServer = {SERVER}", "rankedSession = test"]
    settings.write_text("\n".join(lines) + "\n", encoding="utf-8")


class Service(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/v1/bots"):
            answer = {"bots": [bot for bot in BOTS["bots"] if bot["boss"] or not boss_room]}
        elif self.path.startswith("/v1/status"):
            answer = STATUS
        else:
            answer = {"rooms": []}
        self.answer(answer)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.answer({})

    def log_message(self, form, *args):
        print(form % args, flush=True)

    def answer(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Room(socketserver.StreamRequestHandler):
    def send(self, kind, data):
        self.wfile.write(struct.pack("<HB", len(data) + 1, kind) + data)

    def handle(self):
        global boss_room
        while header := self.rfile.read(2):
            packet = self.rfile.read(struct.unpack("<H", header)[0])
            print("room:", hex(packet[0]), len(packet) - 1, flush=True)
            if packet[0] != 0x11:  # CTOS_CREATE_GAME: the settings, name, password and notes
                continue
            info = packet[1:-280]
            team1, team2 = struct.unpack_from("<ii", info, 32)
            boss_room = team2 == 0
            print("teams:", team1, team2, flush=True)
            self.send(0x11, struct.pack("<I", 1))   # STOC_CREATE_GAME
            self.send(0x12, info)                   # STOC_JOIN_GAME
            self.send(0x13, bytes([0x10]))          # STOC_TYPE_CHANGE: first place, host
            self.send(0x20, "Tester".encode("utf-16le").ljust(40, b"\0") + bytes(2))  # STOC_HS_PLAYER_ENTER


def main():
    if sys.argv[1:2] == ["--configure"]:
        return configure(sys.argv[2])
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    rooms = socketserver.ThreadingTCPServer(("127.0.0.1", ROOM_PORT), Room)
    threading.Thread(target=rooms.serve_forever, daemon=True).start()
    http.server.ThreadingHTTPServer(("127.0.0.1", HTTP_PORT), Service).serve_forever()


if __name__ == "__main__":
    main()

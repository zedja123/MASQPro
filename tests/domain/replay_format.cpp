/*
 * Copyright (c) 2026, MASQPro contributors
 *
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// The replay file of a duel with 3-4 players, written and read again; and the two-player one stays as it was.
// From the root of the repository, with the headers of fmt in $FMT:
//   for f in LzmaLib LzmaEnc LzmaDec LzFind Alloc; do gcc -c gframe/lzma/$f.c -o /tmp/$f.o; done
//   g++ -std=c++17 -Igframe -Iocgcore -Iirrlicht/include -I$FMT -DFMT_HEADER_ONLY tests/domain/replay_format.cpp \
//       gframe/replay.cpp /tmp/Lz*.o /tmp/Alloc.o -o /tmp/replay_format && /tmp/replay_format
#include <cstdio>
#include <cstring>
#include "replay.h"
#include "utils.h"

namespace ygo {
bool Utils::FileDelete(epro::path_stringview) { return false; }
bool Utils::FileMove(epro::path_stringview, epro::path_stringview) { return false; }
}

using namespace ygo;

static int failed = 0;
#define CHECK(x) do { if(!(x)) { ++failed; std::printf("FAIL  line %d: %s\n", __LINE__, #x); } } while(0)

static void start(Replay& replay, uint32_t home, uint32_t opposing, bool multiplayer) {
	auto header = ExtendedReplayHeader::CreateDefaultHeader(REPLAY_YRP1, 1);
	header.base.flag |= REPLAY_DOMAIN;
	if(multiplayer)
		header.SetMultiplayer();
	replay.BeginRecord(false);
	replay.WriteHeader(header);
	for(auto count : { home, opposing }) {
		replay.Write<uint32_t>(count);
		for(uint32_t i = 0; i < count; ++i) {
			const uint16_t name[20] = { static_cast<uint16_t>('A' + i) };
			replay.WriteData(name, 40);
		}
	}
	for(uint32_t value : { 8000, 5, 1 })
		replay.Write<uint32_t>(value);
	replay.Write<uint64_t>(0x2000000000ULL);
	for(uint32_t i = 0; i < home + opposing; ++i) {
		for(uint32_t value : { 2u, 100 + i, 200 + i, 1u, 300 + i, 1u, 400 + i })
			replay.Write<uint32_t>(value);
	}
	replay.Write<uint32_t>(0);
}

int main() {
	const std::vector<uint8_t> small{ 1, 2, 3 }, large(700, 7);
	{
		Replay out, in;
		start(out, 4, 0, true);
		out.WriteResponse(small.data(), 3);
		out.WritePlayerLeft(6, 4);
		out.WriteResponse(large.data(), 700);
		out.EndRecord();
		CHECK(in.OpenReplayFromBuffer(out.GetSerializedBuffer()));
		CHECK(in.pheader.IsMultiplayer() && in.pheader.header_version == 2);
		CHECK(in.GetPlayersCount(0) == 4 && in.GetPlayersCount(1) == 0);
		CHECK(in.GetPlayerNames().size() == 4 && in.GetPlayerNames()[3] == L"D");
		CHECK(in.GetPlayerDecks().size() == 4 && in.GetPlayerDecks()[3].master == 403 && in.GetPlayerDecks()[2].extra_deck[0] == 302);
		CHECK(!in.CanBePlayedInOldMode());
		ReplayResponse* res;
		CHECK(in.GetNextResponse(res) && !res->player_left && res->response == small);
		CHECK(in.GetNextResponse(res) && res->player_left && res->response == (std::vector<uint8_t>{ 6, 4 }));
		CHECK(in.GetNextResponse(res) && !res->player_left && res->length == 700 && res->response == large);
		CHECK(!in.GetNextResponse(res));
	}
	{
		Replay out, in;
		start(out, 1, 1, false);
		const auto before = out.replay_data.size();
		out.WriteResponse(small.data(), 3);
		CHECK((std::vector<uint8_t>(out.replay_data.begin() + before, out.replay_data.end()) == std::vector<uint8_t>{ 3, 1, 2, 3 }));
		out.EndRecord();
		CHECK(in.OpenReplayFromBuffer(out.GetSerializedBuffer()));
		CHECK(in.pheader.header_version == 1 && in.CanBePlayedInOldMode());
		ReplayResponse* res;
		CHECK(in.GetNextResponse(res) && !res->player_left && res->response == small);
		CHECK(!in.GetNextResponse(res));
	}
	std::printf("failed: %d\n", failed);
	return failed != 0;
}

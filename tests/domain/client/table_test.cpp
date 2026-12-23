// The client's table for 3 and 4 players: plays the messages of replays (.yrpX)
// through DuelClient in catching-up mode, on a NULL Irrlicht device, and prints
// the table at the end as each player sees it. table_test.py compares it with
// the engine. Linked against the objects of a client build, see run_dmz_ui_test.sh.
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <irrlicht.h>
#include "game.h"
#include "game_config.h"
#include "data_manager.h"
#include "client_card.h"
#include "client_field.h"
#include "duelclient.h"
#include "materials.h"
#include "replay.h"

namespace {

int failures = 0;

#define CHECK(cond) do { if(!(cond)) { std::printf("FAIL line %d, message %zu (%d): %s\n", __LINE__, message, ygo::mainGame->dInfo.curMsg, #cond); ++failures; } } while(0)

// every card knows where it is
void CheckTable(size_t message) {
	auto& dInfo = ygo::mainGame->dInfo;
	auto& field = ygo::mainGame->dField;
	size_t materials = 0;
	const auto CheckMaterials = [&](const ygo::ClientCard* pcard) {
		for(size_t i = 0; i < pcard->overlayed.size(); ++i) {
			const auto* material = pcard->overlayed[i];
			CHECK(material->overlayTarget == pcard && material->location == LOCATION_OVERLAY && material->sequence == i);
			++materials;
		}
	};
	for(uint8_t view = 0; view < ygo::MAX_VIEWS; ++view) {
		CHECK(view >= dInfo.views || ygo::mainGame->LocalPlayer(dInfo.seats[view]) == view);
		const std::pair<uint32_t, const std::vector<ygo::ClientCard*>*> places[]{
			{ LOCATION_DECK, &field.deck[view] }, { LOCATION_HAND, &field.hand[view] }, { LOCATION_MZONE, &field.mzone[view] },
			{ LOCATION_SZONE, &field.szone[view] }, { LOCATION_GRAVE, &field.grave[view] }, { LOCATION_REMOVED, &field.remove[view] },
			{ LOCATION_EXTRA, &field.extra[view] }
		};
		for(const auto& place : places) {
			for(size_t i = 0; i < place.second->size(); ++i) {
				const auto* pcard = (*place.second)[i];
				if(!pcard) {
					CHECK(place.first == LOCATION_MZONE || place.first == LOCATION_SZONE);
					continue;
				}
				CHECK(view < dInfo.views && !dInfo.eliminated[view]);
				CHECK(pcard->controler == view && pcard->location == place.first && pcard->sequence == i);
				CheckMaterials(pcard);
			}
		}
		if(const auto* pcard = field.dmz[view]) {
			CHECK(view < dInfo.views && !dInfo.eliminated[view]);
			CHECK(pcard->controler == view && pcard->location == LOCATION_DMZ);
			CheckMaterials(pcard);
		}
	}
	CHECK(materials == field.overlay_cards.size());
	CHECK(dInfo.front_view > 0 && dInfo.front_view < dInfo.views);
}

void PrintTable() {
	const auto& dInfo = ygo::mainGame->dInfo;
	auto& field = ygo::mainGame->dField;
	for(uint8_t view = 0; view < dInfo.views; ++view) {
		std::printf("seat %d lp %d out %d deck %zu extra %zu dm %u", dInfo.seats[view], static_cast<int>(dInfo.lp[view]), dInfo.eliminated[view],
					field.deck[view].size(), field.extra[view].size(), field.dmz[view] ? field.dmz[view]->code : 0);
		const std::pair<const char*, const std::vector<ygo::ClientCard*>*> places[]{
			{ "hand", &field.hand[view] }, { "mzone", &field.mzone[view] }, { "szone", &field.szone[view] },
			{ "grave", &field.grave[view] }, { "removed", &field.remove[view] }
		};
		for(const auto& place : places) {
			std::printf(" %s", place.first);
			const char* separator = " ";
			for(size_t i = 0; i < place.second->size(); ++i) {
				if(const auto* pcard = (*place.second)[i]) {
					std::printf("%s%zu:%u", separator, i, pcard->code);
					separator = ",";
				}
			}
			if(*separator == ' ')
				std::printf(" -");
		}
		std::printf("\n");
	}
}

}

int main(int argc, char** argv) {
	using namespace ygo;
	irr::SIrrlichtCreationParameters params{};
	params.DriverType = irr::video::EDT_NULL;
	params.DeviceType = irr::EIDT_CONSOLE;
	params.LoggingLevel = irr::ELL_NONE;
	auto* device = irr::createDeviceEx(params);
	if(!device) {
		std::printf("no Irrlicht device\n");
		return 2;
	}
	gGameConfig = new GameConfig();
	gDataManager = new DataManager();
	mainGame = new Game();
	auto* env = device->getGUIEnvironment();
	mainGame->device = std::shared_ptr<irr::IrrlichtDevice>(device, [](irr::IrrlichtDevice*) {});
	mainGame->env = env;
	mainGame->driver = device->getVideoDriver();
	mainGame->camera = device->getSceneManager()->addCameraSceneNode();
	auto Button = [env] { return env->addButton({ 0, 0, 10, 10 }); };
	mainGame->wCmdMenu = env->addWindow({ 0, 0, 10, 10 });
	mainGame->wPhase = env->addStaticText(L"", { 0, 0, 10, 10 });
	mainGame->btnDP = Button();
	mainGame->btnSP = Button();
	mainGame->btnM1 = Button();
	mainGame->btnBP = Button();
	mainGame->btnM2 = Button();
	mainGame->btnEP = Button();
	mainGame->btnShuffle = Button();
	auto& dInfo = mainGame->dInfo;
	auto& field = mainGame->dField;
	matManager.SetActiveVertices(0, 1);
	for(int i = 1; i < argc; ++i) {
		Replay replay;
		std::printf("replay %s\n", argv[i]);
		if(!replay.OpenReplay(argv[i])) {
			std::printf("FAIL cannot be opened\n");
			++failures;
			continue;
		}
		const int count = replay.GetPlayersCount(0);
		// each player as the viewer
		for(int swaps = 0; swaps < count; ++swaps) {
			dInfo.ClearSeats();
			dInfo.isReplay = true;
			dInfo.isFirst = true;
			dInfo.isTeam1 = true;
			dInfo.isCatchingUp = true;
			dInfo.compat_mode = false;
			dInfo.team1 = count;
			dInfo.team2 = 0;
			dInfo.duel_params = replay.params.duel_flags;
			dInfo.duel_field = 5;
			field.Clear();
			size_t message = 0;
			for(const auto& packet : replay.packets_stream) {
				if(packet.message == MSG_WIN || packet.message == OLD_REPLAY_MODE)
					break;
				dInfo.curMsg = packet.message;
				DuelClient::ClientAnalyze(packet);
				++message;
				// change the seat in the middle of the duel, not only at the start
				for(int n = 0; n < swaps && message == 40u * swaps; ++n)
					field.ReplaySwap();
				if(packet.message == MSG_START || dInfo.isMultiplayer)
					CheckTable(message);
				if(failures > 20)
					std::_Exit(1);
			}
			std::printf("viewer %d messages %zu\n", swaps, message);
			PrintTable();
		}
	}
	std::printf("%s (%d failures)\n", failures ? "FAILED" : "OK", failures);
	std::fflush(stdout);
	std::_Exit(failures ? 1 : 0);
}

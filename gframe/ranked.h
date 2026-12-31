#ifndef RANKED_H
#define RANKED_H

#include <array>
#include <atomic>
#include <chrono>
#include <deque>
#include <functional>
#include <map>
#include <string>
#include <utility>
#include <vector>
#include <nlohmann/json_fwd.hpp>
#include <rect.h>
#include "address.h"
#include "epro_condition_variable.h"
#include "epro_mutex.h"
#include "epro_thread.h"

// Address of the accounts service (Multirole/service), without a slash at the end. "rankedService" in
// configs.json or user_configs.json replaces it; without an address the ranked matches are not shown.
#define RANKED_SERVICE_URL "https://masqpro.zedja.me"

namespace irr {
struct SEvent;
namespace gui {
class IGUIButton;
class IGUICheckBox;
class IGUIComboBox;
class IGUIEditBox;
class IGUIImage;
class IGUIListBox;
class IGUIStaticText;
class IGUIWindow;
}
namespace video {
class ITexture;
}
}

namespace ygo {

// Account, ranked matches and challenges of the Discord bot. The requests are made by a thread of its own; everything
// that touches the windows is called by the main thread, with gMutex locked.
class Ranked {
public:
	Ranked();
	~Ranked();
	static std::string GetServiceUrl();
	static bool IsAvailable() { return !GetServiceUrl().empty(); }

	void CreateWindows();
	void CreateBotWindow();
	void ResizeWindows();
	void Update();
	void Open();
	// The server refused a player who is not signed in.
	void AskSignIn();
	// Tells the server of the accounts who the player is. Nothing for other servers, or without an account.
	std::string GetPass(const epro::Host& host);
	static bool IsPhotoKey(const std::string& key);
	// Nothing until the photo is there. Only for the main thread.
	irr::video::ITexture* GetPhoto(const std::string& key, int size);
	void DeleteAccount();
	// The link masqpro://signin of the browser opened the app, on phones.
	void OnSignInLink(const std::string& link);
	bool OnButton(int id);
	// The password of a ranked room is only for this player, Discord must not show it.
	bool IsTicket(const std::wstring& pass) const { return !joined_ticket.empty() && pass == joined_ticket; }

	irr::gui::IGUIWindow* window{ nullptr };
	irr::gui::IGUIWindow* prompt{ nullptr };
	irr::gui::IGUIWindow* bot_window{ nullptr };
private:
	using Clock = std::chrono::steady_clock;
	struct Match {
		std::string id;
		bool challenge{ false };
		std::string ranking; // empty in a challenge
		std::wstring opponent;
		int opponent_rating{ 0 };
		std::wstring format;
		epro::Host host;
		uint32_t room{ 0 };
		std::wstring ticket;
		Clock::time_point expires;
	};
	// One of the rankings of the service, each with its own queue and ratings.
	struct Ranking {
		std::string id;
		std::wstring name;
		int rating{ 0 }, wins{ 0 }, losses{ 0 }, draws{ 0 }, position{ 0 };
		std::wstring banlist; // words of its title
		int allowed{ -1 }; // DuelAllowedCards, -1: not known
	};
	struct State {
		enum Phase { SIGNED_OUT, WAITING_BROWSER, WAITING_CODE, SIGNED_IN } phase{ SIGNED_OUT };
		bool app_link{ false }; // the page of the code can also open the app
		bool busy{ false }; // a request that the player waits for
		bool known{ false }; // the service answered since the sign-in
		bool offline{ false };
		std::wstring error; // of the last thing that the player asked for
		std::wstring name;
		std::string photo;
		std::string pass;
		std::string server_name; // the one that takes the pass
		epro::Host server;
		Clock::time_point pass_ends;
		std::vector<Ranking> rankings;
		bool searching{ false };
		std::vector<std::string> searching_rankings;
		Clock::time_point searching_since;
		bool playing{ false };
		bool banned{ false };
		Clock::time_point wait_until;
		Match match;
	};
	// The bots of the server for the room that this player hosts.
	struct Bots {
		uint32_t room{ 0 };
		bool busy{ false };
		bool sent{ false }; // a bot is on its way
		Clock::time_point sent_at;
		std::wstring error;
		bool known{ false };
		struct Bot {
			std::string id;
			std::wstring name;
			bool boss;
		};
		std::vector<Bot> list; // only those with a deck for the room
		bool boss_away{ false }; // there is a boss, but not for the rules of the room
		int others{ 0 }; // without one
	};
	struct Answer;
	class BrowserPort;
	struct Photo {
		std::string data;
		bool wanted{ false }; // by the thread of the requests
		Clock::time_point next_try;
		std::map<int, irr::video::ITexture*> textures; // by size
	};

	// thread of the requests
	void Run();
	void Do(std::function<void()> task);
	Answer Request(const char* method, const char* path, const nlohmann::json* body = nullptr);
	long Send(const char* method, const std::string& path, const std::string& sent, std::string& text);
	void ReadPhoto(const std::string& key);
	void Poll();
	void ReadStatus(const nlohmann::json& status);
	void SignIn(bool type_code);
	void Finish(std::string code);
	void Find(std::string version, std::string cards, std::vector<std::string> rankings);
	void SetToken(std::string new_token);
	void Fail(const Answer& answer);
	void ListBots(uint32_t room);
	void SendBot(uint32_t room, const std::string& bot);
	void SyncDecks();
	std::wstring BotError(const Answer& answer);

	void Join();
	void Refresh();
	void RefreshRankings(const State& now);
	void RefreshDecks();
	void RefreshAccount(const State& now);
	void RefreshBots(const State& now);
	void PlaceBots();
	void SaveChoice();
	std::wstring CheckDeck(const Ranking& ranking, const std::wstring& deck) const;
	bool CanJoin() const;

	epro::mutex mutex;
	epro::condition_variable cv;
	epro::thread thread;
	std::deque<std::function<void()>> tasks;
	std::atomic_bool stop{ false };
	std::atomic_bool quiet{ false }; // in a room or a duel: the state is not urgent
	std::atomic_bool decks_synced{ false }; // the lists of decks are to be read again
	State state;
	Bots bots;
	bool token_changed{ false };
	std::string token; // written by the thread, with the mutex
	std::map<std::string, Photo> photos;
	std::deque<std::string> wanted_photos;
	// only used by the thread
	std::string url, attempt_id, attempt_secret;
	std::unique_ptr<BrowserPort> browser_port; // while waiting for the browser

	// only used by the main thread
	std::wstring joined_ticket;
	std::string dismissed; // match whose prompt was closed
	std::string shown; // match in the prompt
	bool return_here{ false };
	bool return_to_rooms{ false };
	// A line for each ranking: the service has four.
	struct Row {
		std::string id;
		std::wstring deck; // chosen the last time
		irr::gui::IGUICheckBox* chkSearch{ nullptr };
		irr::gui::IGUIComboBox* cbDeck{ nullptr };
		std::array<irr::gui::IGUIStaticText*, 3> stNumbers{}; // rating, matches, place
	};
	std::array<Row, 4> rows;
	std::array<irr::gui::IGUIStaticText*, 5> stHeaders{};
	irr::core::recti text_alone, text_below;
	irr::gui::IGUIStaticText* stText{ nullptr };
	irr::gui::IGUIImage* imgPhoto{ nullptr };
	irr::gui::IGUIImage* imgMenuPhoto{ nullptr };
	irr::gui::IGUIStaticText* stStatus{ nullptr };
	irr::gui::IGUIEditBox* ebCode{ nullptr };
	irr::gui::IGUIButton* btnMain{ nullptr };
	irr::gui::IGUIButton* btnAccount{ nullptr };
	irr::gui::IGUIButton* btnDelete{ nullptr };
	irr::gui::IGUIButton* btnBack{ nullptr };
	irr::gui::IGUIButton* btnSync{ nullptr };
	irr::gui::IGUIStaticText* stPrompt{ nullptr };
	irr::gui::IGUIButton* btnJoin{ nullptr };
	irr::gui::IGUIButton* btnNotNow{ nullptr };
	std::vector<std::string> bot_ids; // of the lines of the list
	irr::gui::IGUIButton* btnBots{ nullptr }; // in the window of the room
	irr::gui::IGUIListBox* lstBots{ nullptr };
	irr::gui::IGUIStaticText* stBots{ nullptr };
	irr::gui::IGUIButton* btnAddBot{ nullptr };
};

extern Ranked* gRanked;

}

#endif //RANKED_H

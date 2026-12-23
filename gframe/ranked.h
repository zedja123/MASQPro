#ifndef RANKED_H
#define RANKED_H

#include <atomic>
#include <chrono>
#include <deque>
#include <functional>
#include <string>
#include <vector>
#include <nlohmann/json_fwd.hpp>
#include <rect.h>
#include "address.h"
#include "epro_condition_variable.h"
#include "epro_mutex.h"
#include "epro_thread.h"

// Address of the accounts service (Multirole/service), without a slash at the end. While it is empty, only a client
// with "rankedService" in configs.json or user_configs.json shows the ranked matches.
#define RANKED_SERVICE_URL ""

namespace irr {
struct SEvent;
namespace gui {
class IGUIButton;
class IGUIComboBox;
class IGUIEditBox;
class IGUIStaticText;
class IGUIWindow;
}
}

namespace ygo {

// Account, ranked matches and challenges of the Discord bot. The requests are made by a thread of its own; everything
// that touches the windows is called by the main thread, with gMutex locked.
class Ranked {
public:
	~Ranked();
	static std::string GetServiceUrl();
	static bool IsAvailable() { return !GetServiceUrl().empty(); }

	void CreateWindows();
	void ResizeWindows();
	void Update();
	void Open();
	void DeleteAccount();
	bool OnButton(int id);
	// The password of a ranked room is only for this player, Discord must not show it.
	bool IsTicket(const std::wstring& pass) const { return !joined_ticket.empty() && pass == joined_ticket; }

	irr::gui::IGUIWindow* window{ nullptr };
	irr::gui::IGUIWindow* prompt{ nullptr };
private:
	using Clock = std::chrono::steady_clock;
	struct Match {
		std::string id;
		bool challenge{ false };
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
	};
	struct State {
		enum Phase { SIGNED_OUT, WAITING_CODE, SIGNED_IN } phase{ SIGNED_OUT };
		bool busy{ false }; // a request that the player waits for
		bool known{ false }; // the service answered since the sign-in
		bool offline{ false };
		std::wstring error; // of the last thing that the player asked for
		std::wstring name;
		std::vector<Ranking> rankings;
		bool searching{ false };
		std::string searching_ranking;
		Clock::time_point searching_since;
		bool playing{ false };
		bool banned{ false };
		Clock::time_point wait_until;
		Match match;
	};
	struct Answer;

	// thread of the requests
	void Run();
	void Do(std::function<void()> task);
	Answer Request(const char* method, const char* path, const nlohmann::json* body = nullptr);
	void Poll();
	void ReadStatus(const nlohmann::json& status);
	void SignIn();
	void Finish(std::string code);
	void Find(std::string version, std::string cards, std::string ranking);
	void SetToken(std::string new_token);
	void Fail(const Answer& answer);

	void Join();
	void Refresh();
	void RefreshRankings(const State& now);
	bool CanJoin() const;

	epro::mutex mutex;
	epro::condition_variable cv;
	epro::thread thread;
	std::deque<std::function<void()>> tasks;
	std::atomic_bool stop{ false };
	std::atomic_bool quiet{ false }; // in a room or a duel: the state is not urgent
	State state;
	bool token_changed{ false };
	std::string token; // written by the thread, with the mutex
	// only used by the thread
	std::string url, attempt_id, attempt_secret;

	// only used by the main thread
	std::wstring joined_ticket;
	std::string dismissed; // match whose prompt was closed
	std::string shown; // match in the prompt
	bool return_here{ false };
	std::vector<std::string> listed; // ids of the rankings in cbRanking
	irr::core::recti text_alone, text_below;
	irr::gui::IGUIComboBox* cbRanking{ nullptr };
	irr::gui::IGUIStaticText* stText{ nullptr };
	irr::gui::IGUIStaticText* stStatus{ nullptr };
	irr::gui::IGUIEditBox* ebCode{ nullptr };
	irr::gui::IGUIButton* btnMain{ nullptr };
	irr::gui::IGUIButton* btnAccount{ nullptr };
	irr::gui::IGUIButton* btnDelete{ nullptr };
	irr::gui::IGUIButton* btnBack{ nullptr };
	irr::gui::IGUIStaticText* stPrompt{ nullptr };
	irr::gui::IGUIButton* btnJoin{ nullptr };
	irr::gui::IGUIButton* btnNotNow{ nullptr };
};

extern Ranked* gRanked;

}

#endif //RANKED_H

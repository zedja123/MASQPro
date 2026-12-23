#include <algorithm>
#include <nlohmann/json.hpp>
#include <IGUIButton.h>
#include <IGUIComboBox.h>
#include <IGUIEditBox.h>
#include <IGUIEnvironment.h>
#include <IGUIStaticText.h>
#include <IGUIWindow.h>
#include "ranked.h"
#include "CGUICustomComboBox/CGUICustomComboBox.h"
#include "bufferio.h"
#include "config.h"
#include "curl.h"
#include "data_manager.h"
#include "duelclient.h"
#include "fmt.h"
#include "game.h"
#include "game_config.h"
#include "logging.h"
#include "menu_handler.h"
#include "repo_manager.h"
#include "sound_manager.h"
#include "utils.h"

namespace ygo {

Ranked* gRanked = nullptr;

using namespace std::chrono_literals;

static epro::wstringview Str(uint32_t id, epro::wstringview english) {
	return gDataManager->HasSysString(id) ? gDataManager->GetSysString(id) : english;
}

static const char* TextOf(const nlohmann::json& obj, const char* key) {
	auto it = obj.find(key);
	return it != obj.end() && it->is_string() ? it->get_ref<const std::string&>().data() : "";
}

static int NumberOf(const nlohmann::json& obj, const char* key) {
	auto it = obj.find(key);
	return it != obj.end() && it->is_number() ? it->get<int>() : 0;
}

static bool FlagOf(const nlohmann::json& obj, const char* key) {
	auto it = obj.find(key);
	return it != obj.end() && it->is_boolean() && it->get<bool>();
}

static int SecondsUntil(std::chrono::steady_clock::time_point time) {
	const auto left = std::chrono::duration_cast<std::chrono::seconds>(time - std::chrono::steady_clock::now()).count();
	return left > 0 ? static_cast<int>(left) : 0;
}

static std::wstring FormatTime(int seconds) {
	return epro::format(L"{}:{:02}", seconds / 60, seconds % 60);
}

struct Ranked::Answer {
	int status{ 0 }; // 0: the service did not answer
	nlohmann::json body;
	bool ok() const { return status == 200; }
};

std::string Ranked::GetServiceUrl() {
	std::string url = RANKED_SERVICE_URL;
	for(const auto* config : { &gGameConfig->configs, &gGameConfig->user_configs }) {
		auto it = config->find("rankedService");
		if(it != config->end() && it->is_string())
			url = it->get<std::string>();
	}
	while(!url.empty() && url.back() == '/')
		url.pop_back();
	return url;
}

Ranked::~Ranked() {
	{
		std::lock_guard<epro::mutex> lock(mutex);
		stop = true;
	}
	cv.notify_all();
	if(thread.joinable())
		thread.join();
}

// ---------------------------------------------------------------- requests
void Ranked::Run() {
	Utils::SetThreadName("Ranked");
	std::unique_lock<epro::mutex> lock(mutex);
	while(!stop) {
		if(!tasks.empty()) {
			auto task = std::move(tasks.front());
			tasks.pop_front();
			lock.unlock();
			task();
			lock.lock();
			if(tasks.empty())
				state.busy = false;
			continue;
		}
		if(state.phase == State::SIGNED_IN) {
			const bool urgent = !quiet && state.known && (state.searching || state.playing);
			if(cv.wait_for(lock, urgent ? 2s : 10s) == std::cv_status::timeout && !stop && tasks.empty()) {
				lock.unlock();
				Poll();
				lock.lock();
			}
		} else
			cv.wait(lock);
	}
}

void Ranked::Do(std::function<void()> task) {
	{
		std::lock_guard<epro::mutex> lock(mutex);
		state.busy = true;
		state.error.clear();
		tasks.push_back(std::move(task));
	}
	cv.notify_all();
}

static size_t WriteAnswer(char* contents, size_t size, size_t nmemb, void* userp) {
	auto& text = *static_cast<std::string*>(userp);
	if(text.size() + size * nmemb > 1024 * 1024)
		return 0;
	text.append(contents, size * nmemb);
	return size * nmemb;
}

Ranked::Answer Ranked::Request(const char* method, const char* path, const nlohmann::json* body) {
	Answer answer;
	std::string text;
	const std::string sent = body ? body->dump() : std::string{};
	const std::string address = url + path;
	const std::string authorization = "Authorization: Bearer " + token;
	char error_buffer[CURL_ERROR_SIZE]{};
	auto curl_handle = curl_easy_init();
	if(!curl_handle)
		return answer;
	curl_slist* headers = curl_slist_append(nullptr, "Content-Type: application/json");
	if(!token.empty())
		headers = curl_slist_append(headers, authorization.data());
	curl_easy_setopt(curl_handle, CURLOPT_ERRORBUFFER, error_buffer);
	curl_easy_setopt(curl_handle, CURLOPT_URL, address.data());
	curl_easy_setopt(curl_handle, CURLOPT_HTTPHEADER, headers);
	curl_easy_setopt(curl_handle, CURLOPT_WRITEFUNCTION, WriteAnswer);
	curl_easy_setopt(curl_handle, CURLOPT_WRITEDATA, &text);
	curl_easy_setopt(curl_handle, CURLOPT_CONNECTTIMEOUT, 10L);
	curl_easy_setopt(curl_handle, CURLOPT_TIMEOUT, 15L);
	curl_easy_setopt(curl_handle, CURLOPT_NOSIGNAL, 1L);
	// Closing the game does not wait for an answer.
	curl_easy_setopt(curl_handle, CURLOPT_NOPROGRESS, 0L);
	curl_easy_setopt(curl_handle, CURLOPT_XFERINFODATA, &stop);
	curl_easy_setopt(curl_handle, CURLOPT_XFERINFOFUNCTION, +[](void* stopping, curl_off_t, curl_off_t, curl_off_t, curl_off_t) -> int {
		return static_cast<std::atomic_bool*>(stopping)->load();
	});
	curl_easy_setopt(curl_handle, CURLOPT_USERAGENT, ygo::Utils::GetUserAgent().data());
	curl_easy_setopt(curl_handle, CURLOPT_NOPROXY, "*");
	if(gGameConfig->ssl_certificate_path.size() && Utils::FileExists(Utils::ToPathString(gGameConfig->ssl_certificate_path)))
		curl_easy_setopt(curl_handle, CURLOPT_CAINFO, gGameConfig->ssl_certificate_path.data());
	const std::string name = method;
	if(name == "POST") {
		curl_easy_setopt(curl_handle, CURLOPT_POST, 1L);
		curl_easy_setopt(curl_handle, CURLOPT_POSTFIELDSIZE, static_cast<long>(sent.size()));
		curl_easy_setopt(curl_handle, CURLOPT_POSTFIELDS, sent.data());
	} else if(name != "GET")
		curl_easy_setopt(curl_handle, CURLOPT_CUSTOMREQUEST, method);
	const auto res = curl_easy_perform(curl_handle);
	long status = 0;
	if(res == CURLE_OK)
		curl_easy_getinfo(curl_handle, CURLINFO_RESPONSE_CODE, &status);
	else if(gGameConfig->logDownloadErrors)
		ErrorLog("Ranked service: ({}) {} ({})", res, curl_easy_strerror(res), error_buffer);
	curl_slist_free_all(headers);
	curl_easy_cleanup(curl_handle);
	// Something else, like a proxy whose service is off, does not answer with JSON.
	answer.body = nlohmann::json::parse(text, nullptr, false);
	if(answer.body.is_object())
		answer.status = static_cast<int>(status);
	else
		answer.body = nlohmann::json::object();
	return answer;
}

void Ranked::SetToken(std::string new_token) {
	std::lock_guard<epro::mutex> lock(mutex);
	token = std::move(new_token);
	token_changed = true;
	state = State{};
	state.phase = token.empty() ? State::SIGNED_OUT : State::SIGNED_IN;
}

void Ranked::Fail(const Answer& answer) {
	const std::string error = TextOf(answer.body, "error");
	if(answer.status == 401) {
		SetToken("");
		std::lock_guard<epro::mutex> lock(mutex);
		state.error = Str(7160, L"You are no longer signed in.");
		return;
	}
	epro::wstringview text = Str(7161, L"The service does not answer. Try again later.");
	if(error == "wrong_code")
		text = Str(7162, L"This is not the code of the page. After 5 mistakes or 10 minutes, start again.");
	else if(error == "old_version")
		text = Str(7163, L"This version of MASQPro is too old for ranked matches. Update it.");
	else if(error == "old_cards")
		text = Str(7164, L"The custom cards changed. Restart MASQPro to get the new ones.");
	else if(error == "busy")
		text = Str(7165, L"You are in a match that did not end yet.");
	else if(error == "wait")
		text = L""; // the time that is left is shown
	else if(error == "banned")
		text = Str(7166, L"This account is suspended.");
	else if(error == "server_down")
		text = Str(7167, L"The game server is not running. Try again later.");
	else if(error == "too_many_requests")
		text = Str(7168, L"Too many attempts. Wait a minute.");
	else if(error == "not_set_up")
		text = Str(7169, L"Nobody can sign in yet.");
	std::lock_guard<epro::mutex> lock(mutex);
	state.error = text;
}

void Ranked::Poll() {
	const auto answer = Request("GET", "/v1/status");
	if(answer.ok())
		ReadStatus(answer.body);
	else if(answer.status == 401)
		Fail(answer);
	else {
		std::lock_guard<epro::mutex> lock(mutex);
		state.offline = true;
	}
}

void Ranked::ReadStatus(const nlohmann::json& status) {
	const auto now = Clock::now();
	Match match;
	std::string known_id;
	{
		std::lock_guard<epro::mutex> lock(mutex);
		known_id = state.match.id;
		match = state.match;
	}
	const auto it = status.find("match");
	if(it != status.end() && it->is_object()) {
		if(const std::string id = TextOf(*it, "id"); id != known_id) {
			match = Match{};
			try {
				match.host = epro::Host::resolve(TextOf(*it, "host"), static_cast<uint16_t>(NumberOf(*it, "port")));
				match.id = id;
			} catch(const std::exception& e) {
				ErrorLog("The address of the game server is not valid: {}", e.what());
			}
			match.challenge = TextOf(*it, "kind") == std::string{ "challenge" };
			match.opponent = BufferIO::DecodeUTF8(TextOf(*it, "opponent"));
			match.opponent_rating = NumberOf(*it, "opponentRating");
			match.format = BufferIO::DecodeUTF8(TextOf(*it, "format"));
			match.room = static_cast<uint32_t>(NumberOf(*it, "room"));
			match.ticket = BufferIO::DecodeUTF8(TextOf(*it, "ticket"));
		}
		match.expires = now + std::chrono::seconds(NumberOf(*it, "expires"));
	} else
		match = Match{};
	const auto queue = status.find("queue");
	const bool searching = queue != status.end() && queue->is_object();
	std::lock_guard<epro::mutex> lock(mutex);
	// An older failure says nothing about a search or a match that began after it.
	if((searching && !state.searching) || (!match.id.empty() && match.id != known_id))
		state.error.clear();
	state.known = true;
	state.offline = false;
	state.match = std::move(match);
	state.playing = FlagOf(status, "playing");
	state.banned = FlagOf(status, "banned");
	state.wait_until = now + std::chrono::seconds(NumberOf(status, "wait"));
	state.searching = searching;
	if(searching) {
		state.searching_since = now - std::chrono::seconds(NumberOf(*queue, "seconds"));
		state.searching_ranking = TextOf(*queue, "ranking");
	}
	const auto profile = status.find("profile");
	if(profile != status.end() && profile->is_object()) {
		state.name = BufferIO::DecodeUTF8(TextOf(*profile, "name"));
		const auto rankings = profile->find("rankings");
		if(rankings != profile->end() && rankings->is_array()) {
			state.rankings.clear();
			for(const auto& obj : *rankings) {
				if(!obj.is_object())
					continue;
				Ranking ranking;
				ranking.id = TextOf(obj, "id");
				ranking.name = BufferIO::DecodeUTF8(TextOf(obj, "name"));
				ranking.rating = NumberOf(obj, "rating");
				ranking.wins = NumberOf(obj, "wins");
				ranking.losses = NumberOf(obj, "losses");
				ranking.draws = NumberOf(obj, "draws");
				ranking.position = NumberOf(obj, "ladderPosition");
				state.rankings.push_back(std::move(ranking));
			}
		}
	}
}

void Ranked::SignIn() {
	const auto body = nlohmann::json::object();
	const auto answer = Request("POST", "/v1/signin", &body);
	const std::string page = TextOf(answer.body, "url");
	// The address goes to the system: only a page of the web.
	if(!answer.ok() || (page.rfind("https://", 0) != 0 && page.rfind("http://", 0) != 0))
		return Fail(answer);
	attempt_id = TextOf(answer.body, "id");
	attempt_secret = TextOf(answer.body, "secret");
	{
		std::lock_guard<epro::mutex> lock(mutex);
		state.phase = State::WAITING_CODE;
	}
	Utils::SystemOpen(Utils::ToPathString(page), Utils::OPEN_URL);
}

void Ranked::Finish(std::string code) {
	const nlohmann::json body{ { "id", attempt_id }, { "secret", attempt_secret }, { "code", code } };
	const auto answer = Request("POST", "/v1/signin/finish", &body);
	if(!answer.ok())
		return Fail(answer);
	SetToken(TextOf(answer.body, "token"));
	Poll();
}

void Ranked::Find(std::string version, std::string cards, std::string ranking) {
	const nlohmann::json body{ { "version", version }, { "cards", cards }, { "ranking", ranking } };
	const auto answer = Request("POST", "/v1/queue", &body);
	if(answer.ok())
		return ReadStatus(answer.body);
	const auto status = Request("GET", "/v1/status");
	if(status.ok()) {
		ReadStatus(status.body);
		// The service can begin the search although its answer was lost.
		std::lock_guard<epro::mutex> lock(mutex);
		if(state.searching)
			return;
	}
	Fail(answer);
}

// ---------------------------------------------------------------- windows
void Ranked::CreateWindows() {
	url = GetServiceUrl();
	auto* env = mainGame->env;
	const auto Scale = [](auto... args) { return mainGame->Scale(args...); };
	const auto addWindow = [&](const irr::core::recti& rect, epro::wstringview title) {
		auto* win = env->addWindow(rect, false, title.data());
		win->getCloseButton()->setVisible(false);
		win->setVisible(false);
		return win;
	};
	const auto addText = [&](const irr::core::recti& rect, irr::gui::IGUIWindow* parent) {
		return env->addStaticText(L"", rect, false, true, parent);
	};
	window = addWindow(Scale(300, 150, 720, 480), Str(7170, L"Ranked"));
	text_alone = Scale(15, 35, 405, 185);
	text_below = Scale(15, 70, 405, 185);
	stText = addText(text_alone, window);
#if EDOPRO_ANDROID || EDOPRO_IOS
	cbRanking = irr::gui::CGUICustomComboBox::addCustomComboBox(env, Scale(15, 35, 265, 60), window);
#else
	cbRanking = env->addComboBox(Scale(15, 35, 265, 60), window);
#endif
	cbRanking->setVisible(false);
	stStatus = addText(Scale(15, 190, 405, 235), window);
	ebCode = env->addEditBox(L"", Scale(15, 145, 165, 170), true, window, EDITBOX_RANKED_CODE);
	ebCode->setMax(12);
	ebCode->setTextAlignment(irr::gui::EGUIA_CENTER, irr::gui::EGUIA_CENTER);
	btnMain = env->addButton(Scale(15, 245, 205, 280), window, BUTTON_RANKED_MAIN, L"");
	btnAccount = env->addButton(Scale(215, 245, 405, 280), window, BUTTON_RANKED_SIGN_OUT, L"");
	btnDelete = env->addButton(Scale(15, 287, 205, 317), window, BUTTON_RANKED_DELETE, Str(7171, L"Delete account").data());
	btnBack = env->addButton(Scale(215, 287, 405, 317), window, BUTTON_RANKED_BACK, Str(7172, L"Back").data());
	prompt = addWindow(Scale(330, 220, 690, 390), Str(7173, L"Your match is ready"));
	stPrompt = addText(Scale(15, 35, 345, 120), prompt);
	btnJoin = env->addButton(Scale(15, 125, 175, 157), prompt, BUTTON_RANKED_JOIN, Str(7174, L"Join").data());
	btnNotNow = env->addButton(Scale(185, 125, 345, 157), prompt, BUTTON_RANKED_NOT_NOW, Str(7175, L"Not now").data());
	if(url.empty())
		return;
	token = gGameConfig->rankedSession;
	if(!token.empty()) {
		state.phase = State::SIGNED_IN;
		Do([this] { Poll(); });
	}
	thread = epro::thread(&Ranked::Run, this);
}

void Ranked::ResizeWindows() {
	mainGame->SetCentered(window, false);
	mainGame->SetCentered(prompt, false);
}

void Ranked::Open() {
	mainGame->HideElement(mainGame->wMainMenu);
	Refresh();
	mainGame->SetCentered(window, false);
	mainGame->ShowElement(window);
}

void Ranked::DeleteAccount() {
	Do([this] {
		const auto answer = Request("DELETE", "/v1/me");
		if(answer.ok())
			SetToken("");
		else
			Fail(answer);
	});
}

bool Ranked::CanJoin() const {
	const auto& info = mainGame->dInfo;
	return !info.isInDuel && !info.isInLobby && !info.isReplay && !info.isSingleMode && !mainGame->is_siding
		&& !mainGame->wHostPrepare->isVisible() && !DuelClient::IsConnected();
}

bool Ranked::OnButton(int id) {
	if(mainGame->wQuery->isVisible() || mainGame->wMessage->isVisible())
		return false;
	switch(id) {
	case BUTTON_RANKED: {
		Open();
		return true;
	}
	case BUTTON_RANKED_BACK: {
		mainGame->HideElement(window);
		mainGame->ShowElement(mainGame->wMainMenu);
		return true;
	}
	case BUTTON_RANKED_MAIN: {
		std::unique_lock<epro::mutex> lock(mutex);
		const auto phase = state.phase;
		const bool searching = state.searching;
		const bool can_enter = !state.match.id.empty();
		lock.unlock();
		if(phase == State::SIGNED_OUT) {
			ebCode->setText(L"");
			Do([this] { SignIn(); });
		} else if(phase == State::WAITING_CODE) {
			Do([this, code = BufferIO::EncodeUTF8(ebCode->getText())] { Finish(code); });
		} else if(can_enter) {
			Join();
		} else if(searching) {
			Do([this] {
				const auto answer = Request("DELETE", "/v1/queue");
				if(answer.ok())
					ReadStatus(answer.body);
				else
					Fail(answer);
			});
		} else {
			std::string cards;
			for(const auto* repo : gRepoManager->GetAllRepos()) {
				if(RepoManager::IsCustomCards(repo->url) && repo->ready)
					cards = repo->history.head;
			}
			const int selected = cbRanking->getSelected();
			if(selected < 0 || selected >= static_cast<int>(listed.size()))
				return true;
			Do([this, cards, ranking = listed[selected]] { Find(MASQPRO_VERSION_STRING, cards, ranking); });
		}
		Refresh();
		return true;
	}
	case BUTTON_RANKED_SIGN_OUT: {
		std::unique_lock<epro::mutex> lock(mutex);
		if(state.phase == State::WAITING_CODE) {
			state = State{};
			lock.unlock();
		} else {
			lock.unlock();
			Do([this] {
				// Also without an answer: the player wants to be out of here.
				Request("POST", "/v1/signout");
				SetToken("");
			});
		}
		Refresh();
		return true;
	}
	case BUTTON_RANKED_DELETE: {
		mainGame->menuHandler.prev_operation = ACTION_DELETE_ACCOUNT;
		mainGame->stQMessage->setText(Str(7176, L"Delete your account? Your name and rating are erased and can't be restored.").data());
		mainGame->SetCentered(mainGame->wQuery);
		mainGame->PopupElement(mainGame->wQuery);
		return true;
	}
	case BUTTON_RANKED_JOIN: {
		Join();
		return true;
	}
	case BUTTON_RANKED_NOT_NOW: {
		dismissed = shown;
		mainGame->HideElement(prompt);
		return true;
	}
	}
	return false;
}

void Ranked::Join() {
	Match match;
	{
		std::lock_guard<epro::mutex> lock(mutex);
		match = state.match;
	}
	if(match.id.empty() || !CanJoin())
		return;
	dismissed = match.id;
	auto& secret = mainGame->dInfo.secret;
	secret.game_id = match.room;
	secret.host = match.host;
	secret.pass = joined_ticket = match.ticket;
	secret.multiplayer = false;
	return_here = true;
	DuelClient::JoinFromDiscord();
}

void Ranked::RefreshRankings(const State& now) {
	const bool visible = now.phase == State::SIGNED_IN && !now.rankings.empty();
	cbRanking->setVisible(visible);
	const auto& rect = visible ? text_below : text_alone;
	if(stText->getRelativePosition() != rect)
		stText->setRelativePosition(rect);
	if(!visible)
		return;
	const bool same = std::equal(listed.begin(), listed.end(), now.rankings.begin(), now.rankings.end(),
								 [](const std::string& id, const Ranking& ranking) { return id == ranking.id; });
	if(!same) {
		listed.clear();
		cbRanking->clear();
		for(const auto& ranking : now.rankings) {
			cbRanking->addItem(ranking.name.data());
			if(ranking.id == gGameConfig->rankedRanking)
				cbRanking->setSelected(static_cast<irr::s32>(listed.size()));
			listed.push_back(ranking.id);
		}
	}
	const bool free = !now.busy && !now.searching && !now.playing;
	if(now.searching) {
		const auto it = std::find(listed.begin(), listed.end(), now.searching_ranking);
		if(it != listed.end() && cbRanking->getSelected() != it - listed.begin())
			cbRanking->setSelected(static_cast<irr::s32>(it - listed.begin()));
	}
	if(cbRanking->isEnabled() != free)
		cbRanking->setEnabled(free);
	if(cbRanking->getSelected() >= 0)
		gGameConfig->rankedRanking = listed[cbRanking->getSelected()];
}

void Ranked::Refresh() {
	State now;
	{
		std::lock_guard<epro::mutex> lock(mutex);
		now = state;
	}
	const auto set = [](auto* element, epro::wstringview text) {
		if(text != element->getText())
			element->setText(std::wstring{ text }.data());
	};
	const bool signed_in = now.phase == State::SIGNED_IN;
	RefreshRankings(now);
	const bool can_enter = !now.match.id.empty();
	std::wstring status = now.error;
	if(!signed_in) {
		set(stText, now.phase == State::SIGNED_OUT
			? Str(7177, L"Ranked matches and Discord challenges need an account. Sign in opens your browser, where Discord says who you are.\n\nCasual rooms need no account.")
			: Str(7178, L"Sign in with Discord in the browser that opened. The page then shows a code. Type it here:"));
		set(btnMain, now.phase == State::SIGNED_OUT ? Str(7179, L"Sign in with Discord") : Str(7180, L"Confirm code"));
		set(btnAccount, Str(7181, L"Cancel"));
	} else {
		const auto selected = static_cast<size_t>(cbRanking->getSelected());
		std::wstring text;
		if(now.known && selected < now.rankings.size()) {
			const auto& ranking = now.rankings[selected];
			text = epro::format(Str(7182, L"{}\nRating: {}\nWon {}, lost {}, drawn {}\n"), now.name, ranking.rating, ranking.wins, ranking.losses, ranking.draws);
			text += ranking.position ? epro::format(Str(7183, L"Place on the ladder: {}"), ranking.position)
				: epro::format(Str(7184, L"On the ladder after 10 matches ({} so far)"), ranking.wins + ranking.losses + ranking.draws);
			text += L"\n\n";
			text += Str(7185, L"Best of 3. Leaving a match loses it.");
		}
		set(stText, text);
		set(btnMain, can_enter ? Str(7174, L"Join") : now.searching ? Str(7186, L"Stop looking") : Str(7187, L"Find match"));
		set(btnAccount, Str(7188, L"Sign out"));
		const auto wait = SecondsUntil(now.wait_until);
		if(status.empty()) {
			if(now.offline)
				status = Str(7161, L"The service does not answer. Try again later.");
			else if(can_enter)
				status = epro::format(Str(7189, L"Your match against {} is ready."), now.match.opponent);
			else if(now.playing)
				status = Str(7190, L"Your match is on.");
			else if(now.searching)
				status = epro::format(Str(7191, L"Looking for an opponent: {}"),
									  FormatTime(static_cast<int>(std::chrono::duration_cast<std::chrono::seconds>(Clock::now() - now.searching_since).count())));
			else if(now.banned)
				status = Str(7166, L"This account is suspended.");
			else if(wait)
				status = epro::format(Str(7192, L"You did not come to a match. You can look for another in {}."), FormatTime(wait));
			else if(!now.known)
				status = Str(7193, L"Connecting...");
		}
		btnMain->setEnabled(!now.busy && now.known && (can_enter || (!now.playing && !now.banned && !wait)));
	}
	if(!signed_in)
		btnMain->setEnabled(!now.busy);
	set(stStatus, status);
	ebCode->setVisible(now.phase == State::WAITING_CODE);
	btnAccount->setVisible(now.phase != State::SIGNED_OUT);
	btnDelete->setVisible(signed_in);
	btnDelete->setEnabled(!now.busy && !now.playing);

	// The prompt can come over any screen where the player is free to join.
	const bool wanted = can_enter && now.match.id != dismissed && SecondsUntil(now.match.expires) > 0 && CanJoin();
	if(wanted) {
		auto text = now.match.challenge
			? epro::format(Str(7194, L"{} challenged you, or accepted your challenge.\nFormat: {}\nTime to join: {}"),
						   now.match.opponent, now.match.format, FormatTime(SecondsUntil(now.match.expires)))
			: epro::format(Str(7195, L"Ranked match against {} ({})\nRanking: {}\nTime to join: {}"),
						   now.match.opponent, now.match.opponent_rating, now.match.format, FormatTime(SecondsUntil(now.match.expires)));
		if(mainGame->is_building)
			text.append(L"\n").append(Str(7196, L"Save your deck first: changes are lost."));
		set(stPrompt, text);
		if(shown != now.match.id || !prompt->isVisible()) {
			if(shown != now.match.id)
				gSoundManager->PlaySoundEffect(SoundManager::SFX::PLAYER_ENTER);
			shown = now.match.id;
			mainGame->SetCentered(prompt, false);
			mainGame->PopupElement(prompt);
		}
	} else if(prompt->isVisible() && !mainGame->IsFading(prompt))
		mainGame->HideElement(prompt);
}

void Ranked::Update() {
	if(url.empty())
		return;
	const bool free = CanJoin();
	quiet = !free;
	bool leave = false;
	{
		std::lock_guard<epro::mutex> lock(mutex);
		if(token_changed) {
			token_changed = false;
			gGameConfig->rankedSession = token;
			mainGame->SaveConfig();
		}
		// Whoever starts something else would miss the match, and wait for it.
		leave = state.searching && !free;
		if(leave)
			state.searching = false;
	}
	if(leave)
		Do([this] {
			if(const auto answer = Request("DELETE", "/v1/queue"); answer.ok())
				ReadStatus(answer.body);
		});
	if(return_here && free && mainGame->wRoomListPlaceholder->isVisible() && !mainGame->IsFading(mainGame->wRoomListPlaceholder)) {
		return_here = false;
		mainGame->HideElement(mainGame->wRoomListPlaceholder);
		mainGame->ShowElement(window);
		Do([this] { Poll(); });
	}
	Refresh();
}

}

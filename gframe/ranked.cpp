#include "network.h"
#if EDOPRO_POSIX
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#endif
#include <algorithm>
#include <iterator>
#include <set>
#include <sstream>
#include <nlohmann/json.hpp>
#include <IGUIButton.h>
#include <IGUICheckBox.h>
#include <IGUIComboBox.h>
#include <IGUIEditBox.h>
#include <IGUIEnvironment.h>
#include <IGUIImage.h>
#include <IGUIListBox.h>
#include <IGUIStaticText.h>
#include <IGUIWindow.h>
#include <ITexture.h>
#include "ranked.h"
#include "CGUICustomComboBox/CGUICustomComboBox.h"
#include "bufferio.h"
#include "config.h"
#include "curl.h"
#include "data_manager.h"
#include "deck_manager.h"
#include "deck_sync.h"
#include "file_stream.h"
#include "duelclient.h"
#include "fmt.h"
#include "game.h"
#include "game_config.h"
#include "logging.h"
#include "image_manager.h"
#include "menu_handler.h"
#include "repo_manager.h"
#include "server_lobby.h"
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

// A value of the query of an address. The ids and codes of the service need no decoding.
static std::string QueryValue(const std::string& address, const std::string& key) {
	auto pos = address.find('?');
	while(pos != std::string::npos) {
		++pos;
		const auto end = address.find('&', pos);
		const auto part = address.substr(pos, end == std::string::npos ? end : end - pos);
		if(part.rfind(key + "=", 0) == 0)
			return part.substr(key.size() + 1);
		pos = end;
	}
	return {};
}

// Where the browser of this computer brings the code of the sign-in, so that nobody types it. Other computers can't
// connect to it, and pages that don't know the id of the sign-in get nothing.
class Ranked::BrowserPort {
public:
	BrowserPort() {
		sockaddr_in address{};
		address.sin_family = AF_INET;
		address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
		listener = static_cast<evutil_socket_t>(socket(AF_INET, SOCK_STREAM, 0));
		if(listener == NO_SOCKET)
			return;
		ev_socklen_t length = sizeof(address);
		if(evutil_make_socket_nonblocking(listener) == 0 && evutil_make_socket_closeonexec(listener) == 0
		   && bind(listener, reinterpret_cast<sockaddr*>(&address), sizeof(address)) == 0 && listen(listener, 8) == 0
		   && getsockname(listener, reinterpret_cast<sockaddr*>(&address), &length) == 0)
			port = ntohs(address.sin_port);
	}
	~BrowserPort() {
		for(const auto& connection : connections)
			evutil_closesocket(connection.socket);
		if(listener != NO_SOCKET)
			evutil_closesocket(listener);
	}
	BrowserPort(const BrowserPort&) = delete;
	BrowserPort& operator=(const BrowserPort&) = delete;
	// 0: it can't be used
	uint16_t GetPort() const { return port; }
	// Returns the code once the browser brought it, and sends the browser to the page next. Does not wait.
	std::string Read(const std::string& id, const std::string& next) {
		for(;;) {
			const auto accepted = static_cast<evutil_socket_t>(accept(listener, nullptr, nullptr));
			if(accepted == NO_SOCKET)
				break;
			if(connections.size() >= 16 || evutil_make_socket_nonblocking(accepted) != 0)
				evutil_closesocket(accepted);
			else
				connections.push_back({ accepted, {}, Clock::now() + 10s });
		}
		// Browsers can open connections in advance, so none of them can hold up the others.
		std::string code;
		for(auto it = connections.begin(); it != connections.end();) {
			char buffer[2048];
			const auto received = recv(it->socket, buffer, sizeof(buffer), 0);
			if(received > 0)
				it->text.append(buffer, static_cast<size_t>(received));
			const bool complete = it->text.find("\r\n\r\n") != std::string::npos;
			if(complete) {
				const auto found = ReadRequest(it->text, id);
				if(!found.empty())
					code = found;
				const auto answer = epro::format("HTTP/1.1 {}\r\nContent-Length: 0\r\nCache-Control: no-store\r\nReferrer-Policy: no-referrer\r\nConnection: close\r\n\r\n",
												 found.empty() ? "404 Not Found" : "302 Found\r\nLocation: " + next);
				send(it->socket, answer.data(), static_cast<int>(answer.size()), 0);
#ifdef _WIN32
				shutdown(it->socket, SD_SEND);
#else
				shutdown(it->socket, SHUT_WR);
#endif
			}
			const bool closed = received == 0 || (received < 0 && !IsWaiting(it->socket));
			if(complete || closed || it->text.size() > 32 * 1024 || Clock::now() >= it->ends) {
				evutil_closesocket(it->socket);
				it = connections.erase(it);
			} else
				++it;
		}
		return code;
	}
private:
	// SOCKET of Windows has no sign, but the type of libevent has one.
	static constexpr auto NO_SOCKET = static_cast<evutil_socket_t>(EVUTIL_INVALID_SOCKET);
	struct Connection {
		evutil_socket_t socket;
		std::string text;
		Clock::time_point ends;
	};
	static bool IsWaiting(evutil_socket_t socket) {
		const auto error = evutil_socket_geterror(socket);
#ifdef _WIN32
		return error == WSAEWOULDBLOCK;
#else
		return error == EAGAIN || error == EWOULDBLOCK || error == EINTR;
#endif
	}
	static std::string ReadRequest(const std::string& text, const std::string& id) {
		const auto line = text.substr(0, text.find("\r\n"));
		if(id.empty() || line.rfind("GET /?", 0) != 0)
			return {};
		const auto address = line.substr(4, line.find(' ', 4) - 4);
		return QueryValue(address, "id") == id ? QueryValue(address, "code") : std::string{};
	}
	evutil_socket_t listener{ NO_SOCKET };
	uint16_t port{ 0 };
	std::vector<Connection> connections;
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

Ranked::Ranked() = default;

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
		if(state.phase != State::WAITING_BROWSER)
			browser_port.reset();
		if(!wanted_photos.empty()) {
			const auto key = std::move(wanted_photos.front());
			wanted_photos.pop_front();
			lock.unlock();
			ReadPhoto(key);
			lock.lock();
			continue;
		}
		if(state.phase == State::SIGNED_IN) {
			const bool urgent = !quiet && state.known && (state.searching || state.playing);
			if(cv.wait_for(lock, urgent ? 2s : 10s) == std::cv_status::timeout && !stop && tasks.empty()) {
				lock.unlock();
				Poll();
				lock.lock();
			}
		} else if(browser_port) {
			cv.wait_for(lock, 50ms);
			lock.unlock();
			const auto code = browser_port->Read(attempt_id, url + "/signin/done");
			if(!code.empty())
				Do([this, code] { Finish(code); });
			lock.lock();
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
	if(text.size() + size * nmemb > 8 * 1024 * 1024)
		return 0;
	text.append(contents, size * nmemb);
	return size * nmemb;
}

// The status of the answer, or 0 without one.
long Ranked::Send(const char* method, const std::string& path, const std::string& sent, std::string& text) {
	const std::string address = url + path;
	const std::string authorization = "Authorization: Bearer " + token;
	char error_buffer[CURL_ERROR_SIZE]{};
	auto curl_handle = curl_easy_init();
	if(!curl_handle)
		return 0;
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
	return status;
}

Ranked::Answer Ranked::Request(const char* method, const char* path, const nlohmann::json* body) {
	Answer answer;
	std::string text;
	const auto status = Send(method, path, body ? body->dump() : std::string{}, text);
	// Something else, like a proxy whose service is off, does not answer with JSON.
	answer.body = nlohmann::json::parse(text, nullptr, false);
	if(answer.body.is_object())
		answer.status = static_cast<int>(status);
	else
		answer.body = nlohmann::json::object();
	return answer;
}

bool Ranked::IsPhotoKey(const std::string& key) {
	return key.size() == 32 && key.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_") == std::string::npos;
}

void Ranked::ReadPhoto(const std::string& key) {
	std::string data;
	const bool ok = Send("GET", "/v1/photos/" + key, {}, data) == 200;
	std::lock_guard<epro::mutex> lock(mutex);
	auto& photo = photos[key];
	photo.wanted = false;
	photo.next_try = Clock::now() + 60s;
	if(ok)
		photo.data = std::move(data);
}

irr::video::ITexture* Ranked::GetPhoto(const std::string& key, int size) {
	if(url.empty() || size <= 0 || !IsPhotoKey(key))
		return nullptr;
	std::lock_guard<epro::mutex> lock(mutex);
	auto& photo = photos[key];
	if(photo.data.empty()) {
		if(!photo.wanted && Clock::now() >= photo.next_try) {
			photo.wanted = true;
			wanted_photos.push_back(key);
			cv.notify_all();
		}
		return nullptr;
	}
	const auto it = photo.textures.find(size);
	if(it != photo.textures.end())
		return it->second;
	const auto name = epro::format("photo/{}/{}", key, size);
	return photo.textures[size] = mainGame->imageManager.CreatePhoto(photo.data, { name.data(), static_cast<irr::u32>(name.size()) }, size);
}

std::string Ranked::GetPass(const epro::Host& host) {
	std::lock_guard<epro::mutex> lock(mutex);
	if(state.pass.empty() || !(state.server == host) || Clock::now() >= state.pass_ends)
		return {};
	return state.pass;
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
	else if(error == "too_many_decks")
		text = Str(7245, L"The account can't keep more decks: at most 1000.");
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
			match.ranking = TextOf(*it, "ranking");
			match.opponent = BufferIO::DecodeUTF8(TextOf(*it, "opponent"));
			match.opponent_rating = NumberOf(*it, "opponentRating");
			match.format = BufferIO::DecodeUTF8(TextOf(*it, "format"));
			match.room = static_cast<uint32_t>(NumberOf(*it, "room"));
			match.ticket = BufferIO::DecodeUTF8(TextOf(*it, "ticket"));
		}
		match.expires = now + std::chrono::seconds(NumberOf(*it, "expires"));
	} else
		match = Match{};
	std::string pass, server_name;
	epro::Host server;
	{
		std::lock_guard<epro::mutex> lock(mutex);
		server_name = state.server_name;
		server = state.server;
	}
	auto pass_ends = now;
	if(const auto obj = status.find("pass"); obj != status.end() && obj->is_object()) {
		pass = TextOf(*obj, "text");
		pass_ends += std::chrono::seconds(NumberOf(*obj, "seconds"));
		const std::string name = TextOf(*obj, "host");
		const auto port = static_cast<uint16_t>(NumberOf(*obj, "port"));
		if(name != server_name || port != server.port) {
			try {
				server = epro::Host::resolve(name, port);
				server_name = name;
			} catch(const std::exception& e) {
				ErrorLog("The address of the game server is not valid: {}", e.what());
				pass.clear();
			}
		}
	}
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
	state.pass = std::move(pass);
	state.pass_ends = pass_ends;
	state.server_name = std::move(server_name);
	state.server = server;
	state.searching = searching;
	if(searching) {
		state.searching_since = now - std::chrono::seconds(NumberOf(*queue, "seconds"));
		state.searching_rankings.clear();
		if(const auto ids = queue->find("rankings"); ids != queue->end() && ids->is_array()) {
			for(const auto& id : *ids) {
				if(id.is_string())
					state.searching_rankings.push_back(id.get<std::string>());
			}
		}
	}
	const auto profile = status.find("profile");
	if(profile != status.end() && profile->is_object()) {
		state.name = BufferIO::DecodeUTF8(TextOf(*profile, "name"));
		state.photo = TextOf(*profile, "photo");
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
	const auto rules = status.find("rules");
	if(rules != status.end() && rules->is_array()) {
		for(const auto& obj : *rules) {
			for(auto& ranking : state.rankings) {
				if(!obj.is_object() || ranking.id != TextOf(obj, "id") || obj.find("allowed") == obj.end())
					continue;
				ranking.banlist = BufferIO::DecodeUTF8(TextOf(obj, "banlist"));
				ranking.allowed = NumberOf(obj, "allowed");
			}
		}
	}
}

void Ranked::SignIn(bool type_code) {
	auto body = nlohmann::json::object();
	std::unique_ptr<BrowserPort> port;
#if EDOPRO_ANDROID
	// The system pauses the game behind the browser, so the browser opens it again with a link.
	body["app"] = true;
#elif !EDOPRO_IOS
	if(!type_code) {
		port = std::make_unique<BrowserPort>();
		if(port->GetPort())
			body["port"] = port->GetPort();
	}
#endif
	const auto answer = Request("POST", "/v1/signin", &body);
	const std::string page = TextOf(answer.body, "url");
	// The address goes to the system: only a page of the web.
	if(!answer.ok() || (page.rfind("https://", 0) != 0 && page.rfind("http://", 0) != 0))
		return Fail(answer);
	attempt_id = TextOf(answer.body, "id");
	attempt_secret = TextOf(answer.body, "secret");
	{
		std::lock_guard<epro::mutex> lock(mutex);
		// A service from before this only has the page with the code.
		const bool automatic = FlagOf(answer.body, "automatic");
		const bool here = automatic && port && port->GetPort();
		state.phase = here ? State::WAITING_BROWSER : State::WAITING_CODE;
		state.app_link = automatic && !here;
		browser_port = here ? std::move(port) : nullptr;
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

void Ranked::OnSignInLink(const std::string& link) {
	if(url.empty() || link.rfind("masqpro://signin?", 0) != 0)
		return;
	Do([this, id = QueryValue(link, "id"), code = QueryValue(link, "code")] {
		{
			std::lock_guard<epro::mutex> lock(mutex);
			if(state.phase != State::WAITING_CODE)
				return;
		}
		// Any page or app can open such a link, so another one does not even use up a try.
		if(!id.empty() && id == attempt_id)
			Finish(code);
	});
}

void Ranked::Find(std::string version, std::string cards, std::vector<std::string> rankings) {
	const nlohmann::json body{ { "version", version }, { "cards", cards }, { "rankings", rankings } };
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

// What to tell the player about an answer of the bots.
std::wstring Ranked::BotError(const Answer& answer) {
	if(answer.status == 401) {
		SetToken("");
		return std::wstring{ Str(7160, L"You are no longer signed in.") };
	}
	const std::string error = TextOf(answer.body, "error");
	if(error == "bots_off")
		return std::wstring{ Str(7209, L"This server has no bots at the moment.") };
	if(error == "bots_full")
		return std::wstring{ Str(7210, L"All bots are in duels. Try again later.") };
	if(error == "room_full")
		return std::wstring{ Str(7211, L"There is no free place in the room.") };
	if(error == "deck_refused" || error == "no_such_bot")
		return std::wstring{ Str(7212, L"This bot has no deck for the rules of the room. Choose another one.") };
	if(error == "no_bots_here" || error == "not_host")
		return std::wstring{ Str(7213, L"Bots can't come to this room.") };
	if(error == "server_down")
		return std::wstring{ Str(7167, L"The game server is not running. Try again later.") };
	if(error == "too_many_requests")
		return std::wstring{ Str(7168, L"Too many attempts. Wait a minute.") };
	return std::wstring{ Str(7161, L"The service does not answer. Try again later.") };
}

void Ranked::ListBots(uint32_t room) {
	const auto answer = Request("GET", epro::format("/v1/bots?room={}", room).data());
	const auto error = answer.ok() ? std::wstring{} : BotError(answer);
	std::lock_guard<epro::mutex> lock(mutex);
	if(bots.room != room)
		return;
	bots.busy = false;
	bots.error = error;
	const auto list = answer.body.find("bots");
	if(!answer.ok() || list == answer.body.end() || !list->is_array())
		return;
	bots.known = true;
	bots.list.clear();
	bots.others = 0;
	bots.boss_away = false;
	for(const auto& bot : *list) {
		const bool boss = FlagOf(bot, "boss");
		if(FlagOf(bot, "fits"))
			bots.list.push_back({ TextOf(bot, "id"), BufferIO::DecodeUTF8(TextOf(bot, "name")), boss });
		else if(boss)
			bots.boss_away = true;
		else
			++bots.others;
	}
}

void Ranked::SendBot(uint32_t room, const std::string& bot) {
	const nlohmann::json body{ { "room", room }, { "bot", bot } };
	const auto answer = Request("POST", "/v1/bots", &body);
	const auto error = answer.ok() ? std::wstring{} : BotError(answer);
	std::lock_guard<epro::mutex> lock(mutex);
	if(bots.room != room)
		return;
	bots.busy = false;
	bots.error = error;
	bots.sent = answer.ok();
	bots.sent_at = Clock::now();
}

// ---------------------------------------------------------------- windows
static bool ReadFile(const epro::path_string& path, std::string& content) {
	FileStream file{ path, FileStream::in | FileStream::binary };
	if(file.fail())
		return false;
	std::ostringstream out;
	out << file.rdbuf();
	content = out.str();
	return true;
}

static bool WriteFile(const epro::path_string& path, const std::string& content) {
	FileStream file{ path, FileStream::out | FileStream::trunc | FileStream::binary };
	if(file.fail())
		return false;
	file << content;
	file.flush();
	return !file.fail();
}

// The decks of the account and of this device become the same, see deck_sync.h. Only when the player asks.
void Ranked::SyncDecks() {
	const auto answer = Request("GET", "/v1/decks");
	const auto list = answer.body.find("decks");
	if(!answer.ok() || list == answer.body.end() || !list->is_array())
		return Fail(answer);
	DeckSync::Decks local, remote, base;
	for(const auto& deck : *list) {
		if(deck.is_object())
			remote[TextOf(deck, "name")] = TextOf(deck, "content");
	}
	int left_out = 0;
	for(const auto& file : Utils::FindFiles(DeckManager::GetDeckFolder(), { EPRO_TEXT("ydk") })) {
		const auto name = Utils::ToUTF8IfNeeded(file.substr(0, file.size() - 4));
		std::string content;
		// The limits of the service; a file that is not UTF-8 can't be sent.
		if(DeckSync::IsSafeName(name) && ReadFile(DeckManager::GetDeckPath(file.substr(0, file.size() - 4)), content) && content.size() <= 8192) {
			try {
				static_cast<void>(nlohmann::json::array({ name, content }).dump());
				local[name] = std::move(content);
				continue;
			} catch(const std::exception&) {
			}
		}
		// Not sent, and never written over.
		remote.erase(name);
		++left_out;
	}
	std::string account;
	{
		std::lock_guard<epro::mutex> lock(mutex);
		account = BufferIO::EncodeUTF8(state.name);
	}
	const epro::path_string base_path = EPRO_TEXT("./config/deck_sync.json");
	std::string text;
	if(ReadFile(base_path, text)) {
		const auto saved = nlohmann::json::parse(text, nullptr, false);
		if(saved.is_object() && TextOf(saved, "account") == account) {
			if(const auto decks = saved.find("decks"); decks != saved.end() && decks->is_object()) {
				for(const auto& [name, cards] : decks->items()) {
					if(cards.is_string())
						base[name] = cards.get<std::string>();
				}
			}
		}
	}
	const auto plan = DeckSync::Merge(local, remote, base);

	int failed = 0;
	const auto old_folder = epro::format(EPRO_TEXT("{}/before-sync"), DeckManager::GetDeckFolder());
	auto next = plan.base;
	for(const auto& [name, content] : plan.write) {
		const auto file = Utils::ToPathString(epro::stringview{ name });
		const auto old = plan.backup.find(name);
		const bool kept = old == plan.backup.end()
			|| (Utils::MakeDirectory(old_folder) && WriteFile(epro::format(EPRO_TEXT("{}/{}.ydk"), old_folder, file), old->second));
		if(!kept || !WriteFile(DeckManager::GetDeckPath(file), content)) {
			next.erase(name);
			++failed;
		}
	}
	decks_synced = true;

	auto batch = nlohmann::json::array();
	size_t size = 0;
	const auto send = [&] {
		const nlohmann::json body{ { "decks", std::move(batch) } };
		batch = nlohmann::json::array();
		size = 0;
		return Request("POST", "/v1/decks", &body);
	};
	for(const auto& [name, content] : plan.upload) {
		batch.push_back({ { "name", name }, { "content", content } });
		size += name.size() + content.size() * 2 + 32;
		if(size > 256 * 1024) {
			if(const auto sent = send(); !sent.ok())
				return Fail(sent);
		}
	}
	if(!batch.empty()) {
		if(const auto sent = send(); !sent.ok())
			return Fail(sent);
	}
	WriteFile(base_path, nlohmann::json{ { "account", account }, { "decks", next } }.dump());

	auto result = epro::format(Str(7241, L"Decks synced. Received: {}. Sent: {}."),
							   static_cast<int>(plan.write.size()) - failed, static_cast<int>(plan.upload.size()));
	if(plan.conflicts)
		result += epro::format(Str(7242, L" Changed in two places, so both are kept: {}."), plan.conflicts);
	if(left_out + failed)
		result += epro::format(Str(7243, L" Not synced: {}."), left_out + failed);
	std::lock_guard<epro::mutex> lock(mutex);
	state.error = std::move(result);
}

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
	window = addWindow(Scale(240, 115, 780, 515), Str(7170, L"Ranked"));
	text_alone = Scale(15, 35, 525, 185);
	text_below = Scale(15, 189, 525, 217);
	stText = addText(text_alone, window);
	const epro::wstringview headers[]{ L"", Str(7197, L"Deck"), Str(7198, L"Rating"), Str(7199, L"Won-lost-drawn"), Str(7200, L"Place") };
	static constexpr irr::s32 columns[]{ 15, 175, 340, 390, 490, 530 };
	for(int i = 0; i < 5; ++i) {
		// The photo goes before the name.
		stHeaders[i] = addText(Scale(columns[i] + (i == 0 ? 25 : 0), 33, columns[i + 1] - 5, 53), window);
		stHeaders[i]->setText(headers[i].data());
		stHeaders[i]->setVisible(false);
	}
	for(int i = 0; i < static_cast<int>(rows.size()); ++i) {
		auto& row = rows[i];
		const irr::s32 y = 57 + i * 32;
		row.chkSearch = env->addCheckBox(false, Scale(columns[0], y, columns[1] - 5, y + 27), window);
		const auto deck_rect = Scale(columns[1], y, columns[2] - 10, y + 27);
#if EDOPRO_ANDROID || EDOPRO_IOS
		row.cbDeck = irr::gui::CGUICustomComboBox::addCustomComboBox(env, deck_rect, window);
#else
		row.cbDeck = env->addComboBox(deck_rect, window);
#endif
		row.cbDeck->setMaxSelectionRows(10);
		row.chkSearch->setVisible(false);
		row.cbDeck->setVisible(false);
		for(int j = 0; j < 3; ++j) {
			row.stNumbers[j] = addText(Scale(columns[2 + j], y, columns[3 + j] - 5, y + 27), window);
			row.stNumbers[j]->setTextAlignment(irr::gui::EGUIA_UPPERLEFT, irr::gui::EGUIA_CENTER);
			row.stNumbers[j]->setVisible(false);
		}
	}
	imgPhoto = env->addImage(Scale(15, 31, 37, 53), window);
	imgPhoto->setUseAlphaChannel(true);
	if(mainGame->btnAccount) {
		imgMenuPhoto = env->addImage(Scale(3, 3, 27, 27), mainGame->btnAccount);
		imgMenuPhoto->setUseAlphaChannel(true);
	}
	stStatus = addText(Scale(15, 222, 525, 267), window);
	ebCode = env->addEditBox(L"", Scale(15, 145, 165, 170), true, window, EDITBOX_RANKED_CODE);
	ebCode->setMax(12);
	ebCode->setTextAlignment(irr::gui::EGUIA_CENTER, irr::gui::EGUIA_CENTER);
	btnMain = env->addButton(Scale(15, 277, 265, 312), window, BUTTON_RANKED_MAIN, L"");
	btnAccount = env->addButton(Scale(275, 277, 525, 312), window, BUTTON_RANKED_SIGN_OUT, L"");
	btnDelete = env->addButton(Scale(15, 319, 265, 349), window, BUTTON_RANKED_DELETE, Str(7171, L"Delete account").data());
	btnBack = env->addButton(Scale(275, 319, 525, 349), window, BUTTON_RANKED_BACK, Str(7172, L"Back").data());
	btnSync = env->addButton(Scale(15, 357, 525, 387), window, BUTTON_RANKED_SYNC, Str(7244, L"Sync decks between my devices").data());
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

// Later than the others: the button is in the window of the room.
void Ranked::CreateBotWindow() {
	auto* env = mainGame->env;
	const auto Scale = [](auto... args) { return mainGame->Scale(args...); };
	btnBots = env->addButton(Scale(170, 30, 270, 55), mainGame->wHostPrepare, BUTTON_SERVER_BOTS, Str(7214, L"Add a bot").data());
	btnBots->setVisible(false);
	bot_window = env->addWindow(Scale(750, 120, 960, 440), false, Str(7214, L"Add a bot").data());
	bot_window->getCloseButton()->setVisible(false);
	bot_window->setVisible(false);
	lstBots = env->addListBox(Scale(10, 30, 200, 170), bot_window, -1, true);
	stBots = env->addStaticText(L"", Scale(10, 175, 200, 245), false, true, bot_window);
	btnAddBot = env->addButton(Scale(10, 250, 200, 280), bot_window, BUTTON_SERVER_BOT_ADD, Str(7215, L"Add to the room").data());
	env->addButton(Scale(10, 285, 200, 312), bot_window, BUTTON_SERVER_BOTS_CLOSE, Str(7216, L"Close").data());
}

void Ranked::ResizeWindows() {
	mainGame->SetCentered(window, false);
	mainGame->SetCentered(prompt, false);
}

// Beside the window of the room, which has its size of the moment.
void Ranked::PlaceBots() {
	const auto& room = mainGame->wHostPrepare->getAbsolutePosition();
	const irr::core::vector2di position(room.LowerRightCorner.X, room.UpperLeftCorner.Y);
	if(bot_window->getRelativePosition().UpperLeftCorner != position)
		bot_window->setRelativePosition(position);
}

void Ranked::Open() {
	if(mainGame->wMainMenu->isVisible())
		mainGame->HideElement(mainGame->wMainMenu);
	RefreshDecks();
	Refresh();
	mainGame->SetCentered(window, false);
	mainGame->ShowElement(window);
}

void Ranked::AskSignIn() {
	{
		std::lock_guard<epro::mutex> lock(mutex);
		if(state.phase != State::SIGNED_IN)
			state.error = Str(7204, L"This server is only for players who are signed in with Discord.");
		else
			state.error = Str(7205, L"The server could not check who you are. Wait a few seconds and try again.");
	}
	return_to_rooms = true;
	Open();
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
	case BUTTON_ACCOUNT:
	case BUTTON_RANKED: {
		return_to_rooms = false;
		Open();
		return true;
	}
	case BUTTON_RANKED_BACK: {
		SaveChoice();
		mainGame->HideElement(window);
		mainGame->ShowElement(std::exchange(return_to_rooms, false) ? static_cast<irr::gui::IGUIElement*>(mainGame->wRoomListPlaceholder) : mainGame->wMainMenu);
		return true;
	}
	case BUTTON_RANKED_MAIN: {
		std::unique_lock<epro::mutex> lock(mutex);
		const auto phase = state.phase;
		const bool searching = state.searching;
		const bool can_enter = !state.match.id.empty();
		const auto rankings = state.rankings;
		lock.unlock();
		if(phase == State::SIGNED_OUT) {
			ebCode->setText(L"");
			Do([this] { SignIn(false); });
		} else if(phase == State::WAITING_BROWSER) {
			Do([this] { SignIn(true); });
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
			SaveChoice();
			std::vector<std::string> wanted;
			for(const auto& ranking : rankings) {
				const auto row = std::find_if(rows.begin(), rows.end(), [&](const Row& r) { return r.id == ranking.id; });
				if(row == rows.end() || !row->chkSearch->isChecked())
					continue;
				if(const auto error = CheckDeck(ranking, row->deck); !error.empty()) {
					mainGame->PopupMessage(epro::format(L"{}: {}", ranking.name, error));
					return true;
				}
				wanted.push_back(ranking.id);
			}
			if(wanted.empty()) {
				mainGame->PopupMessage(Str(7201, L"Tick at least one ranking, and choose a deck for it."));
				return true;
			}
			Do([this, cards, wanted] { Find(MASQPRO_VERSION_STRING, cards, wanted); });
		}
		Refresh();
		return true;
	}
	case BUTTON_RANKED_SIGN_OUT: {
		std::unique_lock<epro::mutex> lock(mutex);
		if(state.phase != State::SIGNED_IN) {
			state = State{};
			lock.unlock();
			cv.notify_all();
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
	case BUTTON_RANKED_SYNC: {
		SaveChoice();
		Do([this] { SyncDecks(); });
		Refresh();
		return true;
	}
	case BUTTON_SERVER_BOTS_CLOSE: {
		mainGame->HideElement(bot_window);
		return true;
	}
	case BUTTON_SERVER_BOTS: {
		if(bot_window->isVisible()) {
			mainGame->HideElement(bot_window);
			return true;
		}
		const auto room = mainGame->dInfo.secret.game_id;
		{
			std::lock_guard<epro::mutex> lock(mutex);
			bots = Bots{};
			bots.room = room;
			bots.busy = true;
		}
		Do([this, room] { ListBots(room); });
		PlaceBots();
		Refresh();
		mainGame->ShowElement(bot_window);
		return true;
	}
	case BUTTON_SERVER_BOT_ADD: {
		const auto selected = lstBots->getSelected();
		if(selected < 0 || static_cast<size_t>(selected) >= bot_ids.size())
			return true;
		uint32_t room;
		{
			std::lock_guard<epro::mutex> lock(mutex);
			room = bots.room;
			bots.busy = true;
			bots.sent = false;
			bots.error.clear();
		}
		Do([this, room, bot = bot_ids[selected]] { SendBot(room, bot); });
		Refresh();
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
	// The room selects the last deck.
	for(const auto& row : rows) {
		if(!match.ranking.empty() && row.id == match.ranking && !row.deck.empty())
			gGameConfig->lastdeck = row.deck;
	}
	auto& secret = mainGame->dInfo.secret;
	secret.game_id = match.room;
	secret.host = match.host;
	secret.pass = joined_ticket = match.ticket;
	secret.multiplayer = false;
	return_here = true;
	DuelClient::JoinFromDiscord();
}

// The list that the server takes for these words: the title with the fewest other words, not counting dates, and the
// newest of them. See BanlistProvider::GetBanlistByName of Multirole.
static const LFList* FindBanlist(const std::wstring& name) {
	const auto Words = [](const std::wstring& text) {
		std::wistringstream stream(text);
		return std::set<std::wstring>(std::istream_iterator<std::wstring, wchar_t>(stream), {});
	};
	const auto wanted = Words(name);
	const LFList* best = nullptr;
	std::ptrdiff_t best_others = 0;
	for(const auto& list : gdeckManager->_lfList) {
		if(list.listName == name)
			return &list;
		const auto words = Words(list.listName);
		if(wanted.empty() || !std::includes(words.begin(), words.end(), wanted.begin(), wanted.end()))
			continue;
		const auto others = std::count_if(words.begin(), words.end(), [&](const std::wstring& word) {
			return !wanted.count(word) && (word.front() < L'0' || word.front() > L'9');
		});
		if(!best || others < best_others || (others == best_others && list.listName > best->listName)) {
			best = &list;
			best_others = others;
		}
	}
	return best;
}

// Why the server would refuse the deck, or nothing. The lists of the server can be newer: the room checks again.
std::wstring Ranked::CheckDeck(const Ranking& ranking, const std::wstring& name) const {
	if(name.empty())
		return std::wstring{ Str(7202, L"choose a deck.") };
	Deck deck;
	if(!DeckManager::LoadDeckFromFile(Utils::ToPathString(name), deck))
		return epro::format(Str(7203, L"the deck \"{}\" can't be read."), name);
	static constexpr DeckSizes sizes{ { 40, 60 }, { 0, 15 }, { 0, 15 } };
	auto error = DeckManager::CheckDeckSize(deck, sizes);
	if(error.type == DeckError::NONE && ranking.allowed >= 0) {
		error = DeckManager::CheckDeckContent(deck, FindBanlist(ranking.banlist), static_cast<DuelAllowedCards>(ranking.allowed), 0, false);
		for(const auto* pile : { &deck.main, &deck.extra, &deck.side }) {
			for(const auto* card : *pile) {
				if(error.type == DeckError::NONE && (card->ot & SCOPE_PRERELEASE)) {
					error.type = DeckError::UNOFFICIALCARD;
					error.code = card->code;
				}
			}
		}
	}
	if(error.type == DeckError::NONE)
		return {};
	const auto max = static_cast<int>(error.count.maximum);
	return epro::format(L"{}\n{}", name, DuelClient::GetDeckErrorText(error.type, error.code, error.count.current,
																	  static_cast<int>(error.count.minimum), max, max, max));
}

void Ranked::RefreshDecks() {
	std::vector<std::wstring> decks;
	for(auto& file : Utils::FindFiles(DeckManager::GetDeckFolder(), { EPRO_TEXT("ydk") })) {
		file.erase(file.size() - 4);
		decks.emplace_back(Utils::ToUnicodeIfNeeded(file));
	}
	for(auto& row : rows) {
		row.cbDeck->clear();
		for(const auto& deck : decks)
			row.cbDeck->addItem(deck.data());
		// A deck that is gone is not replaced by another one.
		const auto it = std::find(decks.begin(), decks.end(), row.deck);
		row.cbDeck->setSelected(it == decks.end() ? -1 : static_cast<irr::s32>(it - decks.begin()));
	}
}

void Ranked::SaveChoice() {
	auto choice = nlohmann::json::object();
	for(const auto& row : rows) {
		if(!row.id.empty())
			choice[row.id] = { { "deck", BufferIO::EncodeUTF8(row.deck) }, { "search", row.chkSearch->isChecked() } };
	}
	if(!choice.empty())
		gGameConfig->rankedChoice = choice.dump();
}

void Ranked::RefreshRankings(const State& now) {
	const bool visible = now.phase == State::SIGNED_IN && !now.rankings.empty();
	const auto& rect = visible ? text_below : text_alone;
	if(stText->getRelativePosition() != rect)
		stText->setRelativePosition(rect);
	for(auto* header : stHeaders)
		header->setVisible(visible);
	const auto set = [](auto* element, const std::wstring& text) {
		if(text != element->getText())
			element->setText(text.data());
	};
	set(stHeaders[0], now.name);
	const bool free = !now.busy && !now.searching && !now.playing;
	bool loaded = false;
	for(size_t i = 0; i < rows.size(); ++i) {
		auto& row = rows[i];
		const bool shown_row = visible && i < now.rankings.size();
		row.chkSearch->setVisible(shown_row);
		row.cbDeck->setVisible(shown_row);
		for(auto* number : row.stNumbers)
			number->setVisible(shown_row);
		if(!shown_row)
			continue;
		const auto& ranking = now.rankings[i];
		if(row.id != ranking.id) {
			row.id = ranking.id;
			row.deck = gGameConfig->lastdeck;
			row.chkSearch->setText(ranking.name.data());
			const auto choice = nlohmann::json::parse(gGameConfig->rankedChoice, nullptr, false);
			if(const auto it = choice.is_object() ? choice.find(row.id) : choice.end(); it != choice.end() && it->is_object()) {
				row.deck = BufferIO::DecodeUTF8(TextOf(*it, "deck"));
				row.chkSearch->setChecked(FlagOf(*it, "search"));
			}
			loaded = true;
		} else if(const auto selected = row.cbDeck->getSelected(); selected >= 0)
			row.deck = row.cbDeck->getItem(selected);
		if(now.searching)
			row.chkSearch->setChecked(std::find(now.searching_rankings.begin(), now.searching_rankings.end(), row.id) != now.searching_rankings.end());
		if(row.chkSearch->isEnabled() != free)
			row.chkSearch->setEnabled(free);
		if(row.cbDeck->isEnabled() != free)
			row.cbDeck->setEnabled(free);
		set(row.stNumbers[0], epro::to_wstring(ranking.rating));
		set(row.stNumbers[1], epro::format(L"{}-{}-{}", ranking.wins, ranking.losses, ranking.draws));
		set(row.stNumbers[2], ranking.position ? epro::to_wstring(ranking.position) : std::wstring{ L"-" });
	}
	if(loaded)
		RefreshDecks();
}

static void SetPhoto(irr::gui::IGUIImage* image, irr::video::ITexture* photo) {
	if(image->getImage() != photo)
		image->setImage(photo);
	if(image->isVisible() != (photo != nullptr))
		image->setVisible(photo != nullptr);
}

// The name and the photo out of the ranked window: in the main menu, the list of rooms and the room.
void Ranked::RefreshAccount(const State& now) {
	const bool signed_in = now.phase == State::SIGNED_IN;
	const auto PhotoFor = [&](irr::gui::IGUIImage* image, const std::string& key) {
		SetPhoto(image, GetPhoto(key, image->getRelativePosition().getWidth()));
	};
	const auto set = [](auto* element, epro::wstringview text) {
		if(text != element->getText())
			element->setText(std::wstring{ text }.data());
	};
	if(mainGame->btnAccount) {
		set(mainGame->btnAccount, !signed_in ? Str(7179, L"Sign in with Discord") : now.name.empty() ? Str(7193, L"Connecting...") : epro::wstringview{ now.name });
		PhotoFor(imgMenuPhoto, now.photo);
	}
	PhotoFor(imgPhoto, stHeaders[0]->isVisible() ? now.photo : std::string{});
	// The server of the accounts takes the name from the account.
	const auto selected = mainGame->serverChoice->getSelected();
	const auto& servers = ServerLobby::serversVector;
	const bool own = signed_in && !now.pass.empty() && selected >= 0 && static_cast<size_t>(selected) < servers.size()
		&& servers[selected].duelport == now.server.port && servers[selected].address == now.server_name;
	if(mainGame->stAccountOnline->isVisible() != own) {
		mainGame->stAccountOnline->setVisible(own);
		mainGame->ebNickNameOnline->setVisible(!own);
	}
	set(mainGame->stAccountOnline, now.name);
	PhotoFor(mainGame->imgAccountOnline, own ? now.photo : std::string{});
	if(mainGame->wHostPrepare->isVisible()) {
		for(int i = 0; i < 6; ++i)
			PhotoFor(mainGame->imgHostPrepPhoto[i], mainGame->dInfo.photos[i]);
	}
}

// The button in the room of the player, and the window that it opens.
void Ranked::RefreshBots(const State& now) {
	const auto& info = mainGame->dInfo;
	const bool team = info.HasFieldFlag(DUEL_BOSS); // 2 or 3 players, and the last place is for the boss
	const bool in_room = mainGame->wHostPrepare->isVisible() && !mainGame->IsFading(mainGame->wHostPrepare) && info.isInLobby
		&& mainGame->isHostingOnline && DuelClient::IsHost() && info.secret.game_id && (team || (info.team1 == 1 && info.team2 == 1));
	const bool here = in_room && now.phase == State::SIGNED_IN && !now.server_name.empty() && now.server == info.secret.host;
	if(btnBots->isVisible() != here)
		btnBots->setVisible(here);
	const auto title = team ? Str(7236, L"Choose a boss") : Str(7214, L"Add a bot");
	for(auto* element : std::initializer_list<irr::gui::IGUIElement*>{ btnBots, bot_window }) {
		if(title != element->getText())
			element->setText(title.data());
	}
	if(!bot_window->isVisible() || mainGame->IsFading(bot_window))
		return;
	Bots list;
	{
		std::lock_guard<epro::mutex> lock(mutex);
		list = bots;
	}
	const auto place = team ? info.team1 - 1 : 1 - info.player_type;
	const bool taken = place >= 0 && *mainGame->stHostPrepDuelist[place]->getText();
	// The bot is there, or this is another room or a duel.
	if(!in_room || list.room != info.secret.game_id || (list.sent && taken)) {
		mainGame->HideElement(bot_window);
		return;
	}
	PlaceBots();
	std::vector<std::string> ids;
	for(const auto& bot : list.list)
		ids.push_back(bot.id);
	if(ids != bot_ids) {
		bot_ids = std::move(ids);
		lstBots->clear();
		for(const auto& bot : list.list)
			lstBots->addItem(bot.boss ? epro::format(Str(7225, L"Boss: {}"), bot.name).data() : bot.name.data());
	}
	const bool waiting = list.sent && Clock::now() < list.sent_at + 40s;
	std::wstring text;
	if(!list.error.empty())
		text = list.error;
	else if(list.busy)
		text = list.known ? Str(7217, L"Calling the bot...") : Str(7218, L"Looking for bots...");
	else if(waiting)
		text = team ? Str(7237, L"The boss is on its way...") : Str(7219, L"The bot is on its way...");
	else if(list.sent)
		text = Str(7220, L"The bot did not come. Try again.");
	else if(taken)
		text = Str(7221, L"The other place is taken. Free it with X to add a bot.");
	else if(team && list.known && list.list.empty())
		text = Str(7238, L"This server has no boss at the moment.");
	else if(list.known && list.list.empty())
		text = Str(7222, L"No bot has a deck for the rules of this room.");
	else if(lstBots->getSelected() < 0)
		text = team ? Str(7239, L"Choose who you duel against. Everyone in the room must be ready to start.") : list.boss_away ? Str(7227, L"For a boss, the room needs a ban list, only official cards and the usual rules.")
			: Str(7223, L"Choose the deck that the bot plays.");
	else if(static_cast<size_t>(lstBots->getSelected()) < list.list.size() && list.list[lstBots->getSelected()].boss)
		text = team ? Str(7240, L"A player goes first, and the boss has a turn after each of you. Its rules are on its Skill card. It has 8000 LP for each player.") : Str(7226, L"You go first. The rules of the boss are on its Skill card, and the ban list does not limit it.");
	else if(list.others)
		text = epro::format(Str(7224, L"{} more have no deck for the rules of this room."), list.others);
	if(text != stBots->getText())
		stBots->setText(text.data());
	const bool can_add = here && !list.busy && !waiting && !taken && lstBots->getSelected() >= 0;
	if(btnAddBot->isEnabled() != can_add)
		btnAddBot->setEnabled(can_add);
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
	RefreshAccount(now);
	RefreshBots(now);
	const bool can_enter = !now.match.id.empty();
	std::wstring status = now.error;
	set(window, signed_in ? Str(7170, L"Ranked") : Str(7179, L"Sign in with Discord"));
	if(!signed_in) {
		set(stText, now.phase == State::SIGNED_OUT
			? Str(7177, L"Play on the MASQPro server with your Discord name and photo. Sign in opens your browser, where Discord says who you are.\n\nLAN, duels against the computer, replays and the deck editor need no account.")
			: now.phase == State::WAITING_BROWSER
			? Str(7206, L"Sign in with Discord in the browser that opened. MASQPro then continues by itself.\n\nIf the browser can't come back here, use a code instead.")
			: now.app_link
			? Str(7207, L"Sign in with Discord in the browser that opened, then choose Open MASQPro there. If it does not open, type the code of that page here:")
			: Str(7178, L"Sign in with Discord in the browser that opened. The page then shows a code. Type it here:"));
		set(btnMain, now.phase == State::SIGNED_OUT ? Str(7179, L"Sign in with Discord")
			: now.phase == State::WAITING_BROWSER ? Str(7208, L"Use a code instead") : Str(7180, L"Confirm code"));
		set(btnAccount, Str(7181, L"Cancel"));
	} else {
		set(stText, now.known ? Str(7185, L"Best of 3. Leaving a match loses it. The ladder shows players with 10 matches.") : epro::wstringview{});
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
	if(now.phase == State::WAITING_CODE && !ebCode->isVisible()) {
		ebCode->setVisible(true);
		mainGame->env->setFocus(ebCode);
	}
	ebCode->setVisible(now.phase == State::WAITING_CODE);
	btnAccount->setVisible(now.phase != State::SIGNED_OUT);
	btnDelete->setVisible(signed_in);
	btnDelete->setEnabled(!now.busy && !now.playing);
	btnSync->setVisible(signed_in);
	btnSync->setEnabled(!now.busy && !now.playing);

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
	if(decks_synced.exchange(false))
		RefreshDecks();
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
		RefreshDecks();
		mainGame->ShowElement(window);
		Do([this] { Poll(); });
	}
	Refresh();
}

}

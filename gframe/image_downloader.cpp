#include "image_downloader.h"
#include <cerrno>
#include <array>
#include "logging.h"
#include "utils.h"
#include "game_config.h"
#include "file_stream.h"
#include "fmt.h"
#include "curl.h"
#include "data_manager.h"

namespace ygo {

struct curl_payload {
	FILE* stream;
	size_t header_written;
	std::array<uint8_t, 8> header;
};

ImageDownloader::ImageDownloader() : stop_threads(false) {
	download_threads.reserve(gGameConfig->imageDownloadThreads);
	for(int i = 0; i < gGameConfig->imageLoadThreads; ++i)
		download_threads.emplace_back(&ImageDownloader::DownloadPic, this);
}
ImageDownloader::~ImageDownloader() {
	StopHdPack();
	if(hd_pack_thread.joinable())
		hd_pack_thread.join();
	{
		std::lock_guard<epro::mutex> lck(pic_download);
		stop_threads = true;
		cv.notify_all();
	}
	for(auto& thread : download_threads)
		thread.join();
}
void ImageDownloader::AddDownloadResource(PicSource src) {
	pic_urls.push_back(src);
}

static constexpr std::array<uint8_t, 8> pngheader{ 0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a };
static constexpr std::array<uint8_t, 3> jpgheader{ 0xff, 0xd8, 0xff };

enum headerType : uint8_t {
	UNK_FILE,
	PNG_FILE,
	JPG_FILE,
};

static headerType ImageHeaderType(const std::array<uint8_t, 8>& header) {
	if(pngheader == header)
		return PNG_FILE;
	if(!memcmp(jpgheader.data(), header.data(), jpgheader.size()))
		return JPG_FILE;
	return UNK_FILE;
}
static size_t write_data(char *ptr, size_t size, size_t nmemb, void *userdata) {
	static constexpr auto header_size = sizeof(curl_payload::header);
	auto data = static_cast<curl_payload*>(userdata);
	const size_t nbytes = size * nmemb;
	if(data->header_written < header_size) {
		auto increase = std::min(nbytes, header_size - data->header_written);
		memcpy(&data->header[data->header_written], ptr, increase);
		data->header_written += increase;
		if(data->header_written == header_size && ImageHeaderType(data->header) == UNK_FILE)
			return 0xffffffff;
	}
	FILE* out = data->stream;
	// a short write (full disk) stops the download instead of leaving a cut image
	return fwrite(ptr, 1, nbytes, out);
}
static epro::path_stringview GetExtension(const std::array<uint8_t, 8>& header) {
	switch(ImageHeaderType(header)) {
		case PNG_FILE:
			return EPRO_TEXT(".png");
		case JPG_FILE:
			return EPRO_TEXT(".jpg");
		default:
			return EPRO_TEXT("");
	}
}
// ends the transfer of a stopped pack at once, so that closing the game doesn't wait for a slow server
static int abort_if_stopped(void* stop, curl_off_t, curl_off_t, curl_off_t, curl_off_t) {
	return static_cast<std::atomic<bool>*>(stop)->load() ? 1 : 0;
}
void ImageDownloader::DownloadPic() {
	Utils::SetThreadName("PicDownloader");
	auto curl = curl_easy_init();
	if(curl == nullptr) {
		ErrorLog("Failed to start downloader thread");
		return;
	}
	curl_payload payload;
	char curl_error_buffer[CURL_ERROR_SIZE];
	curl_easy_setopt(curl, CURLOPT_ERRORBUFFER, curl_error_buffer);
	curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, write_data);
	curl_easy_setopt(curl, CURLOPT_WRITEDATA, &payload);
	curl_easy_setopt(curl, CURLOPT_FAILONERROR, 1L);
	curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, 30L);
	curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 1L);
	if(gGameConfig->ssl_certificate_path.size() && Utils::FileExists(Utils::ToPathString(gGameConfig->ssl_certificate_path)))
		curl_easy_setopt(curl, CURLOPT_CAINFO, gGameConfig->ssl_certificate_path.data());
	auto SetPayloadAndUrl = [&payload, &curl](epro::stringview url, FILE* stream) {
		payload.stream = stream;
		payload.header_written = 0;
		curl_easy_setopt(curl, CURLOPT_URL, url.data());
	};
	while(true) {
		std::unique_lock<epro::mutex> lck(pic_download);
		if(stop_threads) {
			curl_easy_cleanup(curl);
			return;
		}
		while(to_download.empty()) {
			cv.wait(lck);
			if(stop_threads) {
				curl_easy_cleanup(curl);
				return;
			}
		}
		auto file = std::move(to_download.front());
		to_download.pop_front();
		auto type = file.type;
		auto code = file.code;
		auto& map_elem = downloading_images[type][code];
		map_elem.status = downloadStatus::DOWNLOADING;
		lck.unlock();
		auto name = epro::format(EPRO_TEXT("./pics/temp/{}"), code);
		if(type == imgType::THUMB)
			type = imgType::ART;
		epro::path_stringview dest;
		switch(type) {
			case imgType::ART:
			case imgType::THUMB: {
				dest = EPRO_TEXT("./pics/{}"sv);
				break;
			}
			case imgType::FIELD: {
				dest = EPRO_TEXT("./pics/field/{}"sv);
				name.append(EPRO_TEXT("_f"));
				break;
			}
			case imgType::COVER: {
				dest = EPRO_TEXT("./pics/cover/{}"sv);
				name.append(EPRO_TEXT("_c"));
				break;
			}
			case imgType::DOMAIN_ART: {
				dest = EPRO_TEXT("./pics/domain/{}"sv);
				name.append(EPRO_TEXT("_d"));
				break;
			}
			case imgType::HD_ART: {
				dest = EPRO_TEXT("./pics/hd/{}"sv);
				name.append(EPRO_TEXT("_h"));
				break;
			}
		}
		// images the usual one is the fallback of: a server that doesn't answer is left alone for a while
		const bool has_fallback = type == imgType::DOMAIN_ART || type == imgType::HD_ART;
		const auto pic_name = type == imgType::DOMAIN_ART ? GetDomainPicName(code) : epro::format("{}", code);
		auto dest_folder = epro::format(dest, Utils::ToPathString(pic_name));
		CURLcode res{ static_cast<CURLcode>(1) };
		for(auto& src : pic_urls) {
			if(src.type != type)
				continue;
			// the usual image waits for this one: don't let every card wait for a server that doesn't answer
			if(has_fallback && IsUnreachable(src.url))
				continue;
			curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, has_fallback ? 5L : 30L);
			curl_easy_setopt(curl, CURLOPT_LOW_SPEED_LIMIT, has_fallback ? 1000L : 0L);
			curl_easy_setopt(curl, CURLOPT_LOW_SPEED_TIME, has_fallback ? 5L : 0L);
			auto fp = fileopen(name.data(), "wb");
			if(fp == nullptr) {
				if(gGameConfig->logDownloadErrors) {
					ygo::ErrorLog("Failed opening {} for write.", Utils::ToUTF8IfNeeded(name));
					ygo::ErrorLog("Error: {}.", strerror(errno));
				}
				continue;
			}
			SetPayloadAndUrl(epro::format(src.url, pic_name), fp);
			res = curl_easy_perform(curl);
			fclose(fp);
			if(res == CURLE_OK) {
				const auto ext = GetExtension(payload.header);
				dest_folder.append(ext.data(), ext.size());
				if(!Utils::FileMove(name, dest_folder))
					Utils::FileDelete(name);
				break;
			}
			if(has_fallback && res != CURLE_HTTP_RETURNED_ERROR)
				SetUnreachable(src.url);
			if(gGameConfig->logDownloadErrors) {
				ygo::ErrorLog("Failed downloading pic for {}", code);
				ygo::ErrorLog("Curl error: ({}) {} ({})", res, curl_easy_strerror(res), curl_error_buffer);
			}
			Utils::FileDelete(name);
		}
		lck.lock();
		if(res == CURLE_OK) {
			map_elem.status = downloadStatus::DOWNLOADED;
			map_elem.path = std::move(dest_folder);
		} else
			map_elem.status = downloadStatus::DOWNLOAD_ERROR;
	}
}
bool ImageDownloader::HasHdSource() const {
	for(const auto& src : pic_urls) {
		if(src.type == imgType::HD_ART)
			return true;
	}
	return false;
}
void ImageDownloader::StartHdPack(std::vector<uint32_t> codes) {
	if(hd_pack_running || !HasHdSource())
		return;
	if(hd_pack_thread.joinable())
		hd_pack_thread.join();
	hd_pack_stop = false;
	hd_pack_failed = false;
	hd_pack_done = 0;
	hd_pack_missing = 0;
	hd_pack_total = codes.size();
	hd_pack_running = true;
	hd_pack_thread = epro::thread(&ImageDownloader::DownloadHdPack, this, std::move(codes));
}
void ImageDownloader::StopHdPack() {
	hd_pack_stop = true;
}
ImageDownloader::HdPackStatus ImageDownloader::GetHdPackStatus() const {
	return { hd_pack_running, hd_pack_failed, hd_pack_done, hd_pack_total, hd_pack_missing };
}
// One file at a time, on its own connection: the cards on the screen don't wait behind the pack, and one player
// doesn't take the whole line of the server
void ImageDownloader::DownloadHdPack(std::vector<uint32_t> codes) {
	Utils::SetThreadName("HdPack");
	auto curl = curl_easy_init();
	if(curl == nullptr) {
		hd_pack_failed = true;
		hd_pack_running = false;
		return;
	}
	curl_payload payload;
	curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, write_data);
	curl_easy_setopt(curl, CURLOPT_WRITEDATA, &payload);
	curl_easy_setopt(curl, CURLOPT_FAILONERROR, 1L);
	curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, 30L);
	curl_easy_setopt(curl, CURLOPT_LOW_SPEED_LIMIT, 1000L);
	curl_easy_setopt(curl, CURLOPT_LOW_SPEED_TIME, 30L);
	curl_easy_setopt(curl, CURLOPT_NOPROGRESS, 0L);
	curl_easy_setopt(curl, CURLOPT_XFERINFOFUNCTION, abort_if_stopped);
	curl_easy_setopt(curl, CURLOPT_XFERINFODATA, &hd_pack_stop);
	curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 1L);
	if(gGameConfig->ssl_certificate_path.size() && Utils::FileExists(Utils::ToPathString(gGameConfig->ssl_certificate_path)))
		curl_easy_setopt(curl, CURLOPT_CAINFO, gGameConfig->ssl_certificate_path.data());
	int errors_in_a_row = 0;
	for(const auto code : codes) {
		if(hd_pack_stop)
			break;
		const auto dest = epro::format(EPRO_TEXT("./pics/hd/{}"), code);
		if(Utils::FileExists(dest + EPRO_TEXT(".jpg")) || Utils::FileExists(dest + EPRO_TEXT(".png"))) {
			++hd_pack_done;
			continue;
		}
		const auto name = epro::format(EPRO_TEXT("./pics/temp/{}_p"), code);
		bool saved = false;
		bool not_found = false;
		for(const auto& src : pic_urls) {
			if(src.type != imgType::HD_ART)
				continue;
			auto fp = fileopen(name.data(), "wb");
			if(fp == nullptr)
				break;
			payload.stream = fp;
			payload.header_written = 0;
			const auto url = epro::format(src.url, code);
			curl_easy_setopt(curl, CURLOPT_URL, url.data());
			const auto res = curl_easy_perform(curl);
			const bool closed = fclose(fp) == 0;
			if(res == CURLE_OK && closed) {
				const auto ext = GetExtension(payload.header);
				saved = Utils::FileMove(name, dest + epro::path_string{ ext.data(), ext.size() });
			} else {
				long http_code = 0;
				curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &http_code);
				not_found = http_code == 404;
			}
			if(saved)
				break;
			Utils::FileDelete(name);
		}
		if(hd_pack_stop && !saved)
			break;
		if(saved) {
			errors_in_a_row = 0;
		} else if(not_found) {
			errors_in_a_row = 0;
			++hd_pack_missing;
		} else if(++errors_in_a_row >= 5) {
			hd_pack_failed = true;
			break;
		}
		++hd_pack_done;
	}
	curl_easy_cleanup(curl);
	hd_pack_running = false;
}
bool ImageDownloader::IsUnreachable(const std::string& url) {
	std::lock_guard<epro::mutex> lk(domain_lock);
	const auto found = unreachable_until.find(url);
	return found != unreachable_until.end() && std::chrono::steady_clock::now() < found->second;
}
void ImageDownloader::SetUnreachable(const std::string& url) {
	std::lock_guard<epro::mutex> lk(domain_lock);
	unreachable_until[url] = std::chrono::steady_clock::now() + std::chrono::minutes(5);
}
// <passcode>-<FNV-1a of the Domain text>, the same as in tools/domain_images/cards.py: a corrected text has a new
// name, so the image of an older text is never shown
const std::string& ImageDownloader::GetDomainPicName(uint32_t code) {
	std::lock_guard<epro::mutex> lk(domain_lock);
	const auto found = domain_names.find(code);
	if(found != domain_names.end())
		return found->second;
	auto& name = domain_names[code];
	const auto text = gDataManager->GetDomainText(code);
	if(!text.empty()) {
		uint32_t hash = 0x811c9dc5;
		for(const auto c : text)
			hash = (hash ^ static_cast<uint8_t>(c)) * 0x01000193;
		name = epro::format("{}-{:08x}", code, hash);
	}
	return name;
}
void ImageDownloader::AddToDownloadQueue(uint32_t code, imgType type) {
	if(type == imgType::THUMB)
		type = imgType::ART;
	std::lock_guard<epro::mutex> lck(pic_download);
	if(stop_threads)
		return;
	auto& map = downloading_images[type];
	if(map.find(code) == map.end()) {
		map[code].status = downloadStatus::DOWNLOADING;
		to_download.emplace_back(downloadParam{ code, type });
		cv.notify_one();
	}
}
ImageDownloader::downloadStatus ImageDownloader::GetDownloadStatus(uint32_t code, imgType type) {
	if(type == imgType::THUMB)
		type = imgType::ART;
	std::lock_guard<epro::mutex> lk(pic_download);
	auto it = downloading_images[type].find(code);
	if(it == downloading_images[type].end())
		return downloadStatus::NONE;
	return it->second.status;
}
epro::path_stringview ImageDownloader::GetDownloadPath(uint32_t code, imgType type) {
	if(type == imgType::THUMB)
		type = imgType::ART;
	std::lock_guard<epro::mutex> lk(pic_download);
	auto it = downloading_images[type].find(code);
	if(it == downloading_images[type].end())
		return EPRO_TEXT("");
	return it->second.path;
}
}

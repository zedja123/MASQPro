#ifndef IMAGE_DOWNLOADER_H
#define IMAGE_DOWNLOADER_H
#include <memory>
#include "epro_mutex.h"
#include "epro_condition_variable.h"
#include "epro_thread.h"
#include <vector>
#include <atomic>
#include <chrono>
#include <deque>
#include <map>
#include "text_types.h"

namespace ygo {
#ifndef IMGTYPE
#define IMGTYPE
enum imgType {
	ART,
	FIELD,
	COVER,
	DOMAIN_ART, // the card with its text for Domain with 3 or 4 players
	HD_ART,     // the card from the optional HD pack
	THUMB
};
#endif

class ImageDownloader {
public:
	enum class downloadStatus {
		DOWNLOADING,
		DOWNLOAD_ERROR,
		DOWNLOADED,
		NONE
	};
	struct PicSource {
		std::string url;
		imgType type;
	};
	ImageDownloader();
	~ImageDownloader();
	void AddDownloadResource(PicSource src);
	downloadStatus GetDownloadStatus(uint32_t code, imgType type);
	epro::path_stringview GetDownloadPath(uint32_t code, imgType type);
	void AddToDownloadQueue(uint32_t code, imgType type);
	// name (without extension) of the image of a card with its Domain text, empty if the text is the printed one
	const std::string& GetDomainPicName(uint32_t code);

	// The whole HD pack: downloads into pics/hd every card of the list that isn't there yet
	struct HdPackStatus {
		bool running;
		bool failed; // stopped by itself: the server doesn't answer or the files can't be written
		size_t done;
		size_t total;
		size_t missing; // cards without an HD image
	};
	bool HasHdSource() const;
	void StartHdPack(std::vector<uint32_t> codes);
	// asks the download to stop, without waiting for it
	void StopHdPack();
	HdPackStatus GetHdPackStatus() const;
private:
	struct downloadParam {
		uint32_t code;
		imgType type;
	};
	struct downloadReturn {
		downloadStatus status;
		epro::path_string path;
	};
	using downloading_map = std::map<uint32_t/*code*/, downloadReturn>; /*if the value is not found, the download hasn't started yet*/
	void DownloadPic();
	void DownloadHdPack(std::vector<uint32_t> codes);
	epro::thread hd_pack_thread;
	std::atomic<bool> hd_pack_stop{ false };
	std::atomic<bool> hd_pack_running{ false };
	std::atomic<bool> hd_pack_failed{ false };
	std::atomic<size_t> hd_pack_done{ 0 };
	std::atomic<size_t> hd_pack_total{ 0 };
	std::atomic<size_t> hd_pack_missing{ 0 };
	downloading_map downloading_images[5];
	std::deque<downloadParam> to_download;
	std::pair<std::atomic<int>, std::atomic<int>> sizes[3];
	epro::mutex pic_download;
	bool IsUnreachable(const std::string& url);
	void SetUnreachable(const std::string& url);
	epro::mutex domain_lock;
	std::map<std::string/*url*/, std::chrono::steady_clock::time_point> unreachable_until;
	std::map<uint32_t/*code*/, std::string> domain_names;
	epro::condition_variable cv;
	bool stop_threads;
	std::vector<PicSource> pic_urls;
	std::vector<epro::thread> download_threads;
};

extern ImageDownloader* gImageDownloader;

}


#endif //IMAGE_DOWNLOADER_H

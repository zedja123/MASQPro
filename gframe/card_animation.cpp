#include "card_animation.h"
#include <mutex>
#include <IImage.h>
#include <ITexture.h>
#include <IVideoDriver.h>
#include "fmt.h"
#include "utils.h"

namespace ygo {

CardAnimations::CardAnimations() {
	thread = epro::thread(&CardAnimations::Load, this);
}
CardAnimations::~CardAnimations() {
	{
		std::lock_guard<epro::mutex> guard(lock);
		stop = true;
		requested.notify_all();
	}
	thread.join();
	for(auto& result : results) {
		if(result.image)
			result.image->drop();
	}
}
void CardAnimations::Load() {
	Utils::SetThreadName("CardAnimations");
	while(true) {
		std::unique_lock<epro::mutex> guard(lock);
		while(requests.empty() && !stop)
			requested.wait(guard);
		if(stop)
			return;
		auto request = std::move(requests.front());
		requests.pop_front();
		guard.unlock();
		irr::video::IImage* image = nullptr;
		for(const auto& dir : request.dirs) {
			if(dir == EPRO_TEXT("archives"))
				continue;
			const auto file = epro::format(EPRO_TEXT("{}animated/{}.jpg"), dir, request.code);
			if(!Utils::FileExists(file))
				continue;
			image = driver->createImageFromFile({ file.data(), static_cast<irr::u32>(file.size()) });
			if(image)
				break;
		}
		guard.lock();
		results.push_back({ request.code, request.generation, image });
	}
}
void CardAnimations::Update(uint32_t delta_ms) {
	time += delta_ms;
	++drawn_frames;
	Result result;
	{
		std::lock_guard<epro::mutex> guard(lock);
		if(results.empty())
			return;
		result = results.front();
		results.pop_front();
	}
	if(!result.image)
		return; // the card stays in the map, as one without an animation
	const auto dim = result.image->getDimension();
	// asked for before the last Clear(), or not a sheet
	if(result.generation == generation && dim.Width >= SIZE && dim.Height >= SIZE && dim.Width % SIZE == 0
	   && dim.Height % SIZE == 0 && dim.Width <= SIDE * SIZE && dim.Height <= SIDE * SIZE) {
		auto& sheet = sheets[result.code];
		const auto name = epro::format("card_animation/{}", result.code);
		sheet.texture = driver->addTexture(name.data(), result.image);
		sheet.columns = dim.Width / SIZE;
		sheet.rows = dim.Height / SIZE;
		sheet.last_used = time;
		sheet.loading = false;
		Evict();
	}
	result.image->drop();
}
// Removes the sheet that has not been drawn for the longest time.
void CardAnimations::Evict() {
	size_t loaded = 0;
	auto oldest = sheets.end();
	for(auto it = sheets.begin(); it != sheets.end(); ++it) {
		if(!it->second.texture)
			continue;
		++loaded;
		if(oldest == sheets.end() || it->second.last_used < oldest->second.last_used)
			oldest = it;
	}
	// with more cards than that on screen, keep them all instead of reading them again in each frame
	if(loaded > KEPT && time - oldest->second.last_used > 1000) {
		driver->removeTexture(oldest->second.texture);
		sheets.erase(oldest);
	}
}
bool CardAnimations::GetFrame(uint32_t code, const std::vector<epro::path_string>& dirs, Playback& playback, uint32_t location, bool loop, Frame& frame) {
	if(!code || !driver)
		return false;
	const auto found = sheets.find(code);
	if(found == sheets.end()) {
		sheets[code];
		std::lock_guard<epro::mutex> guard(lock);
		requests.push_back({ code, generation, dirs });
		requested.notify_one();
		return false;
	}
	auto& sheet = found->second;
	if(sheet.loading)
		return false;
	sheet.last_used = time;
	// it appears here only now
	if(playback.code != code || playback.location != location || playback.drawn + 1 < drawn_frames) {
		playback.code = code;
		playback.location = location;
		playback.start = time;
	}
	playback.drawn = drawn_frames;
	const uint32_t count = sheet.columns * sheet.rows;
	const uint64_t played = (loop ? time : time - playback.start) * FPS / 1000;
	if(!loop && played >= count)
		return false;
	const auto index = static_cast<uint32_t>(played % count);
	const float width = static_cast<float>(sheet.columns * SIZE), height = static_cast<float>(sheet.rows * SIZE);
	const float x = static_cast<float>(index % sheet.columns * SIZE), y = static_cast<float>(index / sheet.columns * SIZE);
	// half a pixel inside, so that the next frame doesn't show at the edges
	frame.texture = sheet.texture;
	frame.uv = { (x + 0.5f) / width, (y + 0.5f) / height, (x + SIZE - 0.5f) / width, (y + SIZE - 0.5f) / height };
	return true;
}
void CardAnimations::Clear() {
	++generation;
	{
		std::lock_guard<epro::mutex> guard(lock);
		requests.clear();
	}
	for(auto& sheet : sheets) {
		if(sheet.second.texture)
			driver->removeTexture(sheet.second.texture);
	}
	sheets.clear();
}

}

#ifndef CARD_ANIMATION_H
#define CARD_ANIMATION_H

#include <cstdint>
#include <deque>
#include <unordered_map>
#include <vector>
#include <rect.h>
#include "epro_condition_variable.h"
#include "epro_mutex.h"
#include "epro_thread.h"
#include "text_types.h"

namespace irr {
namespace video {
class IImage;
class ITexture;
class IVideoDriver;
}
}

namespace ygo {

// Animated cards: pics/animated/<passcode>.jpg is a sheet of frames of 128x128 pixels, left to right and then top to
// bottom, all of them shown at 24 per second over the art window of the card. They loop, or play once each time the
// card appears and then leave the picture as it is.
class CardAnimations {
public:
	// The art window, as parts of the whole card picture.
	static constexpr float LEFT = 0.1243f, TOP = 0.181f, RIGHT = 0.873f, BOTTOM = 0.701f;
	struct Frame {
		irr::video::ITexture* texture;
		irr::core::rect<float> uv;
	};
	// One place that shows an animated card, to know when the card appeared there.
	struct Playback {
		uint32_t code{ 0 };
		uint32_t location{ 0 };
		uint64_t start{ 0 };
		uint64_t drawn{ 0 };
	};
	CardAnimations();
	~CardAnimations();
	void SetDriver(irr::video::IVideoDriver* video_driver) {
		driver = video_driver;
	}
	// Once in each drawn frame: moves the animations on and takes over a sheet that was read meanwhile.
	void Update(uint32_t delta_ms);
	// The frame to draw now, if the card has an animation and it is read already. The first call asks for it.
	// Without loop, there is none any more after the last frame, until another card or location is shown in this
	// place, or the card was not drawn there for a frame.
	bool GetFrame(uint32_t code, const std::vector<epro::path_string>& dirs, Playback& playback, uint32_t location, bool loop, Frame& frame);
	// Forgets every sheet, also which cards have none.
	void Clear();
private:
	static constexpr uint32_t SIZE = 128;
	static constexpr uint32_t FPS = 24;
	// frames in a row or a column of a sheet at most: 2048 pixels
	static constexpr uint32_t SIDE = 16;
	// sheets kept in video memory, each at most 16 MB
	static constexpr size_t KEPT = 12;
	struct Sheet {
		irr::video::ITexture* texture{ nullptr };
		uint32_t columns{ 0 };
		uint32_t rows{ 0 };
		uint64_t last_used{ 0 };
		bool loading{ true };
	};
	struct Request {
		uint32_t code;
		uint32_t generation;
		std::vector<epro::path_string> dirs;
	};
	struct Result {
		uint32_t code;
		uint32_t generation;
		irr::video::IImage* image;
	};
	void Load();
	void Evict();
	irr::video::IVideoDriver* driver{ nullptr };
	std::unordered_map<uint32_t, Sheet> sheets;
	uint64_t time{ 0 };
	uint64_t drawn_frames{ 0 };
	uint32_t generation{ 0 };
	epro::mutex lock;
	epro::condition_variable requested;
	std::deque<Request> requests;
	std::deque<Result> results;
	bool stop{ false };
	epro::thread thread;
};

}

#endif // CARD_ANIMATION_H

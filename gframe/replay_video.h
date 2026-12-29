#ifndef REPLAY_VIDEO_H
#define REPLAY_VIDEO_H

#include <cstdint>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include "cli_args.h"
#include "compiler_features.h"
#include "config.h"

namespace ygo {

class SoundRecorder;

// "MASQPro -render-replay <file.yrpX> -render-to <file or pipe>" plays a replay from the start to the end, writes each
// frame there as a PPM image and closes. For the program that turns it into a video, such as
// "ffmpeg -f image2pipe -c:v ppm -framerate 30 -i <pipe> replay.mp4". See docs/replay_video.md.
// "-render-sound-to <file>" also writes the sound effects, as a WAV file.
//
// The time of the duel is that of the frames, not that of the clock: a slow computer needs longer, but gives the same
// video, and a fast one doesn't wait. It stands still while a card image loads or the replay is being read.
class ReplayVideo {
public:
	static constexpr uint32_t FPS = 30;
	~ReplayVideo();
	bool IsOn() const {
		return output != nullptr;
	}
	// False if the replay or the output can't be opened: nothing to play.
	bool Start(const args_t& args);
	// Milliseconds since the last frame, for the animations.
	uint32_t NextDelta();
	// Before the drawing of a frame.
	void BeginFrame();
	// After it, with gMutex locked.
	void EndFrame();
	// Writes the frame that was just drawn, if it is a new one. Before it goes to the screen. False if nobody reads it any more.
	bool Write();
	// The replay ended. Called by its thread.
	void Finish() {
		finished = true;
	}
	bool IsFinished() const {
		return finished;
	}
	int ExitCode() const {
		return failed || frames == 0 ? EXIT_FAILURE : EXIT_SUCCESS;
	}

private:
	void AnswerWindows();
	std::FILE* output{ nullptr };
	std::atomic<bool> finished{ false };
	bool failed{ false };
	bool can_advance{ false };
	bool is_new{ false };
	bool write_now{ false };
	bool ignore_images{ false };
	std::vector<uint8_t> pixels;
	SoundRecorder* sound{ nullptr };  // Of gSoundManager.
	uint64_t frames{ 0 };
	uint32_t waiting_images_since{ 0 };
	uint32_t window_time{ 0 };
	uint32_t shown_card{ 0 };
};

extern ReplayVideo replayVideo;

}

#endif //REPLAY_VIDEO_H

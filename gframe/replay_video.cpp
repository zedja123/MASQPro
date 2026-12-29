#include "replay_video.h"
// Only on Linux, where the server of MASQPro makes the videos.
#if EDOPRO_LINUX
#include <dlfcn.h>
#include <irrlicht.h>
#include "file_stream.h"
#include "fmt.h"
#include "game.h"
#include "game_config.h"
#include "image_manager.h"
#include "menu_handler.h"
#include "replay_mode.h"
#include "sound_recorder.h"
#include "utils.h"

namespace ygo {

// Irrlicht opens OpenGL while it runs, so the program isn't linked to it,
// and the machines that build it don't have its headers.
static constexpr unsigned int GL_BACK = 0x0405;
static constexpr unsigned int GL_PACK_ALIGNMENT = 0x0D05;
static constexpr unsigned int GL_UNSIGNED_BYTE = 0x1401;
static constexpr unsigned int GL_RGB = 0x1907;
static void (*read_buffer)(unsigned int mode){ nullptr };
static void (*pixel_store)(unsigned int name, int value){ nullptr };
static void (*read_pixels)(int x, int y, int width, int height, unsigned int format, unsigned int type, void* pixels){ nullptr };
static bool LoadOpenGL() {
	auto* const library = dlopen("libGL.so.1", RTLD_LAZY);
	if(!library)
		return false;
	read_buffer = reinterpret_cast<decltype(read_buffer)>(dlsym(library, "glReadBuffer"));
	pixel_store = reinterpret_cast<decltype(pixel_store)>(dlsym(library, "glPixelStorei"));
	read_pixels = reinterpret_cast<decltype(read_pixels)>(dlsym(library, "glReadPixels"));
	return read_buffer && pixel_store && read_pixels;
}

// How long a window that waits for the player stays, and how long an image can take before the video goes on without it.
static constexpr uint32_t WINDOW_MS = 1500;
static constexpr uint32_t IMAGE_TIMEOUT_MS = 45000;

ReplayVideo::~ReplayVideo() {
	if(output)
		std::fclose(output);
}
bool ReplayVideo::Start(const args_t& args) {
	const epro::path_string replay{ args[LAUNCH_PARAM::RENDER_REPLAY].argument };
	const epro::path_string target{ args[LAUNCH_PARAM::RENDER_TO].argument };
	auto& current = ReplayMode::cur_replay;
	if(!current.OpenReplay(replay) || current.IsOldReplayMode() || current.packets_stream.empty()) {
		epro::print(stderr, "This replay can't be shown as a video.\n");
		return false;
	}
	output = fileopen(target.data(), "wb");
	if(!output) {
		epro::print(stderr, "The output can't be opened.\n");
		return false;
	}
	if(mainGame->device->getVideoDriver()->getDriverType() != irr::video::EDT_OPENGL || !LoadOpenGL()) {
		epro::print(stderr, "This needs driver_type = opengl.\n");
		return false;
	}
	if(args[LAUNCH_PARAM::RENDER_SOUND_TO].enabled) {
		const epro::path_string sound_target{ args[LAUNCH_PARAM::RENDER_SOUND_TO].argument };
		auto* const file = fileopen(sound_target.data(), "wb");
		if(!file) {
			epro::print(stderr, "The file for the sound can't be opened.\n");
			return false;
		}
		auto recorder = std::make_unique<SoundRecorder>(file, FPS);
		sound = recorder.get();
		gSoundManager->SendSoundsTo(std::move(recorder), gGameConfig->soundVolume / 100.0);
	}
	mainGame->HideElement(mainGame->wMainMenu);
	MenuHandler::PlayReplay();
	mainGame->wReplayControl->setVisible(false);
	return true;
}
uint32_t ReplayVideo::NextDelta() {
	if(is_new || !can_advance)
		return 0;
	is_new = true;
	// 33, 33, 34: whole milliseconds that add up to one second.
	return static_cast<uint32_t>((frames + 1) * 1000 / FPS - frames * 1000 / FPS);
}
void ReplayVideo::BeginFrame() {
	mainGame->imageManager.loading_shown = false;
	// The information panel shows the last card that was announced, instead of the one under the mouse.
	const auto show = mainGame->showcard;
	if(show > 0 && show < 100 && mainGame->showcardcode != shown_card) {
		shown_card = mainGame->showcardcode;
		mainGame->ShowCardInfo(shown_card);
	}
}
void ReplayVideo::EndFrame() {
	bool loading = mainGame->imageManager.loading_shown && !ignore_images;
	if(!loading)
		waiting_images_since = 0;
	else {
		const auto now = mainGame->device->getTimer()->getRealTime();
		if(waiting_images_since == 0)
			waiting_images_since = now;
		else if(now - waiting_images_since > IMAGE_TIMEOUT_MS) {
			epro::print(stderr, "The images take too long, going on without waiting for them.\n");
			ignore_images = true;
			loading = false;
		}
	}
	write_now = is_new && !loading;
	// The thread of the replay reads the next message whenever it is in neither of these two waits.
	const bool window = mainGame->actionSignal.IsWaitedFor();
	can_advance = mainGame->signalFrame > 0 || window;
	if(!window)
		window_time = 0;
	else if(write_now && (window_time += 1000 / FPS) >= WINDOW_MS) {
		window_time = 0;
		AnswerWindows();
	}
}
void ReplayVideo::AnswerWindows() {
	for(auto* element : std::initializer_list<irr::gui::IGUIElement*>{ mainGame->wMessage, mainGame->wCardSelect }) {
		if(element->isVisible())
			mainGame->HideElement(element);
	}
	mainGame->actionSignal.Set();
}
bool ReplayVideo::Write() {
	if(!write_now)
		return true;
	write_now = false;
	is_new = false;
	const auto size = mainGame->device->getVideoDriver()->getScreenSize();
	const size_t row = size.Width * 3;
	pixels.resize(row * size.Height);
	// createScreenShot reads the front buffer, which is black without a screen.
	read_buffer(GL_BACK);
	pixel_store(GL_PACK_ALIGNMENT, 1);
	read_pixels(0, 0, size.Width, size.Height, GL_RGB, GL_UNSIGNED_BYTE, pixels.data());
	epro::print(output, "P6\n{} {}\n255\n", size.Width, size.Height);
	bool written = true;
	// OpenGL starts at the bottom.
	for(size_t y = size.Height; written && y > 0; --y)
		written = std::fwrite(&pixels[row * (y - 1)], 1, row, output) == row;
	if(sound && written)
		written = sound->WriteFrame();
	failed = !written;
	++frames;
	return written;
}

}
#else
namespace ygo {

ReplayVideo::~ReplayVideo() = default;
bool ReplayVideo::Start(const args_t&) {
	return false;
}
uint32_t ReplayVideo::NextDelta() {
	return 0;
}
void ReplayVideo::BeginFrame() {}
void ReplayVideo::EndFrame() {}
bool ReplayVideo::Write() {
	return false;
}

}
#endif //EDOPRO_LINUX

namespace ygo {

ReplayVideo replayVideo;

}

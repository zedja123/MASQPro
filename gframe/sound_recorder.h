#ifndef SOUND_RECORDER_H
#define SOUND_RECORDER_H

#include <cstdint>
#include <cstdio>
#include <map>
#include <string>
#include <vector>
#include "compiler_features.h"
#include "epro_mutex.h"
#include "sound_backend.h"

namespace ygo {

// Writes the sound effects to a WAV file in step with the frames of a video, instead of playing them. No music.
class SoundRecorder final : public SoundBackend {
public:
	static constexpr uint32_t RATE = 44100;
	static constexpr uint32_t CHANNELS = 2;
	SoundRecorder(std::FILE* output, uint32_t fps);
	~SoundRecorder() override;
	// The sound that belongs to the next frame. False if it can't be written.
	bool WriteFrame();
	void SetSoundVolume(double volume) override;
	bool PlaySound(const std::string& name) override;
	void StopSounds() override;
	void SetMusicVolume(double) override {}
	bool PlayMusic(const std::string&, bool) override { return false; }
	void StopMusic() override {}
	bool MusicPlaying() override { return false; }
	void PauseMusic(bool) override {}
	void LoopMusic(bool) override {}
private:
	struct Playing {
		const std::vector<int16_t>* samples;
		size_t position;
	};
	void WriteHeader();
	const std::vector<int16_t>& Load(const std::string& name);
	std::FILE* output;
	const uint32_t frame_samples;
	uint32_t written{ 0 };
	float sound_volume{ 1.0f };
	epro::mutex mutex;  // The thread of the replay starts the sounds.
	std::map<std::string, std::vector<int16_t>> loaded;
	std::vector<Playing> playing;
	std::vector<float> mixed;
	std::vector<uint8_t> bytes;
};

}

#endif //SOUND_RECORDER_H

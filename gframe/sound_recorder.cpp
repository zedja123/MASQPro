#include "sound_recorder.h"
// Only for the videos of replays (replay_video.cpp).
#if EDOPRO_LINUX
#ifdef YGOPRO_USE_SFML
#include <sfAudio/InputSoundFile.hpp>
#endif
#include <algorithm>
#include <mutex>

namespace ygo {

static constexpr uint32_t HEADER = 44;

SoundRecorder::SoundRecorder(std::FILE* output, uint32_t fps) : output(output), frame_samples(RATE / fps * CHANNELS) {
	WriteHeader();
}
SoundRecorder::~SoundRecorder() {
	// Now with the length.
	std::fseek(output, 0, SEEK_SET);
	WriteHeader();
	std::fclose(output);
}
void SoundRecorder::WriteHeader() {
	const auto text = [this](const char* what) { std::fwrite(what, 1, 4, output); };
	const auto number = [this](uint32_t value, int size) {
		for(int i = 0; i < size; ++i)
			std::fputc(value >> (8 * i) & 0xff, output);
	};
	text("RIFF"); number(HEADER - 8 + written, 4); text("WAVE");
	text("fmt "); number(16, 4); number(1, 2); number(CHANNELS, 2); number(RATE, 4);
	number(RATE * CHANNELS * 2, 4); number(CHANNELS * 2, 2); number(16, 2);
	text("data"); number(written, 4);
}
bool SoundRecorder::WriteFrame() {
	std::lock_guard<epro::mutex> lock(mutex);
	mixed.assign(frame_samples, 0.0f);
	for(auto& sound : playing) {
		const auto count = std::min<size_t>(frame_samples, sound.samples->size() - sound.position);
		for(size_t i = 0; i < count; ++i)
			mixed[i] += (*sound.samples)[sound.position + i];
		sound.position += count;
	}
	playing.erase(std::remove_if(playing.begin(), playing.end(), [](const auto& x) { return x.position >= x.samples->size(); }), playing.end());
	bytes.clear();
	for(const auto sample : mixed) {
		const auto value = static_cast<int16_t>(std::clamp(sample * sound_volume, -32768.0f, 32767.0f));
		bytes.push_back(static_cast<uint8_t>(value & 0xff));
		bytes.push_back(static_cast<uint8_t>(value >> 8 & 0xff));
	}
	written += static_cast<uint32_t>(bytes.size());
	return std::fwrite(bytes.data(), 1, bytes.size(), output) == bytes.size();
}
void SoundRecorder::SetSoundVolume(double volume) {
	std::lock_guard<epro::mutex> lock(mutex);
	sound_volume = static_cast<float>(volume);
}
bool SoundRecorder::PlaySound(const std::string& name) {
	std::lock_guard<epro::mutex> lock(mutex);
	const auto& samples = Load(name);
	if(samples.empty())
		return false;
	playing.push_back({ &samples, 0 });
	return true;
}
void SoundRecorder::StopSounds() {
	std::lock_guard<epro::mutex> lock(mutex);
	playing.clear();
}
// With the rate and the channels of the output.
const std::vector<int16_t>& SoundRecorder::Load(const std::string& name) {
	const auto [it, is_new] = loaded.try_emplace(name);
	auto& result = it->second;
#ifdef YGOPRO_USE_SFML
	sf::InputSoundFile file;
	if(!is_new || !file.openFromFile(name))
		return result;
	const size_t channels = file.getChannelCount(), rate = file.getSampleRate();
	std::vector<int16_t> samples(static_cast<size_t>(file.getSampleCount()));
	samples.resize(static_cast<size_t>(file.read(samples.data(), samples.size())));
	if(channels == 0 || rate == 0 || samples.size() < channels)
		return result;
	const size_t length = samples.size() / channels;
	const auto count = static_cast<size_t>(static_cast<uint64_t>(length) * RATE / rate);
	result.reserve(count * CHANNELS);
	for(size_t i = 0; i < count; ++i) {
		const auto place = static_cast<double>(i) * rate / RATE;
		const auto before = std::min(static_cast<size_t>(place), length - 1), after = std::min(before + 1, length - 1);
		const auto part = place - static_cast<double>(before);
		for(size_t channel = 0; channel < CHANNELS; ++channel) {
			const auto from = std::min(channel, channels - 1);
			result.push_back(static_cast<int16_t>(samples[before * channels + from] * (1 - part) + samples[after * channels + from] * part));
		}
	}
#else
	(void)is_new;
#endif
	return result;
}

}
#endif //EDOPRO_LINUX

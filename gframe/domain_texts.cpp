#include "domain_texts.h"
#include <cstring>
#include "bufferio.h"
#include "logging.h"
#include "lzma/LzmaLib.h"

namespace ygo {

namespace {

#include "domain_texts_data.inl"

// 64-bit FNV-1a, the same as in tools/domain_text/domain_text.py
uint64_t Fingerprint(epro::stringview text) {
	uint64_t hash = 0xcbf29ce484222325;
	for(const auto c : text) {
		hash ^= static_cast<uint8_t>(c);
		hash *= 0x100000001b3;
	}
	return hash;
}

template<typename T>
T ReadLittleEndian(const char* data) {
	T value = 0;
	for(size_t i = 0; i < sizeof(T); ++i)
		value |= static_cast<T>(static_cast<uint8_t>(data[i])) << (8 * i);
	return value;
}

}

// The data is in the format of an .lzma file: 5 bytes of properties, 8 bytes with
// the size of the content, the content. Content: for each card, its passcode
// (4 bytes), the fingerprint of the official text (8), the length of the text (4)
// and the text.
DomainTexts::DomainTexts() {
	static constexpr size_t HEADER = LZMA_PROPS_SIZE + 8;
	static constexpr size_t RECORD = 4 + 8 + 4;
	size_t size = domain_texts_size;
	SizeT compressed_size = sizeof(domain_texts_data) - HEADER;
	storage.resize(size);
	if(LzmaUncompress(reinterpret_cast<unsigned char*>(&storage[0]), &size, domain_texts_data + HEADER, &compressed_size,
					  domain_texts_data, LZMA_PROPS_SIZE) != SZ_OK || size != storage.size()) {
		ErrorLog("The Domain card texts can't be read");
		storage.clear();
		return;
	}
	for(size_t pos = 0; pos + RECORD <= storage.size();) {
		const char* record = storage.data() + pos;
		const auto code = ReadLittleEndian<uint32_t>(record);
		const auto official = ReadLittleEndian<uint64_t>(record + 4);
		const auto length = ReadLittleEndian<uint32_t>(record + 12);
		pos += RECORD;
		if(length > storage.size() - pos)
			break;
		texts.emplace(code, Text{ official, epro::stringview{ storage.data() + pos, length } });
		pos += length;
	}
}

epro::stringview DomainTexts::Get(uint32_t code, epro::wstringview official) const {
	const auto it = texts.find(code);
	if(it == texts.end() || Fingerprint(BufferIO::EncodeUTF8(official)) != it->second.official)
		return {};
	return it->second.text;
}

}

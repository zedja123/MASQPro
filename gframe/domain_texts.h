#ifndef DOMAIN_TEXTS_H
#define DOMAIN_TEXTS_H

#include <cstdint>
#include <string>
#include <unordered_map>
#include "text_types.h"

namespace ygo {

// Card texts for Domain duels with 3 or 4 players, where "your opponent" is not
// clear. They are part of the program (domain_texts_data.inl, written by
// tools/domain_text), because updates replace only the program and the core.
class DomainTexts {
public:
	DomainTexts();
	// The text of a card as UTF-8, or an empty view. "official" is the text of
	// the card in the database: if it changed since the Domain text was written,
	// there is no Domain text.
	epro::stringview Get(uint32_t code, epro::wstringview official) const;
	size_t size() const {
		return texts.size();
	}
private:
	struct Text {
		uint64_t official;
		epro::stringview text;
	};
	std::string storage;
	std::unordered_map<uint32_t, Text> texts;
};

}

#endif //DOMAIN_TEXTS_H

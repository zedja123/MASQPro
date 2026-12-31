#ifndef DECK_SYNC_H
#define DECK_SYNC_H

#include <map>
#include <set>
#include <sstream>
#include <string>

// What "Sync decks" does with the decks of this device and of the account. Nothing is ever deleted, and a deck of
// this device is only replaced when it did not change here since the last sync.
namespace ygo {
namespace DeckSync {

using Decks = std::map<std::string, std::string>; // name without ".ydk" -> content of the file

struct Plan {
	Decks write; // files of this device, new or replaced
	Decks backup; // what the replaced files had
	Decks upload;
	Decks base; // to keep for the next sync: the cards of each deck that both have
	int conflicts{ 0 };
};

// Only the cards and their parts count: not the name of who saved the deck, nor the names of the cards.
inline std::string Cards(const std::string& content) {
	std::istringstream in(content);
	std::string line, out;
	while(std::getline(in, line)) {
		while(!line.empty() && (line.back() == '\r' || line.back() == ' '))
			line.pop_back();
		if(line.empty() || (line[0] == '#' && line != "#main" && line != "#extra" && line != "#master"))
			continue;
		out.append(line).push_back('\n');
	}
	return out;
}

// Names that differ only in capital letters are one file on Windows.
inline std::string Lower(std::string name) {
	for(auto& c : name) {
		if(c >= 'A' && c <= 'Z')
			c += 'a' - 'A';
	}
	return name;
}

// The name is used as a file name.
inline bool IsSafeName(const std::string& name) {
	if(name.empty() || name.size() > 100 || name[0] == '.')
		return false;
	for(const unsigned char c : name) {
		if(c < 0x20 || c == '/' || c == '\\')
			return false;
	}
	return true;
}

inline Plan Merge(const Decks& local, const Decks& remote, const Decks& base) {
	Plan plan;
	std::set<std::string> taken;
	for(const auto& deck : local)
		taken.insert(Lower(deck.first));
	for(const auto& deck : remote)
		taken.insert(Lower(deck.first));
	for(const auto& [name, content] : local) {
		if(remote.find(name) == remote.end()) {
			plan.upload[name] = content;
			plan.base[name] = Cards(content);
		}
	}
	for(const auto& [name, theirs] : remote) {
		if(!IsSafeName(name))
			continue;
		const auto cards = Cards(theirs);
		const auto last = base.find(name);
		const auto mine = local.find(name);
		if(mine == local.end()) {
			// Deleted or renamed here, and unchanged on the account: it does not come back.
			if(last != base.end() && last->second == cards) {
				plan.base[name] = cards;
				continue;
			}
			bool same_file = false; // as a local one with other capital letters
			for(const auto& deck : local)
				same_file = same_file || Lower(deck.first) == Lower(name);
			if(!same_file) {
				plan.write[name] = theirs;
				plan.base[name] = cards;
				continue;
			}
		} else {
			const auto own = Cards(mine->second);
			if(own == cards) {
				plan.base[name] = cards;
				continue;
			}
			if(last != base.end() && last->second == cards) { // changed here only
				plan.upload[name] = mine->second;
				plan.base[name] = own;
				continue;
			}
			if(last != base.end() && last->second == own) { // changed elsewhere only
				plan.write[name] = theirs;
				plan.backup[name] = mine->second;
				plan.base[name] = cards;
				continue;
			}
			// Changed in both places: this device keeps its own, and gets the other one beside it.
			plan.upload[name] = mine->second;
			plan.base[name] = own;
		}
		bool already = false;
		for(const auto& deck : local)
			already = already || (deck.first.rfind(name.substr(0, 80) + " (", 0) == 0 && Cards(deck.second) == cards);
		if(already)
			continue;
		std::string copy;
		for(int i = 2; copy.empty() || taken.count(Lower(copy)); ++i) {
			auto stem = name.substr(0, 80);
			// Not in the middle of a letter of several bytes.
			while(stem.size() < name.size() && !stem.empty() && (static_cast<unsigned char>(name[stem.size()]) & 0xC0) == 0x80)
				stem.pop_back();
			copy = stem + " (" + std::to_string(i) + ")";
		}
		taken.insert(Lower(copy));
		plan.write[copy] = theirs;
		plan.upload[copy] = theirs;
		plan.base[copy] = cards;
		++plan.conflicts;
	}
	return plan;
}

}
}

#endif //DECK_SYNC_H

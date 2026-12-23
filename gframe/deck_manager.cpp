#include <algorithm>
#include <functional>
#include <zlib.h>
#include "network.h"
#include "deck_manager.h"
#include "data_manager.h"
#include "game.h"
#include <IGUIEditBox.h>
#include "Base64.h"
#include "utils.h"
#include "client_card.h"
#include "file_stream.h"
#include "fmt.h"
#include "game_config.h"

namespace ygo {
const CardDataC* DeckManager::GetDummyOrMappedCardData(uint32_t code) const {
	if(!load_dummies)
		return gDataManager->GetMappedCardData(code);
	auto it = dummy_entries.find(code);
	if(it != dummy_entries.end())
		return it->second;
	CardDataC* tmp = new CardDataC();
	tmp->code = 0;
	tmp->alias = code;
	dummy_entries[code] = tmp;
	return tmp;
}
void DeckManager::ClearDummies() {
	for(auto& card : dummy_entries) {
		delete card.second;
	}
	dummy_entries.clear();
}
// Hash contributions of the Genesys data. They must stay identical to
// Multirole's BanlistParser so that client and server agree on the list hash.
static constexpr uint32_t GenesysCapSalt(uint32_t cap) {
	return 0x47454E53U ^ (cap * 0x9E3779B1U);
}
static constexpr uint32_t GenesysPointsSalt(uint32_t code, uint32_t points) {
	return ((code << 7) | (code >> 25)) ^ (points * 0x85EBCA77U);
}
bool DeckManager::LoadLFListSingle(const epro::path_string& path) {
	static constexpr auto key = "$whitelist"sv;
	static constexpr auto genesys_key = "$genesys"sv;
	static constexpr auto domain_key = "$domain"sv;
	FileStream infile{ path, FileStream::in };
	if(infile.fail())
		return false;
	bool loaded = false;
	bool in_list = false;
	LFList lflist;
	lflist.hash = 0;
	std::string str;
	while(std::getline(infile, str)) {
		{
			auto pos = str.find('\r');
			if(pos != std::string::npos)
				str.erase(pos);
		}
		if(str.empty())
			continue;
		if(str[0] == '#') {
			// Domain data lines are only read inside a Domain list, anywhere
			// else they stay comments.
			if(in_list && lflist.domain && str.size() >= 2 && str[1] == '@') {
				const auto text = DomainList::TrimLine(epro::stringview{ str }.substr(2));
				lflist.hash ^= DomainList::LineSalt(text);
				lflist.domain_data.ParseLine(text);
			}
			continue;
		}
		if(str[0] == '!') {
			if(in_list)
				_lfList.push_back(std::move(lflist));
			lflist.listName = BufferIO::DecodeUTF8({ str.data() + 1, str.size() - 1 });
			lflist.content.clear();
			lflist.hash = 0x7dfcee6a;
			lflist.whitelist = false;
			lflist.genesys = false;
			lflist.genesys_cap = 0;
			lflist.genesys_ocg = false;
			lflist.points.clear();
			lflist.domain = false;
			lflist.domain_data.clear();
			in_list = true;
			loaded = true;
			continue;
		}
		if(str.rfind(key.data(), 0, key.size()) == 0) {
			lflist.whitelist = true;
			continue;
		}
		if(str.rfind(genesys_key.data(), 0, genesys_key.size()) == 0) {
			if(!in_list || lflist.genesys || lflist.domain)
				continue;
			uint32_t cap = 100;
			auto b = str.find_first_of("0123456789", genesys_key.size());
			if(b != std::string::npos) {
				try {
					cap = static_cast<uint32_t>(std::stoul(str.substr(b)));
				}
				catch(...) {}
			}
			lflist.genesys = true;
			lflist.genesys_cap = cap;
			// Not in the hash: older versions read the same list without
			// knowing the word.
			lflist.genesys_ocg = str.find(" ocg") != std::string::npos;
			lflist.hash ^= GenesysCapSalt(cap);
			continue;
		}
		if(str.rfind(domain_key.data(), 0, domain_key.size()) == 0) {
			if(!in_list || lflist.domain || lflist.genesys)
				continue;
			lflist.domain = true;
			lflist.hash ^= DomainList::Salt;
			continue;
		}
		if(!in_list)
			continue;
		auto p = str.find(' ');
		if(p == std::string::npos)
			continue;
		auto c = str.find_first_not_of("-0123456789", p + 1);
		if(c != std::string::npos)
			c -= p;
		try {
			auto code = static_cast<uint32_t>(std::stoul(str.substr(0, p)));
			if(code == 0)
				continue;
			auto count = static_cast<int32_t>(std::stol(str.substr(p, c)));
			lflist.content[code] = count;
			lflist.hash = lflist.hash ^ ((code << 18) | (code >> 14)) ^ ((code << (27 + count)) | (code >> (5 - count)));
			// Optional third column: Genesys points.
			if(c != std::string::npos) {
				auto pb = str.find_first_not_of(" \t", p + c);
				if(pb != std::string::npos && str[pb] >= '0' && str[pb] <= '9') {
					auto points = static_cast<uint32_t>(std::stoul(str.substr(pb)));
					if(points > 0) {
						lflist.points[code] = points;
						lflist.hash ^= GenesysPointsSalt(code, points);
					}
				}
			}
		}
		catch(...){}
	}
	if(in_list)
		_lfList.push_back(std::move(lflist));
	return loaded;
}
bool DeckManager::LoadLFListFolder(epro::path_stringview _path) {
	auto path = Utils::NormalizePath(_path);
	bool loaded = false;
	auto lflists = Utils::FindFiles(path, { EPRO_TEXT("conf") });
	for (const auto& lflist : lflists) {
		loaded = LoadLFListSingle(path + lflist);
	}
	return loaded;
}
void DeckManager::LoadLFList() {
	LoadLFListSingle(EPRO_TEXT("./expansions/lflist.conf"));
	LoadLFListSingle(EPRO_TEXT("./lflist.conf"));
	LoadLFListFolder(EPRO_TEXT("./lflists/"));
	LFList nolimit;
	nolimit.listName = L"N/A"; // N/A
	nolimit.hash = 0;
	nolimit.content.clear();
	nolimit.whitelist = false;
	_lfList.push_back(nolimit);
	null_lflist_index = _lfList.size() - 1;
}
//moves the "N/A" lflist at the bottom of the vector
void DeckManager::RefreshLFList() {
	if (null_lflist_index != ~size_t() && null_lflist_index != _lfList.size() - 1) {
		auto it = _lfList.begin() + null_lflist_index;
		std::rotate(it, it + 1, _lfList.end());
		null_lflist_index = _lfList.size() - 1;
	}
}
void DeckManager::RefreshDeck(Deck& deck) {
	auto refresh = [](const CardDataC*& card) {
		if(card->code == 0 && card->alias) {
			const CardDataC* cd;
			if((cd = gDataManager->GetCardData(card->alias)) == nullptr)
				cd = gDataManager->GetMappedCardData(card->alias);
			if(cd != nullptr)
				card = cd;
		}
	};
	for(auto& list : { &deck.main, &deck.extra, &deck.side }) {
		for(auto& card : *list)
			refresh(card);
	}
	if(deck.master)
		refresh(deck.master);
}
LFList const* DeckManager::GetLFList(uint32_t lfhash) const {
	auto it = std::find_if(_lfList.begin(), _lfList.end(), [lfhash](const LFList& list) {return list.hash == lfhash; });
	return it != _lfList.end() ? &*it : nullptr;
}
epro::wstringview DeckManager::GetLFListName(uint32_t lfhash) const {
	auto lflist = GetLFList(lfhash);
	if(lflist)
		return lflist->listName;
	return gDataManager->unknown_string;
}
int DeckManager::TypeCount(const Deck::Vector& cards, uint32_t type) {
	int count = 0;
	for(const auto& card : cards) {
		if(card->type & type)
			count++;
	}
	return count;
}
int DeckManager::CountLegends(const Deck::Vector& cards, uint32_t type) {
	int count = 0;
	for(const auto& card : cards) {
		if((card->ot & SCOPE_LEGEND) && (card->type & type))
			count++;
	}
	return count;

}
static DeckError::DERR_TYPE CheckAllowedCards(const CardDataC* cit, DuelAllowedCards allowedCards) {
	switch (allowedCards) {
#define CHECK_UNOFFICIAL(cit) if (cit->ot > 0x3) return DeckError::UNOFFICIALCARD;
	case DuelAllowedCards::ALLOWED_CARDS_OCG_ONLY:
		CHECK_UNOFFICIAL(cit);
		if (!(cit->ot & 0x1))
			return DeckError::TCGONLY;
		break;
	case DuelAllowedCards::ALLOWED_CARDS_TCG_ONLY:
		CHECK_UNOFFICIAL(cit);
		if (!(cit->ot & 0x2))
			return DeckError::OCGONLY;
		break;
	case DuelAllowedCards::ALLOWED_CARDS_OCG_TCG:
		CHECK_UNOFFICIAL(cit);
		break;
#undef CHECK_UNOFFICIAL
	case DuelAllowedCards::ALLOWED_CARDS_WITH_PRERELEASE:
		if (cit->ot & 0x1 || cit->ot & 0x2 || cit->ot & 0x100)
			break;
		return DeckError::UNOFFICIALCARD;
	case DuelAllowedCards::ALLOWED_CARDS_OCG_CUSTOM:
		if (cit->ot & 0x1 || cit->ot & 0x20)
			break;
		return DeckError::UNOFFICIALCARD;
	case DuelAllowedCards::ALLOWED_CARDS_TCG_CUSTOM:
		if (cit->ot & 0x2 || cit->ot & 0x20)
			break;
		return DeckError::UNOFFICIALCARD;
	case DuelAllowedCards::ALLOWED_CARDS_OCG_TCG_CUSTOM:
		if (cit->ot & 0x1 || cit->ot & 0x2 || cit->ot & 0x20)
			break;
		return DeckError::UNOFFICIALCARD;
	case DuelAllowedCards::ALLOWED_CARDS_PRERELEASE_CUSTOM:
		if (cit->ot & 0x1 || cit->ot & 0x2 || cit->ot & 0x100 || cit->ot & 0x20)
			break;
		return DeckError::UNOFFICIALCARD;
	case DuelAllowedCards::ALLOWED_CARDS_ANY:
	default:
		break;
	}
	return DeckError::NONE;
}
static DeckError CheckCards(const Deck::Vector& cards, LFList const* curlist,
					  DuelAllowedCards allowedCards,
					  banlist_content_t& ccount,
					  std::function<DeckError(const CardDataC*)> additionalCheck = nullptr) {
	DeckError ret{ DeckError::NONE };
	for (const auto cit : cards) {
		ret.code = cit->code;
		if(auto allowed = CheckAllowedCards(cit, allowedCards); allowed != DeckError::NONE)
			return ret.type = allowed, ret;
		DeckError additional = additionalCheck ? additionalCheck(cit) : DeckError{ DeckError::NONE };
		if (additional.type) {
			return additional;
		}
		uint32_t code = cit->alias ? cit->alias : cit->code;
		ccount[code]++;
		int dc = ccount[code];
		if (dc > 3)
			return ret.type = DeckError::CARDCOUNT, ret;
		auto it = curlist->GetLimitationIterator(cit);
		auto is_end = it == curlist->content.end();
		if ((!is_end && dc > it->second) || (curlist->whitelist && is_end))
			return ret.type = DeckError::LFLIST, ret;
	}
	return { DeckError::NONE };
}
static DeckError MakeDeckError(DeckError::DERR_TYPE type, uint32_t code) {
	DeckError ret{ type };
	ret.count = {};
	ret.code = code;
	return ret;
}
static bool IsMainDeckCardMisplaced(const CardDataC* cit, bool rituals_in_extra) {
	if((cit->type & (TYPE_FUSION | TYPE_SYNCHRO | TYPE_XYZ)) || (cit->type & TYPE_LINK && cit->type & TYPE_MONSTER))
		return true;
	return cit->isRitualMonster() && rituals_in_extra;
}
static bool IsExtraDeckCardMisplaced(const CardDataC* cit, bool rituals_in_extra) {
	if(cit->isRitualMonster())
		return !rituals_in_extra;
	return !(cit->type & (TYPE_FUSION | TYPE_SYNCHRO | TYPE_XYZ)) && !(cit->type & TYPE_LINK && cit->type & TYPE_MONSTER);
}
DeckError DeckManager::CheckDeckMaster(const Deck& deck, const LFList& lflist, bool check_content) {
	const auto* dm = deck.master;
	if(!dm || dm->code == 0 || !(dm->type & TYPE_MONSTER) || (dm->type & (TYPE_TOKEN | TYPE_SKILL)))
		return MakeDeckError(DeckError::DOMAIN_DECK_MASTER, dm ? dm->getRealCode() : 0);
	if(check_content && lflist.domain_data.IsForbidden(dm))
		return MakeDeckError(DeckError::DOMAIN_FORBIDDEN_DM, dm->code);
	return MakeDeckError(DeckError::NONE, 0);
}
DomainEntry DeckManager::GetDomain(const LFList& lflist, const CardDataC* dm) {
	return lflist.domain_data.Get(dm);
}
bool DeckManager::IsInDomain(const CardDataC* card, const DomainEntry& domain) {
	return ygo::IsInDomain(card, domain, [](uint32_t code) { return gDataManager->GetCardData(code); });
}
// Domain lists: one Deck Master, one copy of each card (Deck Master included,
// "always treated as" cards counted by their alias), no Skills, Rush or
// Legend cards, and every Main and Extra Deck card in the Deck Master's domain.
static DeckError CheckDomainDeckContent(const Deck& deck, const LFList& lflist, DuelAllowedCards allowedCards, uint32_t forbiddentypes, bool rituals_in_extra) {
	auto ret = DeckManager::CheckDeckMaster(deck, lflist, true);
	if(ret.type)
		return ret;
	const Deck::Vector master{ deck.master };
	const auto piles = { &master, &deck.main, &deck.extra, &deck.side };
	forbiddentypes |= TYPE_SKILL;
	for(const auto* pile : piles) {
		for(const auto* card : *pile) {
			if(card->type & forbiddentypes)
				return MakeDeckError(DeckError::FORBTYPE, card->code);
		}
	}
	for(const auto* pile : piles) {
		for(const auto* card : *pile) {
			if(card->ot & (SCOPE_RUSH | SCOPE_LEGEND))
				return MakeDeckError(DeckError::DOMAIN_OUT_OF_DOMAIN, card->code);
		}
	}
	std::unordered_map<uint32_t, int> ccount;
	for(const auto* pile : piles) {
		for(const auto* card : *pile) {
			if(auto allowed = CheckAllowedCards(card, allowedCards); allowed != DeckError::NONE)
				return MakeDeckError(allowed, card->code);
			if((pile == &deck.main && IsMainDeckCardMisplaced(card, rituals_in_extra))
			   || (pile == &deck.extra && IsExtraDeckCardMisplaced(card, rituals_in_extra))) {
				return MakeDeckError(DeckError::EXTRACOUNT, card->code);
			}
			const auto count = ++ccount[card->alias ? card->alias : card->code];
			if(count > 1)
				return MakeDeckError(DeckError::DOMAIN_SINGLETON, card->code);
			auto it = lflist.GetLimitationIterator(card);
			auto is_end = it == lflist.content.end();
			if((!is_end && count > it->second) || (lflist.whitelist && is_end))
				return MakeDeckError(DeckError::LFLIST, card->code);
		}
	}
	const auto domain = DeckManager::GetDomain(lflist, deck.master);
	for(const auto* pile : { &deck.main, &deck.extra }) {
		for(const auto* card : *pile) {
			if(!DeckManager::IsInDomain(card, domain))
				return MakeDeckError(DeckError::DOMAIN_OUT_OF_DOMAIN, card->code);
		}
	}
	return ret;
}
DeckError DeckManager::CheckDeckContent(const Deck& deck, LFList const* lflist, DuelAllowedCards allowedCards, uint32_t forbiddentypes, bool rituals_in_extra) {
	if(lflist && lflist->domain)
		return CheckDomainDeckContent(deck, *lflist, allowedCards, forbiddentypes, rituals_in_extra);
	DeckError ret{ DeckError::NONE };
	if(TypeCount(deck.main, forbiddentypes) > 0 || TypeCount(deck.extra, forbiddentypes) > 0 || TypeCount(deck.side, forbiddentypes) > 0)
		return ret.type = DeckError::FORBTYPE, ret;
	if((CountLegends(deck.main, TYPE_MONSTER) + CountLegends(deck.extra, TYPE_MONSTER)) > 1)
		return ret.type = DeckError::TOOMANYLEGENDS, ret;
	if(CountLegends(deck.main, TYPE_SPELL) > 1)
		return ret.type = DeckError::TOOMANYLEGENDS, ret;
	if(CountLegends(deck.main, TYPE_TRAP) > 1)
		return ret.type = DeckError::TOOMANYLEGENDS, ret;
	if(TypeCount(deck.main, TYPE_SKILL) > 1)
		return ret.type = DeckError::TOOMANYSKILLS, ret;
	banlist_content_t ccount;
	if(!lflist)
		return ret;
	ret = CheckCards(deck.main, lflist, allowedCards, ccount, [&](const CardDataC* cit)->DeckError {
		if(IsMainDeckCardMisplaced(cit, rituals_in_extra))
			return { DeckError::EXTRACOUNT };
		return { DeckError::NONE };
	});
	if (ret.type) return ret;
	ret = CheckCards(deck.extra, lflist, allowedCards, ccount, [&](const CardDataC* cit)->DeckError {
		if(IsExtraDeckCardMisplaced(cit, rituals_in_extra))
			return { DeckError::EXTRACOUNT };
		return { DeckError::NONE };
	});
	if (ret.type) return ret;
	ret = CheckCards(deck.side, lflist, allowedCards, ccount);
	if (ret.type) return ret;
	if(lflist->genesys) {
		// Genesys: no Link or Pendulum Monsters, and the points of the Main,
		// Extra and Side Deck combined must not exceed the cap.
		const auto banned_type = [](const CardDataC* card) {
			return (card->type & TYPE_MONSTER) && (card->type & (TYPE_LINK | TYPE_PENDULUM));
		};
		for(const auto* pile : { &deck.main, &deck.extra, &deck.side }) {
			for(const auto* card : *pile) {
				if(banned_type(card))
					return ret.type = DeckError::FORBTYPE, ret;
			}
		}
		const auto total = GetGenesysPoints(deck, *lflist);
		if(total > lflist->genesys_cap) {
			ret.type = DeckError::GENESYSPOINTS;
			ret.count.current = total;
			ret.count.minimum = 0;
			ret.count.maximum = lflist->genesys_cap;
			ret.code = 0;
			return ret;
		}
	}
	return ret;
}
uint32_t DeckManager::GetGenesysPoints(const Deck& deck, const LFList& lflist) {
	uint32_t total = 0;
	for(const auto* pile : { &deck.main, &deck.extra, &deck.side }) {
		for(const auto* card : *pile)
			total += lflist.GetPoints(card);
	}
	return total;
}
DeckError DeckManager::CheckDeckSize(const Deck& deck, const DeckSizes& sizes) {
	DeckError ret{ DeckError::NONE };
	auto skills = TypeCount(deck.main, TYPE_SKILL);
	if(sizes.main != (deck.main.size() - skills)) {
		ret.type = DeckError::MAINCOUNT;
		ret.count.current = static_cast<uint32_t>(deck.main.size()) - skills;
		ret.count.minimum = sizes.main.min;
		ret.count.maximum = sizes.main.max;
	} else if(sizes.extra != deck.extra.size()) {
		ret.type = DeckError::EXTRACOUNT;
		ret.count.current = static_cast<uint32_t>(deck.extra.size());
		ret.count.minimum = sizes.extra.min;
		ret.count.maximum = sizes.extra.max;
	} else if(sizes.side != deck.side.size()) {
		ret.type = DeckError::SIDECOUNT;
		ret.count.current = static_cast<uint32_t>(deck.side.size());
		ret.count.minimum = sizes.side.min;
		ret.count.maximum = sizes.side.max;
	}
	return ret;
}
uint32_t DeckManager::LoadDeckFromBuffer(Deck& deck, uint32_t* dbuf, uint32_t mainc, uint32_t sidec, RITUAL_LOCATION rituals_in_extra, uint32_t master) {
	cardlist_type mainvect(mainc);
	cardlist_type sidevect(sidec);
	auto copy = [&dbuf](uint32_t* vec, uint32_t count) {
		if(count > 0) {
			memcpy(vec, dbuf, count * sizeof(uint32_t));
			dbuf += count;
		}
	};
	copy(mainvect.data(), mainc);
	copy(sidevect.data(), sidec);
	return LoadDeck(deck, mainvect, sidevect, nullptr, rituals_in_extra, master);
}
uint32_t DeckManager::ReadDeckMasterTrailer(const uint8_t* trailer, size_t len) {
	if(len < sizeof(uint32_t) * 2 || BufferIO::Read<uint32_t>(trailer) != DECK_MASTER_TRAILER)
		return 0;
	return BufferIO::Read<uint32_t>(trailer);
}
static bool LoadCardList(const epro::path_string& name, cardlist_type* mainlist = nullptr, cardlist_type* extralist = nullptr, cardlist_type* sidelist = nullptr, uint32_t* master = nullptr, uint32_t* retmainc = nullptr, uint32_t* retsidec = nullptr) {
	FileStream deck{ name, FileStream::in };
	if(deck.fail())
		return false;
	cardlist_type res;
	std::string str;
	bool is_side = false;
	bool is_extra = false;
	// Domain format: "#master" starts the Deck Master section (written after
	// the side deck), whose first code is the Deck Master.
	bool is_master = false;
	uint32_t sidec = 0;
	if(master)
		*master = 0;
	while(std::getline(deck, str)) {
		auto pos = str.find_first_of("\n\r");
		if(str.size() && pos != std::string::npos)
			str.erase(pos);
		if(str.empty())
			continue;
		if(str[0] == '#') {
			const auto header = str.substr(0, str.find_last_not_of(" \t") + 1);
			if(header == "#master") {
				is_master = true;
				continue;
			}
			// Any other section header ends the Deck Master section, also on
			// the path that does not separate the Extra Deck.
			if(header == "#main" || header == "#extra")
				is_master = false;
			if(!extralist || str != "#extra")
				continue;
			is_extra = true;
			is_master = false;
		}
		if(str[0] == '!') {
			is_side = true;
			is_master = false;
			continue;
		}
		if(str.find_first_of("0123456789") != std::string::npos) {
			uint32_t code = 0;
			try { code = static_cast<uint32_t>(std::stoul(str)); }
			catch (...) { continue; }
			if(is_master) {
				if(master && *master == 0)
					*master = code;
				continue;
			}
			res.push_back(code);
			if(is_side) {
				if(sidelist)
					sidelist->push_back(code);
				sidec++;
			} else {
				if(mainlist && !is_extra)
					mainlist->push_back(code);
				if(extralist && is_extra)
					extralist->push_back(code);
			}
		}
	}
	if(retmainc)
		*retmainc = static_cast<uint32_t>(res.size() - sidec);
	if(retsidec)
		*retsidec = sidec;
	return true;
}
bool DeckManager::LoadDeckFromFile(epro::path_stringview file, Deck& out, bool separated, RITUAL_LOCATION rituals_in_extra) {
	cardlist_type mainlist;
	cardlist_type sidelist;
	cardlist_type extralist;
	uint32_t master = 0;
	if(!LoadCardList(GetDeckPath(file), &mainlist, separated ? &extralist : nullptr, &sidelist, &master)) {
		if(!LoadCardList({ file.data(), file.size() }, &mainlist, separated ? &extralist : nullptr, &sidelist, &master))
			return false;
	}
	LoadDeck(out, mainlist, sidelist, separated ? &extralist : nullptr, rituals_in_extra, master);
	return true;
}
uint32_t DeckManager::LoadDeck(Deck& deck, const cardlist_type& mainlist, const cardlist_type& sidelist, const cardlist_type* extralist, RITUAL_LOCATION rituals_in_extra, uint32_t master) {
	deck.clear();
	uint32_t errorcode = 0;
	const CardDataC* cd = nullptr;
	const bool loadalways = !!extralist;
	auto is_extra_deck_card = [&](auto* card) {
		if(card->type & (TYPE_FUSION | TYPE_SYNCHRO | TYPE_XYZ))
			return true;
		if(card->type & (cd->type & TYPE_LINK && cd->type & TYPE_MONSTER))
			return true;
		if(card->isRitualMonster()) {
			if(rituals_in_extra == RITUAL_LOCATION::DEFAULT) {
				return card->isRush();
			} else {
				return rituals_in_extra == RITUAL_LOCATION::EXTRA;
			}
		}
		return false;
	};
	for(auto code : mainlist) {
		if(!(cd = gDataManager->GetCardData(code))) {
			cd = gdeckManager->GetDummyOrMappedCardData(code);
			if((!cd || cd->code == 0) && !loadalways) {
				errorcode = code;
				continue;
			}
		}
		if(!cd || cd->type & TYPE_TOKEN)
			continue;
		else if((!extralist || cd->code != 0) && is_extra_deck_card(cd))  {
			deck.extra.push_back(cd);
		} else {
			deck.main.push_back(cd);
		}
	}
	if(extralist) {
		for(auto code : *extralist) {
			if(!(cd = gDataManager->GetCardData(code))) {
				cd = gdeckManager->GetDummyOrMappedCardData(code);
				if((!cd || cd->code == 0) && !loadalways) {
					errorcode = code;
					continue;
				}
			}
			if(!cd || cd->type & TYPE_TOKEN)
				continue;
			deck.extra.push_back(cd);
		}
	}
	for(auto code : sidelist) {
		if(!(cd = gDataManager->GetCardData(code))) {
			cd = gdeckManager->GetDummyOrMappedCardData(code);
			if((!cd || cd->code == 0) && !loadalways) {
				errorcode = code;
				continue;
			}
		}
		if(!cd || cd->type & TYPE_TOKEN)
			continue;
		deck.side.push_back(cd);
	}
	// The Deck Master is kept whatever its type, the deck check rejects an
	// unknown or invalid one.
	if(master) {
		if(!(cd = gDataManager->GetCardData(master)))
			cd = gdeckManager->GetDummyOrMappedCardData(master);
		if(cd && (cd->code != 0 || loadalways))
			deck.master = cd;
	}
	return errorcode;
}
bool DeckManager::LoadSide(Deck& deck, uint32_t* dbuf, uint32_t mainc, uint32_t sidec, bool rituals_in_extra, uint32_t master, bool domain) {
	// Domain: the Deck Master cannot be changed between duels.
	if(domain && (!deck.master || deck.master->code != master))
		return false;
	std::map<uint32_t, int> pcount;
	std::map<uint32_t, int> ncount;
	for(auto& card: deck.main)
		pcount[card->code]++;
	for(auto& card : deck.extra)
		pcount[card->code]++;
	for(auto& card : deck.side)
		pcount[card->code]++;
	auto old_skills = TypeCount(deck.main, TYPE_SKILL);
	auto old_legends_monster = CountLegends(deck.main, TYPE_MONSTER) + CountLegends(deck.extra, TYPE_MONSTER);
	auto old_legends_spell = CountLegends(deck.main, TYPE_SPELL);
	auto old_legends_trap = CountLegends(deck.main, TYPE_TRAP);
	Deck ndeck;
	LoadDeckFromBuffer(ndeck, dbuf, mainc, sidec, rituals_in_extra ? RITUAL_LOCATION::EXTRA : RITUAL_LOCATION::MAIN);
	auto new_skills = TypeCount(ndeck.main, TYPE_SKILL);
	auto new_legends_monster = CountLegends(ndeck.main, TYPE_MONSTER) + CountLegends(ndeck.extra, TYPE_MONSTER);
	if(new_legends_monster > std::max(old_legends_monster, 1))
		return false;
	auto new_legends_spell = CountLegends(ndeck.main, TYPE_SPELL);
	if(new_legends_spell > std::max(old_legends_spell, 1))
		return false;
	auto new_legends_trap = CountLegends(ndeck.main, TYPE_TRAP);
	if(new_legends_trap > std::max(old_legends_trap, 1))
		return false;
	// ideally the check should be only new_skills > 1, but the player might host with don't check deck
	// and thus have more than 1 skill in the deck, do this check to ensure that the sided deck will
	// always be valid in such case and prevent softlocking during side decking
	if(new_skills > std::max(old_skills, 1))
		return false;
	if((ndeck.main.size() - new_skills) != (deck.main.size() - old_skills) || ndeck.extra.size() != deck.extra.size())
		return false;
	for(auto& card : ndeck.main)
		ncount[card->code]++;
	for(auto& card : ndeck.extra)
		ncount[card->code]++;
	for(auto& card : ndeck.side)
		ncount[card->code]++;
	if(!std::equal(pcount.begin(), pcount.end(), ncount.begin()))
		return false;
	ndeck.master = deck.master;
	deck = ndeck;
	return true;
}
bool DeckManager::SaveDeck(epro::path_stringview name, const Deck& deck) {
	const auto fullname = GetDeckPath(name);
	FileStream deckfile{ fullname, FileStream::out };
	if(deckfile.fail())
		return false;
	deckfile << "#created by " << BufferIO::EncodeUTF8(mainGame->ebNickName->getText()) << "\n#main\n";
	auto serializeDeck = [&deckfile](const auto& deck) {
		for(auto card : deck)
			deckfile << MakeYdkEntryString(card->getRealCode());
	};
	serializeDeck(deck.main);
	deckfile << "#extra\n";
	serializeDeck(deck.extra);
	deckfile << "!side\n";
	serializeDeck(deck.side);
	if(deck.master)
		deckfile << "#master\n" << MakeYdkEntryString(deck.master->getRealCode());
	return true;
}
bool DeckManager::SaveDeck(epro::path_stringview name, const cardlist_type& mainlist, const cardlist_type& extralist, const cardlist_type& sidelist, uint32_t master) {
	const auto fullname = GetDeckPath(name);
	FileStream deckfile{ fullname, FileStream::out };
	if(deckfile.fail())
		return false;
	deckfile << "#created by " << BufferIO::EncodeUTF8(mainGame->ebNickName->getText()) << "\n#main\n";
	for(auto card : mainlist)
		deckfile << MakeYdkEntryString(card);
	deckfile << "#extra\n";
	for(auto card : extralist)
		deckfile << MakeYdkEntryString(card);
	deckfile << "!side\n";
	for(auto card : sidelist)
		deckfile << MakeYdkEntryString(card);
	if(master)
		deckfile << "#master\n" << MakeYdkEntryString(master);
	return true;
}
std::string DeckManager::MakeYdkEntryString(uint32_t code) {
	if(gGameConfig->addCardNamesToDeckList)
		return epro::format("# {}\n{}\n", BufferIO::EncodeUTF8(gDataManager->GetName(code)), code);
	return epro::to_string(code) + "\n";
}
std::wstring DeckManager::ExportDeckYdke(const Deck& deck) {
	auto decktobuf = [](const auto& src) {
		static cardlist_type cards;
		cards.resize(src.size());
		for(size_t i = 0; i < src.size(); i++) {
			cards[i] = src[i]->getRealCode();
		}
		return base64_encode((uint8_t*)cards.data(), cards.size() * sizeof(cardlist_type::value_type));
	};
	auto res = epro::format(L"ydke://{}!{}!{}!", decktobuf(deck.main), decktobuf(deck.extra), decktobuf(deck.side));
	// Domain: the Deck Master as a 4th segment, older importers ignore it.
	if(deck.master)
		res.append(epro::format(L"{}!", decktobuf(Deck::Vector{ deck.master })));
	return res;
}
std::wstring DeckManager::ExportDeckCardNames(Deck deck) {
	std::wstring res;
	std::sort(deck.main.begin(), deck.main.end(), DataManager::deck_sort_lv);
	std::sort(deck.extra.begin(), deck.extra.end(), DataManager::deck_sort_lv);
	std::sort(deck.side.begin(), deck.side.end(), DataManager::deck_sort_lv);
	auto serialize = [&](const auto& list) {
		uint32_t prev = 0;
		uint32_t count = 0;
		for(const auto& card : list) {
			auto code = card->code;
			if(card->alias && abs((int)(card->alias - card->code)) < 10) {
				code = card->alias;
			}
			if(!prev) {
				prev = code;
				count = 1;
			} else if(prev && code != prev) {
				res.append(epro::format(L"{} {}\n", count, gDataManager->GetName(prev)));
				count = 1;
				prev = code;
			} else {
				count++;
			}
		}
		if(prev)
			res.append(epro::format(L"{} {}\n", count, gDataManager->GetName(prev)));
	};
	bool prev = false;
	if(deck.main.size()) {
		res.append(L"Main Deck:\n");
		serialize(deck.main);
		prev = true;
	}
	if(deck.extra.size()) {
		if(prev)
			res.append(L"\n\n");
		res.append(L"Extra Deck:\n");
		serialize(deck.extra);
		prev = true;
	}
	if(deck.side.size()) {
		if(prev)
			res.append(L"\n\n");
		res.append(L"Side Deck:\n");
		serialize(deck.side);
		prev = true;
	}
	if(deck.master) {
		if(prev)
			res.append(L"\n\n");
		res.append(epro::format(L"Deck Master:\n1 {}\n", gDataManager->GetName(deck.master->getRealCode())));
	}
	return res;
}
static cardlist_type BufferToCardlist(const std::vector<uint8_t>& input) {
	cardlist_type vect(input.size() / sizeof(uint32_t));
	memcpy(vect.data(), input.data(), vect.size() * sizeof(uint32_t));
	return vect;
}
void DeckManager::ImportDeckYdke(Deck& deck, epro::wstringview buffer) {
	buffer.remove_prefix(L"ydke://"sv.size());
	size_t delimiters[4];
	int delim = 0;
	for(size_t i = 0; delim < 4 && i < buffer.size() && buffer[i]; i++) {
		if(buffer[i] == L'!') {
			delimiters[delim++] = i;
		}
	}
	if(delim < 3)
		return;
	const auto mainlist = BufferToCardlist(base64_decode(buffer.substr(0, delimiters[0])));
	const auto extralist = BufferToCardlist(base64_decode(buffer.substr(delimiters[0] + 1, delimiters[1] - delimiters[0])));
	const auto sidelist = BufferToCardlist(base64_decode(buffer.substr(delimiters[1] + 1, delimiters[2] - delimiters[1])));
	// Domain: optional 4th segment with the Deck Master.
	uint32_t master = 0;
	if(delim == 4) {
		const auto masterlist = BufferToCardlist(base64_decode(buffer.substr(delimiters[2] + 1, delimiters[3] - delimiters[2])));
		if(!masterlist.empty())
			master = masterlist.front();
	}
	LoadDeck(deck, mainlist, sidelist, &extralist, RITUAL_LOCATION::DEFAULT, master);
}
template<size_t N>
uint32_t gzinflate(const std::vector<uint8_t>& in, uint8_t(&buffer)[N]) {
	if(in.empty())
		return 0;
	z_stream z{};

	if(inflateInit2(&z, -MAX_WBITS) != Z_OK)
		return 0;

	z.next_in = (decltype(z.next_in))in.data();
	z.avail_in = static_cast<decltype(z.avail_in)>(in.size());

	z.next_out = buffer;
	z.avail_out = N;

	if(inflate(&z, Z_SYNC_FLUSH) < 0 || inflateEnd(&z) != Z_OK)
		return 0;

	return N - z.avail_out;
}

static constexpr size_t BufferSize(size_t mainc, size_t sidec) {
	return (2 * sizeof(uint8_t)) + ((mainc + sidec) * sizeof(uint32_t));
}

bool DeckManager::ImportDeckBase64Omega(Deck& deck, epro::wstringview buffer) {
	constexpr size_t max_main = 60 + 15;
	constexpr size_t max_side = 15;
	constexpr size_t max_size = BufferSize(max_main, max_side);
	uint8_t out_buf[max_size];
	const auto size = gzinflate(base64_decode(buffer, false, true), out_buf);
	if(size < 6) //counts and at least 1 card
		return false;
	const uint8_t mainc = out_buf[0];
	if(mainc > max_main)
		return false;
	const uint8_t sidec = out_buf[1];
	if(sidec > max_side)
		return false;
	if(size < BufferSize(mainc, sidec))
		return false;
	LoadDeckFromBuffer(deck, reinterpret_cast<uint32_t*>(out_buf + 2), mainc, sidec);
	return true;
}
bool DeckManager::DeleteDeck([[maybe_unused]] Deck& deck, epro::path_stringview name) {
	return Utils::FileDelete(GetDeckPath(name));
}
bool DeckManager::RenameDeck(epro::path_stringview oldname, epro::path_stringview newname) {
	return Utils::FileMove(GetDeckPath(oldname), GetDeckPath(newname));
}
}

// Compares the card texts built into the client with the ones written by tools/domain_text:
//   python3 tools/domain_text/domain_text.py build --cdb cards.cdb --cards all --out domain-texts.cdb
//   TEST=domain_texts_test bash run_dmz_ui_test.sh <build root> <cards.cdb> <domain-texts.cdb>
#include <cstdio>
#include <string>
#include <sqlite3.h>
#include "bufferio.h"
#include "data_manager.h"
#include "text_types.h"
#include "utils.h"

int main(int argc, char* argv[]) {
	using namespace ygo;
	if(argc < 3)
		return 2;
	DataManager manager;
	if(!manager.LoadDB(epro::path_stringview{ argv[1] })) {
		puts("the card database can't be read");
		return 2;
	}
	sqlite3* db = nullptr;
	sqlite3_stmt* stmt = nullptr;
	if(sqlite3_open_v2(argv[2], &db, SQLITE_OPEN_READONLY, nullptr) != SQLITE_OK
	   || sqlite3_prepare_v2(db, "select id, desc from texts", -1, &stmt, nullptr) != SQLITE_OK) {
		puts("the Domain texts can't be read");
		return 2;
	}
	size_t expected = 0, different = 0, found = 0;
	while(sqlite3_step(stmt) == SQLITE_ROW) {
		++expected;
		const auto code = static_cast<uint32_t>(sqlite3_column_int64(stmt, 0));
		const epro::stringview text{ reinterpret_cast<const char*>(sqlite3_column_text(stmt, 1)), static_cast<size_t>(sqlite3_column_bytes(stmt, 1)) };
		// decoded as the card panel does it: the texts have no null character at their end
		const auto shown = manager.GetDomainText(code);
		if(shown != text || BufferIO::DecodeUTF8(shown) != BufferIO::DecodeUTF8(std::string{ text })) {
			++different;
			printf("different: %u\n", code);
		}
	}
	sqlite3_finalize(stmt);
	sqlite3_close(db);
	for(auto& card : manager.cards)
		found += !manager.GetDomainText(card.first).empty();
	// a text that isn't the one the Domain text was written for
	const uint32_t raigeki = 12580477;
	const bool known = !manager.GetDomainText(raigeki).empty();
	manager.cards[raigeki]._strings.text += L" ";
	const bool outdated = !manager.GetDomainText(raigeki).empty();
	printf("%zu texts, %zu different, %zu in the client, changed official text: %s\n", expected, different, found, known && !outdated ? "official" : "WRONG");
	return expected && !different && found == expected && known && !outdated ? 0 : 1;
}

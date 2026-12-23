#ifndef CLIENT_FIELD_H
#define CLIENT_FIELD_H

#include <atomic>
#include <vector>
#include <set>
#include <map>
#include <IEventReceiver.h>
#include <vector3d.h>
#include <vector2d.h>
#include <S3DVertex.h>

namespace ygo {

class ClientCard;

// Player numbers of the client ("views"): 0 is the player at the bottom of the
// screen. With 3 or 4 players the others follow in turn order.
constexpr int MAX_VIEWS = 4;
// The side of the big field a view is drawn on.
constexpr uint8_t NO_HOVERED_PLAYER = 0xff;
constexpr int Side(int view) { return view == 0 ? 0 : 1; }

struct ChainInfo {
	irr::core::vector3df chain_pos;
	ClientCard* chain_card;
	uint32_t code;
	uint64_t desc;
	uint8_t controler;
	uint8_t location;
	uint32_t sequence;
	bool solved;
	std::set<ClientCard*> target;
	void UpdateDrawCoordinates();
};

class ClientField final : public irr::IEventReceiver {
public:
	std::vector<ClientCard*> deck[MAX_VIEWS];
	std::vector<ClientCard*> hand[MAX_VIEWS];
	std::vector<ClientCard*> mzone[MAX_VIEWS];
	std::vector<ClientCard*> szone[MAX_VIEWS];
	std::vector<ClientCard*> grave[MAX_VIEWS];
	std::vector<ClientCard*> remove[MAX_VIEWS];
	std::vector<ClientCard*> extra[MAX_VIEWS];
	std::vector<ClientCard*> limbo_temp;
	std::set<ClientCard*> overlay_cards;
	std::vector<ClientCard*> summonable_cards;
	std::vector<ClientCard*> spsummonable_cards;
	std::vector<ClientCard*> msetable_cards;
	std::vector<ClientCard*> ssetable_cards;
	std::vector<ClientCard*> reposable_cards;
	std::vector<ClientCard*> activatable_cards;
	std::vector<ClientCard*> attackable_cards;
	std::vector<ClientCard*> conti_cards;
	ClientCard* skills[MAX_VIEWS];
	// Domain: the Deck Master in each player's Deck Master Zone and how many
	// times it was returned there (its summoning cost is 500 LP per return)
	ClientCard* dmz[MAX_VIEWS];
	uint32_t dmz_returns[MAX_VIEWS];
	std::vector<std::pair<uint64_t, uint8_t>> activatable_descs;
	std::vector<uint64_t> select_options;
	std::vector<ChainInfo> chains;
	int extra_p_count[MAX_VIEWS];

	size_t selected_option;
	ClientCard* attacker;
	ClientCard* attack_target;
	// 3 or 4 players: the player attacked directly
	uint8_t attacked_view;
	uint16_t disabled_zones[MAX_VIEWS];
	uint32_t selectable_field;
	uint32_t selected_field;
	// the player whose zones are the upper half of the two fields above
	uint8_t select_place_view;
	// views of the opponents to choose from in the option window
	std::vector<uint8_t> select_opponents;
	std::wstring GetOptionText(size_t option) const;
	uint32_t select_min;
	uint32_t select_max;
	uint32_t must_select_count;
	uint32_t select_sumval;
	uint8_t select_mode;
	bool select_cancelable;
	bool select_ready;
	uint8_t announce_count;
	uint16_t select_counter_count;
	uint16_t select_counter_type;
	std::vector<ClientCard*> queued_panel_confirm_cards;
	std::vector<ClientCard*> selectable_cards;
	std::vector<ClientCard*> selected_cards;
	std::vector<ClientCard*> must_select_cards;
	std::set<ClientCard*> selectsum_cards;
	std::vector<ClientCard*> selectsum_all;
	std::vector<uint64_t> declare_opcodes;
	std::vector<ClientCard*> display_cards;
	std::vector<int> sort_list;
	std::map<uint64_t, int> player_desc_hints[MAX_VIEWS];
	bool grave_act[MAX_VIEWS];
	bool remove_act[MAX_VIEWS];
	bool deck_act[MAX_VIEWS];
	bool extra_act[MAX_VIEWS];
	bool pzone_act[MAX_VIEWS];
	bool dmz_act[MAX_VIEWS];
	bool conti_act;
	bool chain_forced;
	ChainInfo current_chain;
	bool last_chain;
	bool deck_reversed;
	bool conti_selecting;

	ClientField();
	void Clear();
	void Initial(uint8_t player, uint32_t deckc, uint32_t extrac);
	std::vector<ClientCard*>* GetList(uint8_t location, uint8_t controler);
	ClientCard* GetCard(uint8_t controler, uint8_t location, size_t sequence, size_t sub_seq = 0);
	void AddCard(ClientCard* pcard, uint8_t controler, uint8_t location, uint32_t sequence);
	ClientCard* RemoveCard(uint8_t controler, uint8_t location, uint32_t sequence);
	void PutInDeckMasterZone(ClientCard* pcard, uint8_t controler);
	ClientCard* TakeFromDeckMasterZone(uint8_t controler);
	bool HasDeckMasterZone() const;
	void ForgetCard(ClientCard* pcard);
	void EmptyBoard(uint8_t view);
	void UpdateCard(uint8_t controler, uint8_t location, uint32_t sequence, const uint8_t* data, uint32_t len = 0);
	void UpdateFieldCard(uint8_t controler, uint8_t location, const uint8_t* data, uint32_t len = 0);
	void ClearCommandFlag();
	void ClearSelect();
	void ClearChainSelect();
	void ShowSelectCard(bool buttonok = false, bool chain = false);
	void ShowChainCard();
	void ShowLocationCard();
	void ShowSelectOption(uint64_t select_hint = 0, bool should_lock = true);
	void ReplaySwap();
	// 3 or 4 players: show the duel from the seat of another view
	void SetViewer(uint8_t view);
	// 3 or 4 players: the opponent whose board is shown at full size
	void SetFrontView(uint8_t view);
	void FocusOnSelection();
	// applied before the next frame is drawn
	std::atomic<uint8_t> next_front_view{ 0 };
	bool IsAttackOnBigField() const;
	bool IsOnBigField(const ClientCard* pcard) const;
	const irr::video::S3DVertex* GetMonsterZone(uint8_t view, uint32_t sequence) const;
	void RefreshAllCards();
	void RefreshHandHitboxes();

	void GetChainDrawCoordinates(uint8_t controler, uint8_t location, uint32_t sequence, irr::core::vector3df* t);
	void GetCardDrawCoordinates(ClientCard* pcard, irr::core::vector3df* t, irr::core::vector3df* r, bool setTrans = false);
	void MoveCard(ClientCard* pcard, float frame);
	void FadeCard(ClientCard* pcard, float alpha, float frame);
	bool ShowSelectSum();
	bool CheckSelectSum();
	void ShowSelectRace(uint64_t race);
	bool check_min(const std::set<ClientCard*>& left, std::set<ClientCard*>::const_iterator index, int min, int max);
	bool check_sel_sum_s(const std::set<ClientCard*>& left, size_t index, int acc);
	void check_sel_sum_t(const std::set<ClientCard*>& left, int acc);
	bool check_sum(std::set<ClientCard*>::const_iterator index, std::set<ClientCard*>::const_iterator end, int acc, uint32_t count);

	size_t UpdateDeclarableList(bool refresh = false);

	irr::gui::IGUIElement* panel;
	std::vector<uint32_t> ancard;
	uint8_t hovered_controler;
	uint16_t hovered_location;
	uint32_t hovered_sequence;
	uint8_t command_controler;
	uint16_t command_location;
	uint32_t command_sequence;
	ClientCard* hovered_card;
	uint8_t hovered_player{ NO_HOVERED_PLAYER };
	ClientCard* clicked_card;
	ClientCard* command_card;
	ClientCard* highlighting_card;
	uint16_t list_command;

	bool OnEvent(const irr::SEvent& event) override;
	bool OnCommonEvent(const irr::SEvent& event, bool& stopPropagation);
	// the board at the side that is under the mouse, or 0
	uint8_t hovered_side_board{ 0 };
	bool GetHoverSideBoard(const irr::core::vector2d<irr::s32>& mouse);
	void GetHoverField(const irr::core::vector2d<irr::s32>& mouse);
	void ShowMenu(int flag, int x, int y);
	void UpdateChainButtons(irr::gui::IGUIElement* caller = nullptr);
	void ShowCancelOrFinishButton(int buttonOp);
	void SetShowMark(ClientCard* pcard, bool enable);
	void ShowCardInfoInList(ClientCard* pcard, irr::gui::IGUIElement* element, irr::gui::IGUIElement* parent);
	void SetResponseSelectedCards() const;
	void SetResponseSelectedOption() const;
	void CancelOrFinish();
	void ShowPileDisplayCards(int location, int player);
	void SendRPSResult(uint8_t i);
};

}

#define LOCATION_SKILL   0x400
// Domain: client-only location of a card in the Deck Master Zone; the core
// reports it as location 0, sequence DMZ_SEQUENCE
#define LOCATION_DMZ     0x800

#endif //CLIENT_FIELD_H

/*
 * Copyright (c) 2026, MASQPro contributors
 *
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// Domain with 3-4 players: a player who lost leaves the duel and the others go on.
#include <algorithm>
#include "bit.h"
#include "card.h"
#include "duel.h"
#include "effect.h"
#include "field.h"

namespace {
template<typename T>
uint64_t lowest_bits(T available, uint32_t count) {
	uint64_t res = 0;
	for(uint32_t i = 0; i < sizeof(T) * 8 && count; ++i) {
		if(available >> i & 1) {
			res |= uint64_t(1) << i;
			--count;
		}
	}
	return res;
}
// cards whose values add up to acc, or fewer tries than that would take
bool find_sum(const card_vector& cards, size_t from, int32_t acc, int32_t max, card_vector& chosen, int32_t& tries) {
	if(acc == 0)
		return true;
	if(acc < 0 || max == 0 || --tries < 0)
		return false;
	for(size_t i = from; i < cards.size(); ++i) {
		const int32_t values[] = { static_cast<int32_t>(cards[i]->sum_param & 0xffff), static_cast<int32_t>(cards[i]->sum_param >> 16) };
		for(auto value : values) {
			if(value <= 0)
				continue;
			chosen.push_back(cards[i]);
			if(find_sum(cards, i + 1, acc - value, max - 1, chosen, tries))
				return true;
			chosen.pop_back();
		}
	}
	return false;
}
}

// Answers the question at the front of the queue if it is for a player who isn't there: decline what can be
// declined, pass, go to the next phase, or else take the first valid choice.
bool field::auto_answer() {
	auto& unit = core.units.front();
	auto asked = [&](const auto* arg) { return arg && arg->step > 0 && is_absent(arg->playerid); };
	auto first_cards = [&](size_t count) {
		return_cards.clear();
		return_cards.list.assign(core.select_cards.begin(), core.select_cards.begin() + std::min(count, core.select_cards.size()));
	};
	if(auto* arg = Processors::get_opt_variant<Processors::SelectBattleCmd>(unit); asked(arg)) {
		returns.set<int32_t>(0, core.to_m2 ? 2 : 3);
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectIdleCmd>(unit); asked(arg)) {
		returns.set<int32_t>(0, core.to_ep ? 7 : 6);
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectEffectYesNo>(unit); asked(arg)) {
		returns.set<int32_t>(0, 0);
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectYesNo>(unit); asked(arg)) {
		returns.set<int32_t>(0, 0);
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectOption>(unit); asked(arg)) {
		returns.set<int32_t>(0, 0);
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectCard>(unit); asked(arg)) {
		first_cards(arg->min);
		return_cards.canceled = arg->cancelable || arg->min == 0;
		if(return_cards.canceled)
			return_cards.list.clear();
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectCardCodes>(unit); asked(arg)) {
		return_card_codes.clear();
		return_card_codes.canceled = arg->cancelable || arg->min == 0;
		if(!return_card_codes.canceled)
			return_card_codes.list.assign(core.select_cards_codes.begin(), core.select_cards_codes.begin() + arg->min);
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectUnselectCard>(unit); asked(arg)) {
		return_cards.clear();
		if(arg->cancelable || arg->finishable)
			return_cards.canceled = true;
		else
			return_cards.list.push_back(core.select_cards.size() ? core.select_cards.front() : core.unselect_cards.front());
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectChain>(unit); asked(arg)) {
		returns.set<int32_t>(0, arg->forced ? 0 : -1);
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectPlace>(unit); asked(arg)) {
		const uint8_t opponent = is_seat(arg->opponent) ? arg->opponent : opponent_of(arg->playerid);
		uint8_t pt = 0;
		uint8_t missing = arg->count;
		for(uint32_t i = 0; i < 32 && missing; ++i) {
			if(arg->flag >> i & 1)
				continue;
			returns.set<uint8_t>(pt, i < 16 ? arg->playerid : opponent);
			returns.set<uint8_t>(pt + 1, i & 8 ? LOCATION_SZONE : LOCATION_MZONE);
			returns.set<uint8_t>(pt + 2, i & 7);
			pt += 3;
			--missing;
		}
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectOpponent>(unit); asked(arg)) {
		auto seat = next_seat(arg->playerid);
		for(uint8_t i = 1; i < seats_from(arg->playerid) && !(arg->seats >> seat & 1); ++i)
			seat = next_seat(seat);
		returns.set<uint8_t>(0, seat);
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectPosition>(unit); asked(arg)) {
		returns.set<int32_t>(0, static_cast<int32_t>(lowest_bits<uint8_t>(arg->positions & 0xf, 1)));
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectTributeP>(unit); asked(arg)) {
		return_cards.clear();
		if(arg->cancelable || arg->min == 0)
			return_cards.canceled = true;
		int32_t total = 0;
		for(auto it = core.select_cards.begin(); !return_cards.canceled && it != core.select_cards.end() && total < arg->min; ++it) {
			return_cards.list.push_back(*it);
			total += (*it)->release_param;
		}
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectCounter>(unit); asked(arg)) {
		int32_t left = arg->count;
		for(uint32_t i = 0; i < core.select_cards.size(); ++i) {
			const auto taken = std::min<int32_t>(left, core.select_cards[i]->get_counter(arg->countertype));
			returns.set<int16_t>(i, static_cast<int16_t>(taken));
			left -= taken;
		}
	} else if(auto* arg = Processors::get_opt_variant<Processors::SelectSum>(unit); asked(arg)) {
		return_cards.clear();
		int32_t acc = arg->acc & 0xffff;
		for(auto& pcard : core.must_select_cards)
			acc -= pcard->sum_param & 0xffff;
		int32_t tries = 20000;
		if(arg->max == 0 || !find_sum(core.select_cards, 0, acc, arg->max, return_cards.list, tries)) {
			return_cards.list.clear();
			for(auto it = core.select_cards.begin(); it != core.select_cards.end() && acc > 0; ++it) {
				return_cards.list.push_back(*it);
				acc -= (*it)->sum_param & 0xffff;
			}
		}
	} else if(auto* arg = Processors::get_opt_variant<Processors::SortCard>(unit); asked(arg)) {
		returns.set<int8_t>(0, -1);
	} else if(auto* arg = Processors::get_opt_variant<Processors::AnnounceRace>(unit); asked(arg)) {
		returns.set<uint64_t>(0, lowest_bits(arg->available, arg->count));
	} else if(auto* arg = Processors::get_opt_variant<Processors::AnnounceAttribute>(unit); asked(arg)) {
		returns.set<uint32_t>(0, static_cast<uint32_t>(lowest_bits(arg->available, arg->count)));
	} else if(auto* arg = Processors::get_opt_variant<Processors::AnnounceCard>(unit); asked(arg)) {
		returns.set<int32_t>(0, CARD_MARINE_DOLPHIN);
	} else if(auto* arg = Processors::get_opt_variant<Processors::AnnounceNumber>(unit); asked(arg)) {
		returns.set<int32_t>(0, 0);
	} else if(auto* arg = Processors::get_opt_variant<Processors::RockPaperScissors>(unit); arg && arg->step > 0
			&& is_absent(arg->step == 1 ? arg->first : arg->second)) {
		// not over yet after the first hand: it is played as an answer
		returns.set<int32_t>(0, arg->step == 1 ? 1 : 2);
		return false;
	} else
		return false;
	return true;
}

// The card is not in the duel anymore. No event: this cannot be responded to.
void field::take_out_of_duel(card* pcard) {
	const bool visible = is_playing(pcard->overlay_target ? pcard->overlay_target->current.controler : pcard->current.controler) && !pcard->in_dmz;
	if(visible) {
		pcard->current.reason = REASON_RULE;
		auto message = pduel->new_message(MSG_MOVE);
		message->write<uint32_t>(pcard->data.code);
		message->write(pcard->get_info_location());
		message->write(loc_info{});
		message->write<uint32_t>(pcard->current.reason);
	}
	pcard->enable_field_effect(false);
	if(pcard->unique_code && (pcard->current.location & LOCATION_ONFIELD))
		remove_unique_card(pcard);
	if(pcard->overlay_target)
		pcard->overlay_target->xyz_remove(pcard);
	else if(pcard->in_dmz) {
		dmz_leave(pcard, false);
		pcard->current.controler = PLAYER_NONE;
		pcard->current.location = 0;
		pcard->current.sequence = 0;
	} else {
		const auto seat = pcard->current.controler;
		const auto location = pcard->current.location;
		remove_card(pcard);
		if(location == LOCATION_DECK && !is_playing(seat))
			core.shuffle_deck_check[seat] = false;
	}
	if(pcard->equiping_target)
		pcard->unequip();
	pcard->fieldid = infos.field_id++;
	pcard->fieldid_r = pcard->fieldid;
	pcard->reset(RESET_LEAVE, RESET_EVENT);
	pcard->clear_relate_effect();
	pcard->clear_card_target();
	// a summon in progress ends as a negated one
	pcard->set_status(STATUS_SUMMONING | STATUS_SPSUMMON_STEP | STATUS_LEAVE_CONFIRMED | STATUS_CHAINING, FALSE);
	if(pcard == core.attacker)
		pcard->set_status(STATUS_ATTACK_CANCELED, TRUE);
}

bool field::process(Processors::Eliminate& arg) {
	auto lost = [&](uint8_t p) { return p < SEAT_SLOTS && (arg.losers >> p & 1); };
	switch(arg.step) {
	case 0: {
		for(auto p : table.ring) {
			if(lost(p))
				table.remove(p);
		}
		// their activated effects that didn't resolve yet, and those waiting to be activated
		for(auto& ch : core.current_chain) {
			if(lost(ch.triggering_player))
				ch.flag |= CHAIN_ELIMINATED;
		}
		auto theirs = [&](const chain& ch) { return lost(ch.triggering_player); };
		core.new_fchain.remove_if(theirs);
		core.new_ochain.remove_if(theirs);
		for(auto it = core.quick_f_chain.begin(); it != core.quick_f_chain.end();) {
			if(theirs(it->second))
				it = core.quick_f_chain.erase(it);
			else
				++it;
		}
		// every card, in a fixed order
		auto sort_card = [&](card* pcard, uint8_t controler) {
			if((pcard->data.type & TYPE_TOKEN) && lost(pcard->owner) && !lost(controler)) {
				// a Token they gave to someone stays
				pcard->owner = controler;
			} else if(lost(pcard->owner)) {
				arg.leaving.push_back(pcard);
			} else if(lost(controler)) {
				if(pcard->overlay_target) {
					if(lost(pcard->overlay_target->owner))
						arg.to_grave.insert(pcard);
				} else
					arg.returning.push_back(pcard);
			}
		};
		for(auto p : table.ring) {
			auto& pl = player[p];
			for(auto* list : { &pl.list_mzone, &pl.list_szone, &pl.list_hand, &pl.list_main, &pl.list_grave, &pl.list_remove, &pl.list_extra }) {
				for(auto& pcard : *list) {
					if(!pcard)
						continue;
					sort_card(pcard, p);
					for(auto& material : pcard->xyz_materials)
						sort_card(material, p);
				}
			}
			if(pl.deck_master && pl.deck_master->in_dmz && lost(p))
				arg.leaving.push_back(pl.deck_master);
		}
		// a direct attack on them is replayed, like one on a monster that left
		if(core.attacker && !core.attack_target && lost(core.attacked_player)) {
			if(infos.phase == PHASE_DAMAGE || infos.phase == PHASE_DAMAGE_CAL)
				core.attacker->set_status(STATUS_ATTACK_CANCELED, TRUE);
			else
				core.attack_rollback = true;
		}
		if(arg.to_grave.size())
			send_to(std::exchange(arg.to_grave, {}), nullptr, REASON_RULE, PLAYER_NONE, PLAYER_NONE, LOCATION_GRAVE, 0, POS_FACEUP);
		return FALSE;
	}
	case 1: {
		card_set equips;
		for(auto& pcard : arg.leaving) {
			if(!pcard->in_dmz && !pcard->overlay_target && pcard->current.location == 0)
				continue;
			for(auto& equip : card_set{ pcard->equiping_cards.begin(), pcard->equiping_cards.end() }) {
				equip->unequip();
				equips.insert(equip);
			}
			take_out_of_duel(pcard);
		}
		// what was equipped to them has lost its target
		for(auto& pcard : equips) {
			if(pcard->current.location != LOCATION_SZONE)
				continue;
			arg.returning.erase(std::remove(arg.returning.begin(), arg.returning.end(), pcard), arg.returning.end());
			arg.to_grave.insert(pcard);
		}
		for(uint8_t p = 0; p < SEAT_SLOTS; ++p) {
			if(!lost(p))
				continue;
			player[p].deck_master = nullptr;
			player[p].dm_moved = false;
			core.overdraw[p] = false;
		}
		adjust_disable_check_list();
		return FALSE;
	}
	case 2: {
		// borrowed cards go back to the same kind of zone of their owner
		if(arg.index >= arg.returning.size()) {
			arg.step = 3;
			return FALSE;
		}
		card* pcard = arg.returning[arg.index];
		const auto owner = pcard->owner;
		const auto location = pcard->current.location;
		if(!lost(pcard->current.controler) || pcard->overlay_target || !location)
			return FALSE;
		pcard->current.reason = REASON_RULE;
		pcard->current.reason_effect = nullptr;
		pcard->current.reason_player = PLAYER_NONE;
		if(location == LOCATION_MZONE) {
			auto pr = pcard->single_effect.equal_range(EFFECT_SET_CONTROL);
			for(auto eit = pr.first; eit != pr.second;) {
				effect* peffect = eit->second;
				++eit;
				if(!peffect->condition)
					peffect->handler->remove_effect(peffect);
			}
			pcard->set_status(STATUS_ATTACK_CANCELED, TRUE);
			if(get_useable_count(pcard, owner, LOCATION_MZONE, owner, LOCATION_REASON_CONTROL) > 0)
				move_to_field(pcard, owner, owner, LOCATION_MZONE, pcard->current.position, FALSE);
			else
				arg.to_grave.insert(pcard);
		} else if(location == LOCATION_SZONE) {
			const auto sequence = pcard->current.sequence;
			if(sequence == 5) {
				if(!player[owner].list_szone[5])
					move_to_field(pcard, owner, owner, LOCATION_FZONE, pcard->current.position, FALSE);
				else
					arg.to_grave.insert(pcard);
			} else if(pcard->current.pzone) {
				if(is_location_useable(owner, LOCATION_PZONE, 0) || is_location_useable(owner, LOCATION_PZONE, 1))
					move_to_field(pcard, owner, owner, LOCATION_PZONE, pcard->current.position, FALSE);
				else
					arg.to_grave.insert(pcard);
			} else if(get_useable_count(pcard, owner, LOCATION_SZONE, owner, LOCATION_REASON_TOFIELD) > 0)
				move_to_field(pcard, owner, owner, LOCATION_SZONE, pcard->current.position, FALSE);
			else
				arg.to_grave.insert(pcard);
		} else
			send_to(pcard, nullptr, REASON_RULE, PLAYER_NONE, owner, location, location == LOCATION_DECK ? 2 : 0, pcard->current.position);
		return FALSE;
	}
	case 3: {
		card* pcard = arg.returning[arg.index++];
		if(pcard->current.location == LOCATION_MZONE && !lost(pcard->current.controler)) {
			pcard->reset(RESET_CONTROL, RESET_EVENT);
			pcard->filter_disable_related_cards();
		} else if((pcard->current.location & LOCATION_ONFIELD) && lost(pcard->current.controler))
			arg.to_grave.insert(pcard);
		arg.step = 1;
		return FALSE;
	}
	case 4: {
		if(arg.to_grave.size())
			send_to(std::exchange(arg.to_grave, {}), nullptr, REASON_RULE, PLAYER_NONE, PLAYER_NONE, LOCATION_GRAVE, 0, POS_FACEUP);
		return FALSE;
	}
	default: {
		for(auto p : table.ring) {
			if(!lost(p))
				continue;
			player[p].disabled_location = 0;
			core.hint_timing[p] = 0;
			auto message = pduel->new_message(MSG_ELIMINATED);
			message->write<uint8_t>(p);
			message->write<uint8_t>(core.lost_reason[p]);
		}
		core.re_adjust = true;
		adjust_instant();
		return TRUE;
	}
	}
}

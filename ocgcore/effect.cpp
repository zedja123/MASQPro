/*
 * Copyright (c) 2010-2015, Argon Sun (Fluorohydride)
 * Copyright (c) 2016-2024, Edoardo Lolletti (edo9300) <edoardo762@gmail.com>
 *
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
#include <vector>
#include "card.h"
#include "duel.h"
#include "effect.h"
#include "field.h"
#include "interpreter.h"

bool effect_sort_id(const effect* e1, const effect* e2) {
	return e1->id < e2->id;
}
bool effect_sort_by_id::operator()(effect* e1, effect* e2) const {
	return effect_sort_id(e1, e2);
}
bool effect_sort_by_initial_id::operator()(effect* e1, effect* e2) const {
	return e1->initial_id < e2->initial_id;
}
bool effect_sort_by_creation::operator()(const effect* e1, const effect* e2) const {
	return e1->serial < e2->serial;
}
int32_t effect::is_disable_related() {
	if (code == EFFECT_IMMUNE_EFFECT || code == EFFECT_DISABLE || code == EFFECT_CANNOT_DISABLE || code == EFFECT_FORBIDDEN)
		return TRUE;
	return FALSE;
}
int32_t effect::is_self_destroy_related() {
	if(code == EFFECT_UNIQUE_CHECK || code == EFFECT_SELF_DESTROY || code == EFFECT_SELF_TOGRAVE)
		return TRUE;
	return FALSE;
}
int32_t effect::is_can_be_forbidden() {
	uint32_t ctr = code & 0xf0000;
	if (is_flag(EFFECT_FLAG_CANNOT_DISABLE) && !is_flag(EFFECT_FLAG_CANNOT_NEGATE))
		return FALSE;
	if (code == EFFECT_CHANGE_CODE || ctr == EFFECT_COUNTER_PERMIT || ctr == EFFECT_COUNTER_LIMIT)
		return FALSE;
	return TRUE;
}
// check if a single/field/equip effect is available
// check properties: range, EFFECT_FLAG_OWNER_RELATE, STATUS_BATTLE_DESTROYED, STATUS_EFFECT_ENABLED, disabled/forbidden
// check fucntions: condition
// Multiplayer: `opponent` is the opponent the effect would apply to, if any. Without it, the
// condition is met if one opponent is enough to meet it.
// multiplayer: an effect only about cards of "my opponent", with a condition about that opponent as well
// ("during your opponent's turn", "if your opponent has more LP"), applies to those who meet it
int32_t effect::is_available_for(const card* pcard) {
	if(!is_available())
		return FALSE;
	const auto* game_field = pduel->game_field;
	if(!game_field->table.multi || !condition || s_range != 0 || o_range == 0)
		return TRUE;
	const auto seat = pcard->current.controler;
	return !game_field->is_seat(seat) || seat == get_handler_player() || is_available(seat);
}
int32_t effect::is_available(uint8_t opponent) {
	if (type & EFFECT_TYPE_ACTIONS)
		return FALSE;
	if ((type & (EFFECT_TYPE_SINGLE | EFFECT_TYPE_XMATERIAL)) && !(type & EFFECT_TYPE_FIELD)) {
		card* phandler = get_handler();
		card* powner = get_owner();
		if (phandler->current.controler == PLAYER_NONE && code != EFFECT_ADD_SETCODE && code != EFFECT_ADD_CODE && code != EFFECT_REVIVE_LIMIT)
			return FALSE;
		if(!is_in_range_of_symbolic_mzone(phandler))
			return FALSE;
		if(is_flag(EFFECT_FLAG_SINGLE_RANGE) && !in_range(phandler))
			return FALSE;
		if(is_flag(EFFECT_FLAG_SINGLE_RANGE) && !phandler->get_status(STATUS_EFFECT_ENABLED) && !is_flag(EFFECT_FLAG_IMMEDIATELY_APPLY))
			return FALSE;
		if(is_flag(EFFECT_FLAG_SINGLE_RANGE) && (phandler->current.location & LOCATION_ONFIELD) && !phandler->is_position(POS_FACEUP))
			return FALSE;
		if(is_flag(EFFECT_FLAG_OWNER_RELATE) && is_can_be_forbidden() && powner->is_status(STATUS_FORBIDDEN))
			return FALSE;
		if(powner == phandler && is_can_be_forbidden() && phandler->get_status(STATUS_FORBIDDEN))
			return FALSE;
		if(is_flag(EFFECT_FLAG_OWNER_RELATE) && !is_flag(EFFECT_FLAG_CANNOT_DISABLE) && powner->is_status(STATUS_DISABLED))
			return FALSE;
		if(powner == phandler && !is_flag(EFFECT_FLAG_CANNOT_DISABLE) && phandler->get_status(STATUS_DISABLED))
			return FALSE;
	}
	if (type & EFFECT_TYPE_EQUIP) {
		if(handler->current.controler == PLAYER_NONE)
			return FALSE;
		if(is_flag(EFFECT_FLAG_OWNER_RELATE) && is_can_be_forbidden() && owner->is_status(STATUS_FORBIDDEN))
			return FALSE;
		if(owner == handler && is_can_be_forbidden() && handler->get_status(STATUS_FORBIDDEN))
			return FALSE;
		if(is_flag(EFFECT_FLAG_OWNER_RELATE) && !is_flag(EFFECT_FLAG_CANNOT_DISABLE) && owner->is_status(STATUS_DISABLED))
			return FALSE;
		if(owner == handler && !is_flag(EFFECT_FLAG_CANNOT_DISABLE) && handler->get_status(STATUS_DISABLED))
			return FALSE;
		if(!is_flag(EFFECT_FLAG_SET_AVAILABLE)) {
			if(!(handler->get_status(STATUS_EFFECT_ENABLED)))
				return FALSE;
			if(!handler->is_position(POS_FACEUP))
				return FALSE;
		}
	}
	if (type & (EFFECT_TYPE_FIELD | EFFECT_TYPE_TARGET)) {
		card* phandler = get_handler();
		card* powner = get_owner();
		if (!is_flag(EFFECT_FLAG_FIELD_ONLY)) {
			if(phandler->current.controler == PLAYER_NONE)
				return FALSE;
			if(!is_in_range_of_symbolic_mzone(phandler) || !in_range(phandler))
				return FALSE;
			if(!phandler->get_status(STATUS_EFFECT_ENABLED) && !is_flag(EFFECT_FLAG_IMMEDIATELY_APPLY))
				return FALSE;
			if((phandler->current.location & LOCATION_ONFIELD) && !phandler->is_position(POS_FACEUP))
				return FALSE;
			if(is_flag(EFFECT_FLAG_OWNER_RELATE) && is_can_be_forbidden() && powner->is_status(STATUS_FORBIDDEN))
				return FALSE;
			if(powner == phandler && is_can_be_forbidden() && phandler->get_status(STATUS_FORBIDDEN))
				return FALSE;
			if(is_flag(EFFECT_FLAG_OWNER_RELATE) && !is_flag(EFFECT_FLAG_CANNOT_DISABLE) && powner->is_status(STATUS_DISABLED))
				return FALSE;
			if(powner == phandler && !is_flag(EFFECT_FLAG_CANNOT_DISABLE) && phandler->get_status(STATUS_DISABLED))
				return FALSE;
			if(phandler->is_status(STATUS_BATTLE_DESTROYED))
				return FALSE;
		}
	}
	if (!condition)
		return TRUE;
	int32_t res = FALSE;
	const auto* game_field = pduel->game_field;
	if(!game_field->table.multi) {
		pduel->lua->add_param<LuaParam::EFFECT>(this);
		res = pduel->lua->check_condition(condition, 1);
	} else {
		const auto self = get_handler_player();
		auto check = [&](uint8_t seat) {
			pduel->lua->add_param<LuaParam::EFFECT>(this);
			pduel->lua->bind_opponent = seat;
			return pduel->lua->check_condition(condition, 1);
		};
		if(game_field->is_seat(bound_opponent))
			res = check(bound_opponent);
		else if(game_field->is_seat(opponent) && opponent != self)
			return check(opponent);
		else {
			for(auto seat : game_field->seats()) {
				if(!game_field->are_opponents(self, seat))
					continue;
				res = check(seat);
				if(res || !pduel->lua->last_touched)
					break;
			}
		}
	}
	if(res) {
		if(!(status & EFFECT_STATUS_AVAILABLE))
			id = pduel->game_field->infos.field_id++;
		status |= EFFECT_STATUS_AVAILABLE;
	} else
		status &= ~EFFECT_STATUS_AVAILABLE;
	return res;
}
// reset_count: count of effect reset
// count_limit: left count of activation
// count_limit_max: max count of activation
int32_t effect::check_count_limit(uint8_t playerid) const {
	if(is_flag(EFFECT_FLAG_COUNT_LIMIT)) {
		if(count_limit == 0)
			return FALSE;
		if(count_code || count_flag) {
			uint32_t count = count_limit_max;
			if(count_flag & EFFECT_COUNT_CODE_SINGLE) {
				if(pduel->game_field->get_effect_code(get_handler()->fieldid, count_flag, count_hopt_index, PLAYER_NONE) >= count)
					return FALSE;
			} else {
				if(pduel->game_field->get_effect_code(count_code, count_flag, count_hopt_index, playerid) >= count)
					return FALSE;
			}
		}
	}
	return TRUE;
}
// check if an EFFECT_TYPE_ACTIONS effect can be activated
// for triggering effects, it checks EFFECT_FLAG_DAMAGE_STEP, EFFECT_FLAG_SET_AVAILABLE
int32_t effect::is_activateable(uint8_t playerid, const tevent& e, int32_t neglect_cond, int32_t neglect_cost, int32_t neglect_target, int32_t neglect_loc, int32_t neglect_faceup) {
	if(!(type & EFFECT_TYPE_ACTIONS))
		return FALSE;
	if(!check_count_limit(playerid))
		return FALSE;
	if (!is_flag(EFFECT_FLAG_FIELD_ONLY)) {
		// Domain: from the Deck Master Zone only the Pendulum Scale activation of the Deck Master
		if(card* phandler = get_handler(); phandler->in_dmz
			&& (!(type & EFFECT_TYPE_ACTIVATE) || !in_range(phandler) || !phandler->is_dmz_cost_payable()))
			return FALSE;
		if (type & EFFECT_TYPE_ACTIVATE) {
			if((handler->current.controler != playerid) && !(flag[0] & EFFECT_FLAG_BOTH_SIDE))
				return FALSE;
			if(pduel->game_field->check_unique_onfield(handler, playerid, LOCATION_SZONE))
				return FALSE;
			if(!(handler->data.type & TYPE_COUNTER)) {
				if((code < 1132 || code > 1149) && pduel->game_field->infos.phase == PHASE_DAMAGE && !is_flag(EFFECT_FLAG_DAMAGE_STEP)
					&& !pduel->game_field->get_cteffect(this, playerid, FALSE))
					return FALSE;
				if((code < 1134 || code > 1136) && pduel->game_field->infos.phase == PHASE_DAMAGE_CAL && !is_flag(EFFECT_FLAG_DAMAGE_CAL)
					&& !pduel->game_field->get_cteffect(this, playerid, FALSE))
					return FALSE;
			}
			uint32_t zone = 0xff;
			if(!(handler->data.type & (TYPE_FIELD | TYPE_PENDULUM)) && is_flag(EFFECT_FLAG_LIMIT_ZONE)) {
				pduel->lua->add_param<LuaParam::PLAYER>(playerid);
				pduel->lua->add_param<LuaParam::GROUP>(e.event_cards );
				pduel->lua->add_param<LuaParam::PLAYER>(e.event_player);
				pduel->lua->add_param<LuaParam::INT>(e.event_value);
				pduel->lua->add_param<LuaParam::EFFECT>(e.reason_effect );
				pduel->lua->add_param<LuaParam::INT>(e.reason);
				pduel->lua->add_param<LuaParam::PLAYER>(e.reason_player);
				zone = get_value(7);
				if(!zone)
					return FALSE;
			}
			// additional check for each location
			if(handler->current.location == LOCATION_SZONE) {
				if(handler->is_position(POS_FACEUP))
					return FALSE;
				if(handler->equiping_target)
					return FALSE;
				if(!(handler->data.type & (TYPE_FIELD | TYPE_PENDULUM)) && is_flag(EFFECT_FLAG_LIMIT_ZONE) && !(zone & (1u << handler->current.sequence)))
					return FALSE;
			} else {
				if(!(((handler->data.type & TYPE_FIELD) && (!is_flag(EFFECT_FLAG_LIMIT_ZONE) && value<=0)) || (!is_flag(EFFECT_FLAG_LIMIT_ZONE) && (value & LOCATION_FZONE)) || (!is_flag(EFFECT_FLAG_LIMIT_ZONE) && (value & LOCATION_HAND)))) {
					if (!is_flag(EFFECT_FLAG_LIMIT_ZONE) && (value & LOCATION_MZONE)) {
						if (pduel->game_field->get_useable_count(handler, playerid, LOCATION_MZONE, playerid, LOCATION_REASON_TOFIELD) <= 0)
							return FALSE;
					} else if ((handler->data.type & TYPE_PENDULUM) || (!is_flag(EFFECT_FLAG_LIMIT_ZONE) && (value & LOCATION_PZONE))) {
						if(!pduel->game_field->is_location_useable(playerid, LOCATION_PZONE, 0)
							&& !pduel->game_field->is_location_useable(playerid, LOCATION_PZONE, 1))
						return FALSE;
					} else {
						if (pduel->game_field->get_useable_count(handler, playerid, LOCATION_SZONE, playerid, LOCATION_REASON_TOFIELD, zone) <= 0)
							return FALSE;
					}
				}
			}
			// check activate in hand/in set turn
			int32_t ecode = 0;
			if(handler->current.location == LOCATION_HAND && !neglect_loc) {
				if(handler->data.type & TYPE_TRAP)
					ecode = EFFECT_TRAP_ACT_IN_HAND;
				else if((handler->data.type & TYPE_SPELL) && pduel->game_field->infos.turn_player != playerid) {
					if((handler->data.type & TYPE_QUICKPLAY) || handler->is_affected_by_effect(EFFECT_BECOME_QUICK))
						ecode = EFFECT_QP_ACT_IN_NTPHAND;
					else
						return FALSE;
				}
			} else if(handler->current.location == LOCATION_SZONE) {
				if((handler->data.type & TYPE_TRAP) && handler->get_status(STATUS_SET_TURN))
					ecode = EFFECT_TRAP_ACT_IN_SET_TURN;
				if((handler->data.type & TYPE_SPELL) && (handler->data.type & TYPE_QUICKPLAY || handler->is_affected_by_effect(EFFECT_BECOME_QUICK)) && handler->get_status(STATUS_SET_TURN))
					ecode = EFFECT_QP_ACT_IN_SET_TURN;
			}
			if(ecode) {
				bool available = false;
				effect_set eset;
				handler->filter_effect(ecode, &eset);
				for(const auto& peff : eset) {
					if(peff->check_count_limit(playerid)) {
						available = true;
						break;
					}
				}
				if(!available)
					return FALSE;
			}
			if(handler->is_status(STATUS_FORBIDDEN))
				return FALSE;
			if(handler->is_affected_by_effect(EFFECT_CANNOT_TRIGGER))
				return FALSE;
		} else if(!(type & EFFECT_TYPE_CONTINUOUS)) {
			card* phandler = get_handler();
			if(!pduel->game_field->is_flag(DUEL_TRIGGER_WHEN_PRIVATE_KNOWLEDGE) && !(phandler->get_type() & TYPE_MONSTER) && (get_active_type() & TYPE_MONSTER))
				return FALSE;
			if(!is_flag(EFFECT_FLAG2_CONTINUOUS_EQUIP) && (phandler->get_type() & TYPE_CONTINUOUS) && (phandler->get_type() & TYPE_EQUIP))
				return FALSE;
			if(!neglect_faceup && (phandler->current.location & (LOCATION_ONFIELD | LOCATION_REMOVED))) {
				if(!phandler->is_position(POS_FACEUP) && !is_flag(EFFECT_FLAG_SET_AVAILABLE))
					return FALSE;
				if(phandler->is_position(POS_FACEUP) && !phandler->is_status(STATUS_EFFECT_ENABLED))
					return FALSE;
			}
			if(!(type & (EFFECT_TYPE_FLIP | EFFECT_TYPE_TRIGGER_F)) && !((type & EFFECT_TYPE_TRIGGER_O) && (type & EFFECT_TYPE_SINGLE))) {
				if((code < 1132 || code > 1149) && pduel->game_field->infos.phase == PHASE_DAMAGE && !is_flag(EFFECT_FLAG_DAMAGE_STEP))
					return FALSE;
				if((code < 1134 || code > 1136) && pduel->game_field->infos.phase == PHASE_DAMAGE_CAL && !is_flag(EFFECT_FLAG_DAMAGE_CAL))
					return FALSE;
			}
			if(phandler->current.location == LOCATION_OVERLAY)
				return FALSE;
			if((type & EFFECT_TYPE_FIELD) && (phandler->current.controler != playerid) && !is_flag(EFFECT_FLAG_BOTH_SIDE | EFFECT_FLAG_EVENT_PLAYER))
				return FALSE;
			if(!pduel->game_field->is_flag(DUEL_TRIGGER_WHEN_PRIVATE_KNOWLEDGE) && !pduel->game_field->is_flag(DUEL_RETURN_TO_DECK_TRIGGERS) &&
			   (phandler->current.location == LOCATION_DECK
				|| (phandler->current.location == LOCATION_EXTRA && (phandler->current.position & POS_FACEDOWN)))) {
				if((type & EFFECT_TYPE_SINGLE) && code != EVENT_TO_DECK)
					return FALSE;
				if((type & EFFECT_TYPE_FIELD) && !(range & (LOCATION_DECK | LOCATION_EXTRA)))
					return FALSE;
			}
			if(phandler->is_status(STATUS_FORBIDDEN))
				return FALSE;
			if(phandler->is_affected_by_effect(EFFECT_CANNOT_TRIGGER))
				return FALSE;
		} else {
			card* phandler = get_handler();
			if((type & EFFECT_TYPE_FIELD) && phandler->is_status(STATUS_BATTLE_DESTROYED))
				return FALSE;
			if(((type & EFFECT_TYPE_FIELD) || ((type & EFFECT_TYPE_SINGLE) && is_flag(EFFECT_FLAG_SINGLE_RANGE))) && (phandler->current.location & LOCATION_ONFIELD)
			        && (!phandler->is_position(POS_FACEUP) || !phandler->is_status(STATUS_EFFECT_ENABLED)))
				return FALSE;
			if((type & EFFECT_TYPE_SINGLE) && is_flag(EFFECT_FLAG_SINGLE_RANGE) && !in_range(phandler))
				return FALSE;
			if(is_flag(EFFECT_FLAG_OWNER_RELATE) && is_can_be_forbidden() && owner->is_status(STATUS_FORBIDDEN))
				return FALSE;
			if(phandler == owner && is_can_be_forbidden() && phandler->is_status(STATUS_FORBIDDEN))
				return FALSE;
			if(is_flag(EFFECT_FLAG_OWNER_RELATE) && !is_flag(EFFECT_FLAG_CANNOT_DISABLE) && owner->is_status(STATUS_DISABLED))
				return FALSE;
			if(phandler == owner && !is_flag(EFFECT_FLAG_CANNOT_DISABLE) && phandler->is_status(STATUS_DISABLED))
				return FALSE;
		}
	} else {
		if((get_owner_player() != playerid) && !is_flag(EFFECT_FLAG_BOTH_SIDE))
			return FALSE;
	}
	pduel->game_field->save_lp_cost();
	effect* oreason = pduel->game_field->core.reason_effect;
	uint8_t op = pduel->game_field->core.reason_player;
	pduel->game_field->core.reason_effect = this;
	pduel->game_field->core.reason_player = playerid;
	int32_t result = TRUE;
	if(!(type & EFFECT_TYPE_CONTINUOUS))
		result = is_action_check(playerid);
	if(result)
		result = is_activate_ready(playerid, e, neglect_cond, neglect_cost, neglect_target);
	pduel->game_field->core.reason_effect = oreason;
	pduel->game_field->core.reason_player = op;
	pduel->game_field->restore_lp_cost();
	return result;
}
// check functions: value of EFFECT_CANNOT_ACTIVATE, target, cost of EFFECT_ACTIVATE_COST
int32_t effect::is_action_check(uint8_t playerid) {
	effect_set eset;
	pduel->game_field->filter_player_effect(playerid, EFFECT_CANNOT_ACTIVATE, &eset);
	for(const auto& peff : eset) {
		pduel->lua->add_param<LuaParam::EFFECT>(this);
		pduel->lua->add_param<LuaParam::PLAYER>(playerid);
		if(peff->check_value_condition(2))
			return FALSE;
	}
	eset.clear();
	pduel->game_field->filter_player_effect(playerid, EFFECT_ACTIVATE_COST, &eset);
	dm_scope cost_scope(pduel->game_field->core.dm_cost_check);
	for(const auto& peff : eset) {
		pduel->lua->add_param<LuaParam::EFFECT>(peff);
		pduel->lua->add_param<LuaParam::EFFECT>(this);
		pduel->lua->add_param<LuaParam::PLAYER>(playerid);
		if(!pduel->lua->check_condition(peff->target, 3))
			continue;
		pduel->lua->add_param<LuaParam::EFFECT>(peff);
		pduel->lua->add_param<LuaParam::EFFECT>(this);
		pduel->lua->add_param<LuaParam::PLAYER>(playerid);
		if(!pduel->lua->check_condition(peff->cost, 3))
			return FALSE;
	}
	return TRUE;
}
// The opponents that can be "your opponent" for this activation, as a mask of seats. `touched`
// tells how the checks use the opponent (see seat_view), 0 if they don't.
bool effect::is_procedure_for_opponent() const {
	return pduel->game_field->table.multi && is_flag(EFFECT_FLAG_SPSUM_PARAM) && o_range;
}
uint32_t effect::activation_opponents(uint8_t playerid, const tevent& e, int32_t neglect_cond, int32_t neglect_cost, int32_t neglect_target, uint8_t& touched) {
	const auto* game_field = pduel->game_field;
	const auto rule = pduel->lua->seat_rule(operation);
	const auto all = rule == seat_rule::EVERYONE ? game_field->others_mask(playerid) : game_field->opponents_mask(playerid);
	uint32_t res = 0;
	const bool known = !neglect_cond && e.met_effect == this && e.met_player == playerid;
	touched = known ? e.met_touched : 0;
	const bool checks_condition = !known && !neglect_cond && condition;
	if(known)
		neglect_cond = TRUE;
	pduel->game_field->save_lp_cost();
	effect* oreason = pduel->game_field->core.reason_effect;
	const uint8_t op = pduel->game_field->core.reason_player;
	pduel->game_field->core.reason_effect = this;
	pduel->game_field->core.reason_player = playerid;
	// what every player does has to be possible for all the opponents that the condition is about, not for
	// the others ("when an opponent's monster effect is activated" is about one of them)
	const auto about = known || neglect_cond || rule != seat_rule::EVERYONE ? 0 : condition_opponents(this, playerid, e);
	for(auto seat : game_field->seats()) {
		if(!(all >> seat & 1))
			continue;
		if(about && !(about >> seat & 1))
			continue;
		if(game_field->is_seat(bound_opponent) && bound_opponent != playerid && seat != bound_opponent)
			continue;
		if(known && !(e.met_opponents >> seat & 1))
			continue;
		if(is_activate_ready_for(this, playerid, e, neglect_cond, neglect_cost, neglect_target, seat, touched))
			res |= 1u << seat;
		else if(touched && rule == seat_rule::EVERYONE) {
			res = 0;
			break;
		}
		if(!touched) {
			if(res)
				res = all;
			break;
		}
	}
	pduel->game_field->core.reason_effect = oreason;
	pduel->game_field->core.reason_player = op;
	pduel->game_field->restore_lp_cost();
	if(const auto seat = !checks_condition || rule == seat_rule::EVERYONE || (res & (res - 1)) == 0 ? PLAYER_NONE : opponent_in_condition(playerid, e);
	   seat != PLAYER_NONE && (res >> seat & 1)) {
		res = 1u << seat;
		touched |= seat_view::SOFT;
	}
	// "when this card declares an attack: ... your opponent controls" is about the opponent it battles
	if(const auto seat = game_field->battled_opponent(playerid, e); touched && seat != PLAYER_NONE && rule != seat_rule::ANYONE && rule != seat_rule::EVERYONE)
		res &= 1u << seat;
	// about a column: only the player in front
	if(rule == seat_rule::FACING && touched)
		res &= 1u << game_field->facing_seat(playerid);
	if(const auto* phandler = get_handler(); rule == seat_rule::BATTLED && phandler) {
		uint32_t battled = phandler->battled_seats & all;
		if(!battled) {
			// an Equip Card of the monster that battled
			tevent battle{};
			battle.event_code = EVENT_BATTLED;
			if(const auto seat = game_field->battled_opponent(playerid, battle); seat != PLAYER_NONE)
				battled = 1u << seat;
		}
		if(battled) {
			res &= battled;
			touched |= seat_view::HARD;
		}
	}
	return res;
}
// "Destroyed by an opponent's card", "each time your opponent takes damage", written as "it wasn't me": the
// condition holds whoever "my opponent" is, but not if the player had done it. The opponent is who did it.
uint8_t effect::opponent_in_condition(uint8_t playerid, const tevent& e) {
	const auto* game_field = pduel->game_field;
	// the condition runs again: the label stays as it was
	const auto old_label = label;
	uint8_t res = PLAYER_NONE;
	auto fails_for_me = [&](uint8_t seat, const tevent& now) {
		uint8_t touched = 0;
		return !is_activate_ready_for(this, playerid, now, FALSE, TRUE, TRUE, seat, touched);
	};
	if(const auto seat = e.event_player; seat != playerid && game_field->is_playing(seat)) {
		tevent now = e;
		now.event_player = playerid;
		if(fails_for_me(seat, now))
			res = seat;
	}
	if(const auto seat = e.reason_player; res == PLAYER_NONE && seat != playerid && game_field->is_playing(seat)) {
		tevent now = e;
		now.reason_player = playerid;
		// scripts also ask the card who did it
		card_vector changed;
		if(e.event_cards) {
			for(auto& pcard : e.event_cards->container) {
				if(pcard->current.reason_player == seat) {
					pcard->current.reason_player = playerid;
					changed.push_back(pcard);
				}
			}
		}
		if(fails_for_me(seat, now))
			res = seat;
		for(auto& pcard : changed)
			pcard->current.reason_player = seat;
	}
	label = old_label;
	return res;
}
// Whether the checks pass without ever naming "your opponent", when no player is that opponent.
bool effect::is_about_nobody(uint8_t playerid, const tevent& e) {
	if(e.met_effect == this && e.met_player == playerid && (e.met_touched & seat_view::HARD))
		return false;
	auto* game_field = pduel->game_field;
	uint8_t touched = 0;
	game_field->save_lp_cost();
	effect* oreason = game_field->core.reason_effect;
	const uint8_t op = game_field->core.reason_player;
	game_field->core.reason_effect = this;
	game_field->core.reason_player = playerid;
	const bool ready = is_activate_ready_for(this, playerid, e, FALSE, FALSE, FALSE, seat_view::LAZY, touched);
	game_field->core.reason_effect = oreason;
	game_field->core.reason_player = op;
	game_field->restore_lp_cost();
	return ready && !(touched & seat_view::HARD);
}
// opponents for whom the condition is met
uint32_t effect::condition_opponents(effect* reason_effect, uint8_t playerid, const tevent& e) {
	uint32_t res = 0;
	if(!condition)
		return res;
	for(auto seat : pduel->game_field->seats()) {
		uint8_t touched = 0;
		if(pduel->game_field->are_opponents(playerid, seat) && is_activate_ready_for(reason_effect, playerid, e, FALSE, TRUE, TRUE, seat, touched))
			res |= 1u << seat;
	}
	return res;
}
// check functions: condition, cost(chk=0), target(chk=0)
int32_t effect::is_activate_ready(effect* reason_effect, uint8_t playerid, const tevent& e, int32_t neglect_cond, int32_t neglect_cost, int32_t neglect_target) {
	uint8_t touched = 0;
	const auto* game_field = pduel->game_field;
	if(!game_field->table.multi)
		return is_activate_ready_for(reason_effect, playerid, e, neglect_cond, neglect_cost, neglect_target, PLAYER_NONE, touched);
	// what every player does needs every opponent to be able to do it, the rest needs one
	const auto rule = pduel->lua->seat_rule(operation);
	const bool everyone = rule == seat_rule::EVERYONE;
	// about a column: it needs the player in front
	const auto front = rule == seat_rule::FACING ? game_field->facing_seat(playerid) : playerid;
	// the condition of a trigger is not checked again, but it still tells which opponents it is about
	const bool known = e.met_effect == this && e.met_player == playerid;
	// (for what every player does, the opponents that the condition is not about don't have to meet it)
	const auto about = !neglect_cond && !everyone ? 0 : neglect_cond && known ? e.met_opponents : condition_opponents(reason_effect, playerid, e);
	for(auto seat : game_field->seats()) {
		if(seat == playerid || (!everyone && !game_field->are_opponents(playerid, seat)))
			continue;
		if(about && !(about >> seat & 1))
			continue;
		if(game_field->is_seat(bound_opponent) && bound_opponent != playerid && seat != bound_opponent)
			continue;
		const bool ready = is_activate_ready_for(reason_effect, playerid, e, neglect_cond, neglect_cost, neglect_target, seat, touched);
		if(!touched)
			return ready;
		if(front != playerid) {
			if(seat == front)
				return ready;
			continue;
		}
		if(ready != everyone)
			return ready;
	}
	return everyone;
}
int32_t effect::is_activate_ready_for(effect* reason_effect, uint8_t playerid, const tevent& e, int32_t neglect_cond, int32_t neglect_cost, int32_t neglect_target, uint8_t opponent, uint8_t& touched) {
	auto check = [&](int32_t function, uint32_t count) {
		pduel->lua->bind_opponent = opponent;
		const auto res = pduel->lua->check_condition(function, count);
		touched |= pduel->lua->last_touched;
		return res;
	};
	if(!is_in_range_of_symbolic_mzone(reason_effect->get_handler())) {
		return FALSE;
	}
	if(!neglect_cond && condition) {
		pduel->lua->add_param<LuaParam::EFFECT>(reason_effect);
		pduel->lua->add_param<LuaParam::PLAYER>(playerid);
		pduel->lua->add_param<LuaParam::GROUP>(e.event_cards);
		pduel->lua->add_param<LuaParam::PLAYER>(e.event_player);
		pduel->lua->add_param<LuaParam::INT>(e.event_value);
		pduel->lua->add_param<LuaParam::EFFECT>(e.reason_effect);
		pduel->lua->add_param<LuaParam::INT>(e.reason);
		pduel->lua->add_param<LuaParam::PLAYER>(e.reason_player);
		if(!check(condition, 8)) {
			return FALSE;
		}
	}
	if(!neglect_cost && cost && !(type & EFFECT_TYPE_CONTINUOUS)) {
		pduel->lua->add_param<LuaParam::EFFECT>(reason_effect);
		pduel->lua->add_param<LuaParam::PLAYER>(playerid);
		pduel->lua->add_param<LuaParam::GROUP>(e.event_cards);
		pduel->lua->add_param<LuaParam::PLAYER>(e.event_player);
		pduel->lua->add_param<LuaParam::INT>(e.event_value);
		pduel->lua->add_param<LuaParam::EFFECT>(e.reason_effect);
		pduel->lua->add_param<LuaParam::INT>(e.reason);
		pduel->lua->add_param<LuaParam::PLAYER>(e.reason_player);
		pduel->lua->add_param<LuaParam::INT>(0);
		// a payable cost doesn't make the effect about an opponent, unless the opponent is declared for it
		const auto before = touched;
		if(!check(cost, 9)) {
			return FALSE;
		}
		if(pduel->lua->seat_rule(operation) != seat_rule::ON_ACTIVATION)
			touched = before;
	}
	if(!neglect_target && target) {
		pduel->lua->add_param<LuaParam::EFFECT>(reason_effect);
		pduel->lua->add_param<LuaParam::PLAYER>(playerid);
		pduel->lua->add_param<LuaParam::GROUP>(e.event_cards);
		pduel->lua->add_param<LuaParam::PLAYER>(e.event_player);
		pduel->lua->add_param<LuaParam::INT>(e.event_value);
		pduel->lua->add_param<LuaParam::EFFECT>(e.reason_effect);
		pduel->lua->add_param<LuaParam::INT>(e.reason);
		pduel->lua->add_param<LuaParam::PLAYER>(e.reason_player);
		pduel->lua->add_param<LuaParam::INT>(0);
		if(!check(target, 9)) {
			return FALSE;
		}
	}
	return TRUE;
}
int32_t effect::is_activate_ready(uint8_t playerid, const tevent& e, int32_t neglect_cond, int32_t neglect_cost, int32_t neglect_target) {
	return is_activate_ready(this, playerid, e, neglect_cond, neglect_cost, neglect_target);
}
void effect::remember_condition(tevent& e) const {
	if(!pduel->game_field->table.multi || !condition || !met_opponents)
		return;
	e.met_effect = this;
	e.met_player = met_player;
	e.met_touched = met_touched;
	e.met_opponents = met_opponents;
}
// check functions: condition
int32_t effect::is_condition_check(uint8_t playerid, const tevent& e) {
	card* phandler = get_handler();
	if(!(type & EFFECT_TYPE_ACTIVATE) && (phandler->current.location & (LOCATION_ONFIELD | LOCATION_REMOVED)) && !phandler->is_position(POS_FACEUP))
		return FALSE;
	if(!is_in_range_of_symbolic_mzone(phandler))
		return FALSE;
	if(!condition)
		return TRUE;
	effect* oreason = pduel->game_field->core.reason_effect;
	uint8_t op = pduel->game_field->core.reason_player;
	pduel->game_field->core.reason_effect = this;
	pduel->game_field->core.reason_player = playerid;
	pduel->game_field->save_lp_cost();
	if(pduel->game_field->table.multi) {
		uint8_t touched = 0;
		tevent now = e;
		now.met_effect = nullptr;
		met_opponents = activation_opponents(playerid, now, FALSE, TRUE, TRUE, touched);
		met_touched = touched;
		met_player = playerid;
		const bool res = met_opponents != 0;
		pduel->game_field->restore_lp_cost();
		pduel->game_field->core.reason_effect = oreason;
		pduel->game_field->core.reason_player = op;
		return res;
	}
	pduel->lua->add_param<LuaParam::EFFECT>(this);
	pduel->lua->add_param<LuaParam::PLAYER>(playerid);
	pduel->lua->add_param<LuaParam::GROUP>(e.event_cards );
	pduel->lua->add_param<LuaParam::PLAYER>(e.event_player);
	pduel->lua->add_param<LuaParam::INT>(e.event_value);
	pduel->lua->add_param<LuaParam::EFFECT>(e.reason_effect );
	pduel->lua->add_param<LuaParam::INT>(e.reason);
	pduel->lua->add_param<LuaParam::PLAYER>(e.reason_player);
	if(!pduel->lua->check_condition(condition, 8)) {
		pduel->game_field->restore_lp_cost();
		pduel->game_field->core.reason_effect = oreason;
		pduel->game_field->core.reason_player = op;
		return FALSE;
	}
	pduel->game_field->restore_lp_cost();
	pduel->game_field->core.reason_effect = oreason;
	pduel->game_field->core.reason_player = op;
	return TRUE;
}
int32_t effect::is_activate_check(uint8_t playerid, const tevent& e, int32_t neglect_cond, int32_t neglect_cost, int32_t neglect_target) {
	pduel->game_field->save_lp_cost();
	effect* oreason = pduel->game_field->core.reason_effect;
	uint8_t op = pduel->game_field->core.reason_player;
	pduel->game_field->core.reason_effect = this;
	pduel->game_field->core.reason_player = playerid;
	int32_t result = is_activate_ready(playerid, e, neglect_cond, neglect_cost, neglect_target);
	pduel->game_field->core.reason_effect = oreason;
	pduel->game_field->core.reason_player = op;
	pduel->game_field->restore_lp_cost();
	return result;
}
// multiplayer: whether the opponent's side of the range includes this player
bool effect::is_opponent_in_range(uint8_t playerid) const {
	return s_range != 0 || bound_opponent == PLAYER_NONE || bound_opponent == playerid;
}
int32_t effect::is_target(card* pcard) {
	if(type & EFFECT_TYPE_ACTIONS)
		return FALSE;
	if(type & (EFFECT_TYPE_SINGLE | EFFECT_TYPE_EQUIP | EFFECT_TYPE_XMATERIAL) && !(type & EFFECT_TYPE_FIELD))
		return TRUE;
	if((type & EFFECT_TYPE_TARGET) && !(type & EFFECT_TYPE_FIELD)) {
		return is_fit_target_function(pcard);
	}
	if(pcard && !is_flag(EFFECT_FLAG_SET_AVAILABLE) && (pcard->current.location & LOCATION_ONFIELD)
			&& !pcard->is_position(POS_FACEUP))
		return FALSE;
	if(pcard && pcard->in_dmz) {
		// Domain: a Deck Master in the Deck Master Zone is not affected by other cards, except by
		// the effects that change how it is Normal Summoned/Set, applied as if it were in the hand
		switch(code) {
		case EFFECT_SUMMON_PROC:
		case EFFECT_SET_PROC:
		case EFFECT_LIMIT_SUMMON_PROC:
		case EFFECT_LIMIT_SET_PROC:
		case EFFECT_DECREASE_TRIBUTE:
		case EFFECT_DECREASE_TRIBUTE_SET:
		case EFFECT_EXTRA_SUMMON_COUNT:
		case EFFECT_EXTRA_SET_COUNT:
			break;
		default:
			return FALSE;
		}
		if(!is_flag(EFFECT_FLAG_IGNORE_RANGE)) {
			if(is_flag(EFFECT_FLAG_SPSUM_PARAM))
				return FALSE;
			const auto vloc = pcard->dmz_virtual_location();
			uint16_t trange;
			if(is_flag(EFFECT_FLAG_ABSOLUTE_TARGET))
				trange = static_cast<uint16_t>(pduel->game_field->range_of(absolute_seat, pcard->current.controler, s_range, o_range));
			else
				trange = static_cast<uint16_t>(pduel->game_field->range_of(get_handler_player(), pcard->current.controler, s_range, o_range));
			if(!(trange & vloc))
				return FALSE;
		}
		return is_fit_target_function(pcard);
	}
	if(!is_flag(EFFECT_FLAG_IGNORE_RANGE)) {
		if(pcard->get_status(STATUS_SUMMONING | STATUS_SUMMON_DISABLED | STATUS_ACTIVATE_DISABLED | STATUS_SPSUMMON_STEP))
			return FALSE;
		if(is_flag(EFFECT_FLAG_SPSUM_PARAM))
			return FALSE;
		if(is_flag(EFFECT_FLAG_ABSOLUTE_TARGET)) {
			if(pcard->current.controler == absolute_seat) {
				if(!pcard->current.is_location(s_range))
					return FALSE;
			} else {
				if(!pcard->current.is_location(pduel->game_field->range_of(absolute_seat, pcard->current.controler, s_range, o_range))
				   || !is_opponent_in_range(pcard->current.controler))
					return FALSE;
			}
		} else {
			if(pcard->current.controler == get_handler_player()) {
				if(!pcard->current.is_location(s_range))
					return FALSE;
			} else {
				if(!pcard->current.is_location(pduel->game_field->range_of(get_handler_player(), pcard->current.controler, s_range, o_range))
				   || !is_opponent_in_range(pcard->current.controler))
					return FALSE;
			}
		}
	}
	return is_fit_target_function(pcard);
}
int32_t effect::is_fit_target_function(card* pcard) {
	if(target) {
		pduel->lua->add_param<LuaParam::EFFECT>(this);
		pduel->lua->add_param<LuaParam::CARD>(pcard);
		if (!pduel->lua->check_condition(target, 2)) {
			return FALSE;
		}
	}
	return TRUE;
}
int32_t effect::is_target_player(uint8_t playerid) {
	if(!is_flag(EFFECT_FLAG_PLAYER_TARGET))
		return FALSE;
	uint8_t self = get_handler_player();
	if(is_flag(EFFECT_FLAG_ABSOLUTE_TARGET)) {
		if(s_range && playerid == absolute_seat)
			return TRUE;
		if(playerid != absolute_seat && pduel->game_field->range_of(absolute_seat, playerid, s_range, o_range) && is_opponent_in_range(playerid))
			return TRUE;
	} else {
		if(s_range && self == playerid)
			return TRUE;
		if(self != playerid && pduel->game_field->range_of(self, playerid, s_range, o_range) && is_opponent_in_range(playerid))
			return TRUE;
	}
	return FALSE;
}
int32_t effect::is_player_effect_target(card* pcard) {
	if(target) {
		pduel->lua->add_param<LuaParam::EFFECT>(this);
		pduel->lua->add_param<LuaParam::CARD>(pcard);
		if(!pduel->lua->check_condition(target, 2)) {
			return FALSE;
		}
	}
	return TRUE;
}
int32_t effect::is_immuned(card* pcard) {
	// an effect that isn't on a card yet has no player
	const uint8_t player = is_flag(EFFECT_FLAG_FIELD_ONLY) || get_handler() ? get_handler_player() : PLAYER_NONE;
	for (const auto& peffect : pcard->immune_effect) {
		if(peffect->is_available(player) && peffect->value) {
			pduel->lua->add_param<LuaParam::EFFECT>(this);
			pduel->lua->add_param<LuaParam::CARD>(pcard);
			if(peffect->check_value_condition(2))
				return TRUE;
		}
	}
	return FALSE;
}
int32_t effect::is_chainable(uint8_t tp) {
	if(!(type & EFFECT_TYPE_ACTIONS))
		return FALSE;
	int32_t sp = get_speed();
	// Curse of Field is the exception
	if((type & EFFECT_TYPE_ACTIVATE) && (sp <= 1) && !is_flag(EFFECT_FLAG2_COF))
		return FALSE;
	if(pduel->game_field->core.current_chain.size()) {
		if(!is_flag(EFFECT_FLAG_FIELD_ONLY) && (type & EFFECT_TYPE_TRIGGER_O)
				&& (get_handler()->current.location == LOCATION_HAND)) {
			if(pduel->game_field->core.current_chain.back().triggering_effect->get_speed() > 2)
				return FALSE;
		} else if(sp < pduel->game_field->core.current_chain.back().triggering_effect->get_speed())
			return FALSE;
	}
	for(const auto& ch_lim : pduel->game_field->core.chain_limit) {
		pduel->lua->add_param<LuaParam::EFFECT>(this);
		pduel->lua->add_param<LuaParam::PLAYER>(ch_lim.player);
		pduel->lua->add_param<LuaParam::PLAYER>(tp);
		if(!pduel->lua->check_condition(ch_lim.function, 3))
			return FALSE;
	}
	for(const auto& ch_lim_p : pduel->game_field->core.chain_limit_p) {
		pduel->lua->add_param<LuaParam::EFFECT>(this);
		pduel->lua->add_param<LuaParam::PLAYER>(ch_lim_p.player);
		pduel->lua->add_param<LuaParam::PLAYER>(tp);
		if(!pduel->lua->check_condition(ch_lim_p.function, 3))
			return FALSE;
	}
	return TRUE;
}
//return: this can be reset by reset_level or not
//RESET_DISABLE is valid only when owner == handler
int32_t effect::reset(uint32_t reset_level, uint32_t reset_type) {
	switch (reset_type) {
	case RESET_EVENT: {
		if(!(reset_flag & RESET_EVENT))
			return FALSE;
		if(owner != handler)
			reset_level &= ~RESET_DISABLE;
		if(reset_level & 0xffff0000 & reset_flag)
			return TRUE;
		return FALSE;
	}
	case RESET_CARD: {
		return owner && (owner->data.code == reset_level);
	}
	case RESET_PHASE: {
		if(!(reset_flag & RESET_PHASE))
			return FALSE;
		uint8_t pid = get_handler_player();
		uint8_t tp = pduel->game_field->infos.turn_player;
		if((((reset_flag & RESET_SELF_TURN) && pid == tp) || ((reset_flag & RESET_OPPO_TURN) && pduel->game_field->are_opponents(pid, tp) && (bound_opponent == PLAYER_NONE || bound_opponent == pid || bound_opponent == tp))) 
				&& (reset_level & 0x3ff & reset_flag))
			--reset_count;
		if(reset_count == 0)
			return TRUE;
		return FALSE;
	}
	case RESET_CODE: {
		return (code == reset_level) && (type & EFFECT_TYPE_SINGLE) && !(type & EFFECT_TYPE_ACTIONS);
	}
	case RESET_COPY: {
		return copy_id == reset_level;
	}
	}
	return FALSE;
}
void effect::dec_count(uint32_t playerid) {
	if(!is_flag(EFFECT_FLAG_COUNT_LIMIT))
		return;
	if(count_limit == 0)
		return;
	if((count_code == 0 && count_flag == 0) || is_flag(EFFECT_FLAG_NO_TURN_RESET))
		count_limit -= 1;
	if(count_code || count_flag) {
		if(count_flag & EFFECT_COUNT_CODE_SINGLE)
			pduel->game_field->add_effect_code(get_handler()->fieldid, count_flag, count_hopt_index, PLAYER_NONE);
		else
			pduel->game_field->add_effect_code(count_code, count_flag, count_hopt_index, playerid);
	}
}
void effect::inc_count(uint32_t playerid) {
	if(!is_flag(EFFECT_FLAG_COUNT_LIMIT))
		return;
	if(count_limit == 0)
		return;
	if(((count_code == 0 && count_flag == 0) || is_flag(EFFECT_FLAG_NO_TURN_RESET)) && count_limit != count_limit_max)
		count_limit += 1;
	if(count_code || count_flag) {
		if(count_flag & EFFECT_COUNT_CODE_SINGLE)
			pduel->game_field->dec_effect_code(get_handler()->fieldid, count_flag, count_hopt_index, PLAYER_NONE);
		else
			pduel->game_field->dec_effect_code(count_code, count_flag, count_hopt_index, playerid);
	}
}
void effect::recharge() {
	if(is_flag(EFFECT_FLAG_COUNT_LIMIT)) {
		count_limit = count_limit_max;
	}
}
uint8_t effect::get_client_mode() const {
	if(is_flag(EFFECT_FLAG_FIELD_ONLY))
		return EFFECT_CLIENT_MODE_RESOLVE;
	else if(!(type & EFFECT_TYPE_ACTIONS))
		return EFFECT_CLIENT_MODE_RESET;
	else
		return EFFECT_CLIENT_MODE_NORMAL;
}
// value of EFFECT_SET_CONTROL: the player who takes control
uint8_t effect::get_control_value(card* pcard) {
	const auto res = get_value(pcard);
	if(!pduel->game_field->table.multi || !is_flag(EFFECT_FLAG_FUNC_VALUE))
		return static_cast<uint8_t>(res);
	const auto prev = pduel->lua->view;
	pduel->lua->view = {};
	pduel->lua->view.self = get_handler_player();
	pduel->lua->view.opponent = pduel->game_field->opponent_of(get_handler_player(), this);
	const auto player = scriptlib::decode_player(pduel, res);
	pduel->lua->view = prev;
	return player;
}
lua_Integer effect::get_value(uint32_t extraargs) {
	if(is_flag(EFFECT_FLAG_FUNC_VALUE)) {
		pduel->lua->add_param<LuaParam::EFFECT>(this, true);
		lua_Integer res = pduel->lua->get_function_value(value, 1 + extraargs);
		return res;
	} else {
		pduel->lua->params.clear();
		return static_cast<lua_Integer>(value);
	}
}
lua_Integer effect::get_value(card* pcard, uint32_t extraargs) {
	if(is_flag(EFFECT_FLAG_FUNC_VALUE)) {
		pduel->lua->add_param<LuaParam::CARD>(pcard, true);
		pduel->lua->add_param<LuaParam::EFFECT>(this, true);
		lua_Integer res = pduel->lua->get_function_value(value, 2 + extraargs);
		return res;
	} else {
		pduel->lua->params.clear();
		return static_cast<lua_Integer>(value);
	}
}
lua_Integer effect::get_value(effect* peffect, uint32_t extraargs) {
	if(is_flag(EFFECT_FLAG_FUNC_VALUE)) {
		pduel->lua->add_param<LuaParam::EFFECT>(peffect, true);
		pduel->lua->add_param<LuaParam::EFFECT>(this, true);
		lua_Integer res = pduel->lua->get_function_value(value, 2 + extraargs);
		return res;
	} else {
		pduel->lua->params.clear();
		return static_cast<lua_Integer>(value);
	}
}
void effect::get_value(uint32_t extraargs, std::vector<lua_Integer>& result) {
	if(is_flag(EFFECT_FLAG_FUNC_VALUE)) {
		pduel->lua->add_param<LuaParam::EFFECT>(this, true);
		pduel->lua->get_function_value(value, 1 + extraargs, result);
	} else {
		pduel->lua->params.clear();
		result.push_back(static_cast<lua_Integer>(value));
	}
}
void effect::get_value(card* pcard, uint32_t extraargs, std::vector<lua_Integer>& result) {
	if(is_flag(EFFECT_FLAG_FUNC_VALUE)) {
		pduel->lua->add_param<LuaParam::CARD>(pcard, true);
		pduel->lua->add_param<LuaParam::EFFECT>(this, true);
		pduel->lua->get_function_value(value, 2 + extraargs, result);
	} else {
		pduel->lua->params.clear();
		result.push_back(static_cast<lua_Integer>(value));
	}
}
void effect::get_value(effect* peffect, uint32_t extraargs, std::vector<lua_Integer>& result) {
	if(is_flag(EFFECT_FLAG_FUNC_VALUE)) {
		pduel->lua->add_param<LuaParam::EFFECT>(peffect, true);
		pduel->lua->add_param<LuaParam::EFFECT>(this, true);
		pduel->lua->get_function_value(value, 2 + extraargs, result);
	} else {
		pduel->lua->params.clear();
		result.push_back(static_cast<lua_Integer>(value));
	}
}
int32_t effect::check_value_condition(uint32_t extraargs) {
	if(is_flag(EFFECT_FLAG_FUNC_VALUE)) {
		pduel->lua->add_param<LuaParam::EFFECT>(this, true);
		int32_t res = pduel->lua->check_condition(value, 1 + extraargs);
		return res;
	} else {
		pduel->lua->params.clear();
		return (int32_t)value;
	}
}
void* effect::get_label_object() {
	return pduel->lua->get_ref_object(label_object);
}
int32_t effect::get_speed() {
	if(!(type & EFFECT_TYPE_ACTIONS))
		return 0;
	if(type & (EFFECT_TYPE_TRIGGER_O | EFFECT_TYPE_TRIGGER_F | EFFECT_TYPE_IGNITION))
		return 1;
	else if(type & (EFFECT_TYPE_QUICK_O | EFFECT_TYPE_QUICK_F))
		return 2;
	else if(type & EFFECT_TYPE_ACTIVATE) {
		if(handler->data.type & TYPE_MONSTER)
			return 0;
		else if(handler->data.type & TYPE_SPELL) {
			if((handler->data.type & TYPE_QUICKPLAY) || handler->is_affected_by_effect(EFFECT_BECOME_QUICK))
				return 2;
			return 1;
		} else {
			if (handler->data.type & TYPE_COUNTER)
				return 3;
			return 2;
		}
	}
	return 0;
}
effect* effect::clone(int32_t majestic) {
	effect* ceffect = pduel->new_effect();
	int32_t ref = ceffect->ref_handle;
	const auto serial_ = ceffect->serial;
	*ceffect = *this;
	ceffect->ref_handle = ref;
	ceffect->serial = serial_;
	ceffect->handler = nullptr;
	if(condition)
		ceffect->condition = pduel->lua->clone_lua_ref(condition);
	if(cost)
		ceffect->cost = pduel->lua->clone_lua_ref(cost);
	if(target)
		ceffect->target = pduel->lua->clone_lua_ref(target);
	if(operation)
		ceffect->operation = pduel->lua->clone_lua_ref(operation);
	if(label_object)
		ceffect->label_object = pduel->lua->clone_lua_ref(label_object);
	if(value && is_flag(EFFECT_FLAG_FUNC_VALUE))
		ceffect->value = pduel->lua->clone_lua_ref(value);
	if(majestic && is_flag(EFFECT_FLAG2_MAJESTIC_MUST_COPY)) {
		if(value && !is_flag(EFFECT_FLAG_FUNC_VALUE))
			ceffect->value = value;
		ceffect->label = label;
		if(label_object)
			ceffect->label_object = label_object;
		if(s_range)
			ceffect->s_range = s_range;
		if(o_range)
			ceffect->o_range = o_range;
		if(flag[0])
			ceffect->flag[0] = flag[0];
		if(hint_timing[0])
			ceffect->hint_timing[0] = hint_timing[0];
		if(hint_timing[1])
			ceffect->hint_timing[1] = hint_timing[1];
		if(code)
			ceffect->code = code;
		if(type)
			ceffect->type = type;
	}
	return ceffect;
}
card* effect::get_real_handler() const {
	if(active_handler)
		return active_handler;
	if(type & EFFECT_TYPE_XMATERIAL)
		return handler->overlay_target ? handler->overlay_target : handler->pre_overlay_target;
	return nullptr;
}
card* effect::get_owner() const {
	if(auto real_handler = get_real_handler(); real_handler)
		return real_handler;
	return owner;
}
uint8_t effect::get_owner_player() {
	if(effect_owner != PLAYER_NONE)
		return effect_owner;
	return get_owner()->current.controler;
}
card* effect::get_handler() const {
	if(auto real_handler = get_real_handler(); real_handler)
		return real_handler;
	return handler;
}
uint8_t effect::get_handler_player() {
	if(is_flag(EFFECT_FLAG_FIELD_ONLY))
		return effect_owner;
	return get_handler()->current.controler;
}
int32_t effect::in_range(card* pcard) {
	if(type & EFFECT_TYPE_XMATERIAL)
		return handler->overlay_target ? TRUE : FALSE;
	auto real_range = range;
	if((range & (LOCATION_MMZONE | LOCATION_EMZONE))) {
		real_range &= ~(LOCATION_MMZONE | LOCATION_EMZONE);
		real_range |= LOCATION_MZONE;
	}
	if(pcard->in_dmz) {
		// Domain: in the Deck Master Zone only its own summon procedures and, for a Main Deck
		// Pendulum Monster, its Pendulum Scale activation are active, as if it were in the
		// hand or in the Extra Deck
		const auto vloc = pcard->dmz_virtual_location();
		if(!(real_range & vloc))
			return FALSE;
		if((type & EFFECT_TYPE_FIELD) && !(type & EFFECT_TYPE_ACTIONS) && code == EFFECT_SPSUMMON_PROC)
			return TRUE;
		if((type & EFFECT_TYPE_ACTIVATE) && (pcard->data.type & TYPE_PENDULUM) && vloc == LOCATION_HAND)
			return TRUE;
		return FALSE;
	}
	return pcard->current.is_location(real_range);
}
int32_t effect::is_in_range_of_symbolic_mzone(card* pcard) {
	if(!(range & (LOCATION_MMZONE | LOCATION_EMZONE)))
		return TRUE;
	return !pcard->current.is_location(LOCATION_MZONE) || pcard->current.is_location(range);
}
int32_t effect::in_range(const chain& ch) {
	if(type & EFFECT_TYPE_XMATERIAL)
		return handler->overlay_target ? TRUE : FALSE;
	return range & ch.triggering_location;
}
void effect::set_activate_location() {
	card* phandler = get_handler();
	active_location = phandler->current.location;
	active_sequence = phandler->current.sequence;
}
void effect::set_active_type() {
	card* phandler = get_handler();
	active_type = phandler->get_type();
	if(active_type & TYPE_TRAPMONSTER)
		active_type &= ~TYPE_TRAP;
}
uint32_t effect::get_active_type() {
	if(type & 0x7f0) {
		if(active_type)
			return active_type;
		else if((type & EFFECT_TYPE_ACTIVATE) && (get_handler()->data.type & TYPE_PENDULUM))
			return TYPE_PENDULUM + TYPE_SPELL;
		else
			return get_handler()->get_type();
	} else
		return owner->get_type();
}

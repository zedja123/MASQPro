/*
 * Copyright (c) 2026, MASQPro contributors
 *
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
#include "duel.h"
#include "effect.h"
#include "field.h"
#include "interpreter.h"
#include "scriptlib.h"

#define LUA_MODULE Seat
#include "function_array_helper.h"

// Multiplayer duels: translation of the player numbers used by scripts (see seat_view) and the
// functions that seats.lua needs to spread a call over several opponents or to ask for one.
// Seats and view states are handed to seats.lua as they are, without translation.

uint8_t scriptlib::decode_player(duel* pduel, lua_Integer value) {
	auto& view = pduel->lua->view;
	const auto* field = pduel->game_field;
	if(!field || !field->table.multi || view.self == seat_view::RAW)
		return static_cast<uint8_t>(value);
	if(value == 0)
		return view.self;
	if(value == 1) {
		view.touched |= seat_view::HARD;
		if(view.bound())
			return view.opponent;
		// against a boss there is only one
		if(field->table.team && view.self != seat_table::BOSS)
			return seat_table::BOSS;
		// seats.lua resolves these cases before the function is called
		lua_Debug ar{};
		const char* name = "?";
		if(lua_getstack(pduel->lua->current_state, 0, &ar) && lua_getinfo(pduel->lua->current_state, "n", &ar) && ar.name)
			name = ar.name;
		char buffer[128];
		pduel->handle_message(interpreter::format_to(buffer, "Seat: %s was called for \"your opponent\" with no opponent chosen", name), OCG_LOG_TYPE_ERROR);
		return field->next_opponent(view.self);
	}
	if(value >= seat_view::SEAT_NUMBER_BASE && field->is_seat(static_cast<uint32_t>(value - seat_view::SEAT_NUMBER_BASE)))
		return static_cast<uint8_t>(value - seat_view::SEAT_NUMBER_BASE);
	if(value < 0)	// 1 - number of another opponent
		return view.self;
	return static_cast<uint8_t>(value);
}
lua_Integer scriptlib::encode_player(duel* pduel, uint32_t seat) {
	auto& view = pduel->lua->view;
	const auto* field = pduel->game_field;
	if(!field || !field->table.multi || view.self == seat_view::RAW || !field->is_seat(seat))
		return seat;
	if(seat == view.self)
		return 0;
	view.touched |= seat_view::SOFT;
	if(seat == view.opponent)
		return 1;
	return seat_view::SEAT_NUMBER_BASE + static_cast<lua_Integer>(seat);
}

lua_Integer scriptlib::show_player_value(duel* pduel, lua_Integer value) {
	const auto player = encode_player(pduel, static_cast<uint32_t>(value) & seat_view::PLAYER_SEAT);
	if(static_cast<uint32_t>(value) & seat_view::PLAYER_MASK)
		return player == 0 ? 1 : 2;
	return player;
}
lua_Integer scriptlib::player_value(duel* pduel, lua_Integer value) {
	const auto& view = pduel->lua->view;
	if(!pduel->game_field->table.multi || value < 0 || value >= seat_view::SEAT_NUMBER_BASE + SEAT_SLOTS)
		return value;
	if(value == 1 && pduel->lua->has_card_rule("masks"))
		return seat_view::PLAYER_VALUE + seat_view::PLAYER_MASK + static_cast<lua_Integer>(view.self);
	if(!pduel->lua->has_card_rule("players"))
		return value;
	if(value == 0)
		return seat_view::PLAYER_VALUE + static_cast<lua_Integer>(view.self);
	if(value == 1)
		return view.bound() && view.opponent < SEAT_SLOTS ? seat_view::PLAYER_VALUE + static_cast<lua_Integer>(view.opponent) : value;
	const auto seat = value - seat_view::SEAT_NUMBER_BASE;
	if(seat >= 0 && pduel->game_field->is_seat(static_cast<uint32_t>(seat)))
		return seat_view::PLAYER_VALUE + seat;
	return value;
}

namespace {
namespace LUA_NAMESPACE {

using namespace scriptlib;

int32_t push_seats(lua_State* L, const field* game_field, uint8_t first, bool include_first, bool include_allies) {
	lua_createtable(L, 4, 0);
	int32_t n = 0;
	uint8_t seat = first;
	for(uint8_t i = 0, count = game_field->seats_from(first); i < count; ++i, seat = game_field->next_seat(seat)) {
		if((i == 0 && !include_first) || (!include_allies && game_field->table.are_allies(first, seat)))
			continue;
		lua_pushinteger(L, seat);
		lua_rawseti(L, -2, ++n);
	}
	return 1;
}

// Seat.Self(): seat of "me", or nil outside of card scripts
LUA_STATIC_FUNCTION(Self) {
	if(pduel->lua->view.self == seat_view::RAW)
		return 0;
	lua_pushinteger(L, pduel->lua->view.self);
	return 1;
}
// Seat.Get(): seat of "my opponent", Seat.ALL or Seat.LAZY
LUA_STATIC_FUNCTION(Get) {
	lua_pushinteger(L, pduel->lua->view.opponent);
	return 1;
}
// Seat.Set(opponent[, self]): changes the view, returns the previous one
LUA_STATIC_FUNCTION(Set) {
	auto& view = pduel->lua->view;
	lua_pushinteger(L, view.opponent);
	lua_pushinteger(L, view.self);
	view.opponent = lua_get<uint8_t>(L, 1);
	if(lua_gettop(L) > 3)
		view.self = lua_get<uint8_t>(L, 2);
	return 2;
}
// Seat.Touch(): the script used "my opponent"
LUA_STATIC_FUNCTION(Touch) {
	pduel->lua->view.touched |= seat_view::HARD;
	return 0;
}
// Seat.Opponents(): the opponents of "me", in turn order
LUA_STATIC_FUNCTION(Opponents) {
	return push_seats(L, pduel->game_field, pduel->lua->view.self, false, false);
}
// Seat.Others(): everyone but "me", in turn order: the opponents, and the allies in a boss duel
LUA_STATIC_FUNCTION(Others) {
	return push_seats(L, pduel->game_field, pduel->lua->view.self, false, true);
}
// Seat.Against(player, player): whether the two numbers used by a script are those of opponents
LUA_STATIC_FUNCTION(Against) {
	const auto* field = pduel->game_field;
	if(!lua_isinteger(L, 1) || !lua_isinteger(L, 2)) {	// (the owner of an effect is a card)
		lua_pushboolean(L, !lua_compare(L, 1, 2, LUA_OPEQ));
		return 1;
	}
	const auto first = lua_get<lua_Integer>(L, 1), second = lua_get<lua_Integer>(L, 2);
	const auto p = decode_player(pduel, first), q = decode_player(pduel, second);
	if(field->is_seat(p) && field->is_seat(q))
		lua_pushboolean(L, field->are_opponents(p, q));
	else
		lua_pushboolean(L, first != second);
	return 1;
}
// Seat.Players(): "me" and all the others, in turn order
LUA_STATIC_FUNCTION(Players) {
	return push_seats(L, pduel->game_field, pduel->lua->view.self, true, true);
}
// Seat.Lost(): seats that lost by the effect of a card
LUA_STATIC_FUNCTION(Lost) {
	lua_createtable(L, 4, 0);
	int32_t n = 0;
	for(auto seat : pduel->game_field->table.ring) {
		if(pduel->game_field->core.lost[seat]) {
			lua_pushinteger(L, seat);
			lua_rawseti(L, -2, ++n);
		}
	}
	return 1;
}
// Seat.Next(seat)
LUA_STATIC_FUNCTION(Next) {
	lua_pushinteger(L, pduel->game_field->next_seat(lua_get<uint8_t>(L, 1)));
	return 1;
}
// Seat.Decode(number): number used by a script -> seat
LUA_STATIC_FUNCTION(Decode) {
	const auto value = lua_get<lua_Integer>(L, 1);
	const auto touched = pduel->lua->view.touched;
	lua_pushinteger(L, decode_player(pduel, value));
	pduel->lua->view.touched = static_cast<uint8_t>(touched | seat_view::SOFT);
	return 1;
}
// Seat.Encode(seat): seat -> number used by a script
LUA_STATIC_FUNCTION(Encode) {
	lua_pushinteger(L, encode_player(pduel, lua_get<uint8_t>(L, 1)));
	return 1;
}
// Seat.Source(): the effect being run
LUA_STATIC_FUNCTION(Source) {
	interpreter::pushobject(L, pduel->lua->view.source);
	return 1;
}
// Seat.IsAboutOpponent(effect): whether its range only covers "my opponent"
LUA_STATIC_FUNCTION(IsAboutOpponent) {
	const auto* peffect = lua_get<effect*, true>(L, 1);
	lua_pushboolean(L, peffect->o_range && !peffect->s_range);
	return 1;
}
// Seat.CanAsk(): whether the running function can wait for an answer
LUA_STATIC_FUNCTION(CanAsk) {
	lua_pushboolean(L, pduel->lua->no_action == 0 && lua_isyieldable(L));
	return 1;
}
// Seat.Ask([seats]): "me" chooses the opponent, for the rest of the effect
LUA_STATIC_FUNCTION(Ask) {
	check_action_permission(L);
	const auto& view = pduel->lua->view;
	auto* field = pduel->game_field;
	uint32_t options = 0, narrowed = 0;
	if(lua_istable(L, 1)) {
		for(lua_Integer i = 1; lua_rawgeti(L, 1, i) == LUA_TNUMBER; ++i, lua_pop(L, 1))
			narrowed |= 1u << (lua_tointeger(L, -1) & 0xf);
		lua_pop(L, 1);
	}
	if(const auto* ch = field->chain_of(view.source); ch)
		options = ch->opponents;
	if(options == 0)
		options = field->opponents_mask(view.self);
	if(options & narrowed)
		options &= narrowed;
	field->emplace_process<Processors::SelectOpponent>(view.self, options);
	return yieldk({
		auto& view = pduel->lua->view;
		view.opponent = pduel->game_field->returns.at<uint8_t>(0);
		view.touched |= seat_view::HARD;
		if(auto* ch = pduel->game_field->chain_of(view.source); ch)
			ch->opponent = view.opponent;
		lua_pushinteger(L, view.opponent);
		return 1;
	});
}

// Seat.AskFor(seat[, other]): that player chooses one of their opponents, or any player except `other`
LUA_STATIC_FUNCTION(AskFor) {
	check_action_permission(L);
	auto* field = pduel->game_field;
	const auto seat = lua_get<uint8_t>(L, 1);
	if(!field->is_playing(seat)) {
		lua_pushinteger(L, field->next_seat(seat));
		return 1;
	}
	auto options = field->opponents_mask(seat);
	if(lua_gettop(L) > 1) {
		const auto other = static_cast<uint8_t>(lua_get<uint8_t>(L, 2) & 0xf);
		options = field->table.team ? field->opponents_mask(other) : (options | (1u << seat)) & ~(1u << other);
	}
	field->emplace_process<Processors::SelectOpponent>(seat, options);
	return yieldk({
		lua_pushinteger(L, pduel->game_field->returns.at<uint8_t>(0));
		return 1;
	});
}

// Seat.Line(function): name of the script file and line where the function starts
LUA_STATIC_FUNCTION(Line) {
	luaL_checktype(L, 1, LUA_TFUNCTION);
	lua_Debug info{};
	lua_pushvalue(L, 1);
	lua_getinfo(L, ">S", &info);
	lua_pushstring(L, info.short_src);
	lua_pushinteger(L, info.linedefined);
	return 2;
}

// Seat.Running(): the thread of the function being run
LUA_STATIC_FUNCTION(Running) {
	lua_pushthread(L);
	return 1;
}

// Seat.Thread(function): a function that can be paused with Seat.Pause
LUA_STATIC_FUNCTION(Thread) {
	luaL_checktype(L, 1, LUA_TFUNCTION);
	auto* thread = lua_newthread(L);
	lua_pushvalue(L, 1);
	lua_xmove(L, thread, 1);
	return 1;
}
// Seat.Resume(thread, ...): runs it until it finishes ("done"), or pauses ("pause", values of
// Seat.Pause); without values it waits for the engine and the caller has to pause too
LUA_STATIC_FUNCTION(Resume) {
	auto* thread = lua_tothread(L, 1);
	luaL_argcheck(L, thread != nullptr, 1, "thread expected");
	const int nargs = lua_gettop(L) - 1;
	luaL_checkstack(thread, nargs + 1, nullptr);
	lua_xmove(L, thread, nargs);
	int nresults = 0;
	auto* const prev_state = std::exchange(pduel->lua->current_state, thread);
	const auto result = lua_resume(thread, L, nargs, &nresults);
	pduel->lua->current_state = prev_state;
	if(result != LUA_OK && result != LUA_YIELD) {
		lua_xmove(thread, L, 1);
		(lua_error)(L);
	}
	lua_settop(L, 0);
	lua_pushstring(L, result == LUA_OK ? "done" : "pause");
	luaL_checkstack(L, nresults + 1, nullptr);
	lua_xmove(thread, L, nresults);
	return nresults + 1;
}
// Seat.PassControl({card, ...}, reset_phase, reset_count): the controller of each card gives it to the
// controller of the next one
LUA_STATIC_FUNCTION(PassControl) {
	check_action_permission(L);
	std::vector<card*> cards;
	lua_iterate_table_or_stack(L, 1, lua_gettop(L), [&] {
		cards.push_back(lua_get<card*, true>(L, -1));
	});
	auto& field = *pduel->game_field;
	field.emplace_process<Processors::PassControl>(field.core.reason_effect, field.core.reason_player, std::move(cards),
		static_cast<uint16_t>(lua_get<uint16_t, 0>(L, 2) & 0x3ff), lua_get<uint8_t, 0>(L, 3));
	return yieldk({
		lua_pushboolean(L, pduel->game_field->returns.at<int32_t>(0));
		return 1;
	});
}
// Seat.Pause(...): returns what is given to the next Seat.Resume
LUA_STATIC_FUNCTION(Pause) {
	return lua_yield(L, lua_gettop(L));
}

}
}

void scriptlib::push_seat_lib(lua_State* L) {
	static constexpr auto seatlib = GET_LUA_FUNCTIONS_ARRAY();
	static_assert(seatlib.back().name == nullptr);
	lua_createtable(L, 0, static_cast<int>(seatlib.size() + 1));
	ensure_luaL_stack(luaL_setfuncs, L, seatlib.data(), 0);
	lua_pushinteger(L, seat_view::ALL);
	lua_setfield(L, -2, "ALL");
	lua_pushinteger(L, seat_view::LAZY);
	lua_setfield(L, -2, "LAZY");
	lua_pushinteger(L, seat_view::NOBODY);
	lua_setfield(L, -2, "NOBODY");
	lua_pushboolean(L, lua_get<duel*>(L)->game_field->table.team);
	lua_setfield(L, -2, "TEAM");
	lua_createtable(L, 0, 0);
	lua_setfield(L, -2, "ByFunction");
	lua_setglobal(L, "Seat");
}

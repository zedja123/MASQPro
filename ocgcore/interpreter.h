/*
 * Copyright (c) 2010-2015, Argon Sun (Fluorohydride)
 * Copyright (c) 2017-2025, Edoardo Lolletti (edo9300) <edoardo762@gmail.com>
 *
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
#ifndef INTERPRETER_H_
#define INTERPRETER_H_

// Due to longjmp behaviour, we must build Lua as C++ to avoid UB
#include <cstdio> //std::snprintf
#include <list>
#include <type_traits> //std::is_integral_v
#include <unordered_map>
#include <utility> //std::forward
#include <vector>
#include "common.h"
#include "lua_obj.h"
#include "ocgapi_types.h"
#include "scriptlib.h"

class card;
class effect;
class group;
class duel;

struct lua_State;

using lua_invalid = lua_obj_helper<LuaParam::DELETED>;

// Multiplayer duels: scripts are written for two players, and only know "me" (0) and "my
// opponent" (1). The view of the running script says which seat is "me" and which opponent is
// "my opponent". Other opponents are shown to the script as SEAT_NUMBER_BASE + seat.
// How an effect picks "your opponent" when the two-player script doesn't tell (see seat_rules.lua)
namespace seat_rule {
	inline constexpr uint8_t NONE = 0;
	inline constexpr uint8_t ON_ACTIVATION = 1;	// declared on activation
	inline constexpr uint8_t EVERYONE = 2;		// every player does the same
	inline constexpr uint8_t ALL = 4;			// nobody is chosen: it only looks at the opponents
	inline constexpr uint8_t BATTLED = 3;		// one of the opponents the monster battled
	inline constexpr uint8_t FACING = 6;		// about columns: the player in front
	inline constexpr uint8_t ANYONE = 8;		// chosen on activation, whoever caused the event
	inline constexpr uint8_t LATER = 7;			// of a target function: chosen while resolving, whatever it looked at
	inline constexpr uint8_t OWN_MONSTERS = 5;	// value of a limit on attacks: only about the monsters its player controls
}
struct seat_view {
	static constexpr uint8_t RAW = 0xfd;	// self: outside of card scripts numbers are seats
	static constexpr uint8_t ALL = 0xfe;	// opponent: every opponent
	static constexpr uint8_t LAZY = 0xff;	// opponent: one, chosen when the script first needs it
	static constexpr uint8_t SOFT = 0x1;	// touched: a comparison may depend on the opponent
	static constexpr uint8_t HARD = 0x2;	// touched: the script acted on, or looked at, the opponent
	static constexpr uint8_t NOBODY = 0x1f;	// opponent: none, the script only looks at "me"
	static constexpr int32_t SEAT_NUMBER_BASE = 32;
	// a label or event value that is a player, for the cards marked in seat_rules.lua: kept as this plus
	// the seat, and shown to scripts as a player number
	static constexpr uint32_t PLAYER_VALUE = 0x5ea70000;
	static constexpr uint32_t PLAYER_SEAT = 0xf;
	static constexpr uint32_t PLAYER_MASK = 0x10;	// kept as a bit: 1 "me", 2 "my opponent"
	static bool is_player_value(lua_Integer v) { return v >= 0 && (static_cast<uint64_t>(v) & ~uint64_t(PLAYER_SEAT | PLAYER_MASK)) == PLAYER_VALUE; }
	uint8_t self{ RAW };
	uint8_t opponent{ ALL };
	uint8_t touched{ 0 };
	effect* source{ nullptr };
	bool bound() const { return opponent < 0x20; }
};

class interpreter {
	char msgbuf[128]{};
public:
	using coroutine_map = std::unordered_map<int32_t, std::pair<lua_State*, int32_t>>;
	union lua_param {
		void* ptr;
		lua_Integer integer;
	};
private:
	void add_param(lua_param param, LuaParam type, bool front) {
		if(front)
			params.emplace_front(param, type);
		else
			params.emplace_back(param, type);
	}
public:
	using param_list = std::list<std::pair<lua_param, LuaParam>>;
	
	duel* pduel;
	lua_State* lua_state;
	lua_State* current_state;
	param_list params;
	coroutine_map coroutines;
	int32_t no_action;
	int32_t call_depth;
	lua_invalid deleted;
	int weak_lua_references;
	int loaded_scripts_table;
	seat_view view;
	// opponent for the next function called; PLAYER_NONE: worked out from its parameters
	uint8_t bind_opponent{ PLAYER_NONE };
	// how the last function called used its opponent
	uint8_t last_touched{ 0 };
	uint8_t last_opponent{ seat_view::ALL };	// of the last operation that ended
	std::unordered_map<int32_t, seat_view> coroutine_views;

	interpreter(duel* pd, const OCG_DuelOptions& options, bool& valid_lua_lib);
	~interpreter();

	void register_card(card* pcard);
	void register_effect(effect* peffect);
	void unregister_effect(effect* peffect);
	void register_group(group* pgroup);
	void register_obj(lua_obj* obj, const char* tablename, bool weak);

	void collect(bool full = false);

	bool load_script(const char* buffer, int len = 0, const char* script_name = nullptr);
	bool load_card_script(uint32_t code);
	template<LuaParam type, typename T>
	void add_param(T param, bool front = false) {
		lua_param p;
		if constexpr(std::is_integral_v<T>) {
			static_assert(type == LuaParam::INT || type == LuaParam::FUNCTION || type == LuaParam::BOOLEAN || type == LuaParam::INDEX || type == LuaParam::PLAYER,
						  "Passed parameter type doesn't match provided LuaParam");
			p.integer = param;
		} else {
			static_assert(scriptlib::get_lua_param_type<T>() == type);
			p.ptr = param;
		}
		add_param(p, type, front);
	}
	void push_param(lua_State* L, bool is_coroutine = false);
	seat_view make_view();
	// loads the translation layer of multiplayer duels, before any other script
	bool load_seat_script();
	// seat_rule of an operation, from seat_rules.lua
	uint8_t seat_rule(int32_t operation);
	// "until your next turn", written for two players as a number of phases of anyone's turn: how many
	// they are with more players. Only for the cards marked in seat_rules.lua.
	// whether seat_rules.lua has this mark for the card of the running effect
	bool has_card_rule(const char* rule);
	int32_t turn_number();
	uint16_t own_turn_count(uint32_t reset, uint16_t count);
	bool call_function(int32_t f, uint32_t param_count, int32_t ret_count);
	bool call_card_function(card* pcard, const char* f, uint32_t param_count, int32_t ret_count, bool forced = true);
	bool call_code_function(uint32_t code, const char* f, uint32_t param_count, int32_t ret_count);
	bool check_condition(int32_t f, uint32_t param_count);
	bool check_matching(card* pcard, int32_t findex, int32_t extraargs);
	bool check_matching_table(card* pcard, int32_t findex, int32_t table_index);
	lua_Integer get_operation_value(card* pcard, int32_t findex, int32_t extraargs);
	bool get_operation_value(card* pcard, int32_t findex, int32_t extraargs, std::vector<lua_Integer>& result);
	lua_Integer get_function_value(int32_t f, uint32_t param_count);
	bool get_function_value(int32_t f, uint32_t param_count, std::vector<lua_Integer>& result);
	int32_t call_coroutine(int32_t f, uint32_t param_count, lua_Integer* yield_value, uint16_t step);
	int32_t clone_lua_ref(int32_t lua_ref);
	int32_t strong_from_weak_ref(int32_t weak_lua_ref);
	void push_weak_ref(lua_State* L, int32_t weak_lua_ref);
	void* get_ref_object(int32_t ref_handler);
	bool call_function(int param_count, int ret_count);
	inline bool ret_fail(const char* message);
	inline bool ret_fail(const char* message, bool error);
	inline int call_lua(lua_State* L, int nargs, int nresults);

	static void pushobject(lua_State* L, lua_obj* obj);
	static void pushobject(lua_State* L, int32_t lua_ptr);
	static int pushExpandedTable(lua_State* L, int32_t table_index);
	static int32_t get_function_handle(lua_State* L, int32_t index);
	static void print_stacktrace(lua_State* L);

	template <size_t N, typename... TR>
	static inline const char* format_to(char (&out)[N], const char* format, TR&&... args) {
		if(std::snprintf(out, sizeof(out), format, std::forward<TR>(args)...) >= 0)
			return out;
		return "";
	}

	template <typename... TR>
	inline const char* format(const char* format, TR&&... args) {
		return format_to(msgbuf, format, std::forward<TR>(args)...);
	}
};

#define COROUTINE_FINISH	1
#define COROUTINE_YIELD		2
#define COROUTINE_ERROR		3

#endif /* INTERPRETER_H_ */

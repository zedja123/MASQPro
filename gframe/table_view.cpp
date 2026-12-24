// Duels with 3 or 4 players: the big field shows the player at the bottom and
// one opponent. This file draws the boards of the other opponents at its right,
// and finds what is under the mouse there. All sizes are in 1024x640 units.
#include <algorithm>
#include <cmath>
#include "game_config.h"
#include <irrlicht.h>
#include "game.h"
#include "client_card.h"
#include "client_field.h"
#include "custom_skin_enum.h"
#include "data_manager.h"
#include "fmt.h"
#include "image_manager.h"
#include "materials.h"
#include "shadow_text.h"
#include "CGUIImageButton/CGUIImageButton.h"

namespace ygo {

// The names and life points at the top end where the first board begins.
static constexpr float HUD_LEFT = 300.f;
static constexpr float HUD_SCALE = 0.735f;

static constexpr int BOARD_X = 842;
static constexpr int BOARD_WIDTH = 176;
static constexpr int BOARD_Y = 8;
static constexpr int BOARD_HEIGHT = 196;
static constexpr int BOARD_GAP = 8;
static constexpr int BOARD_HEIGHT_OF_THREE = 186; // 4 players against a boss: the third board ends above the chat
static constexpr int BOARD_COLUMNS = 7;
static constexpr int PADDING = 3;
static constexpr int NAME_Y = 3;
static constexpr int LP_Y = 19;
static constexpr int LP_HEIGHT = 14;
static constexpr int HAND_Y = 38;
static constexpr int HAND_HEIGHT = 34;
static constexpr int ZONES_Y = 75;
static constexpr int ROW_HEIGHT = 39;

static constexpr irr::u32 BOARD_OUTLINE = 0x80ffffff;
static constexpr irr::u32 ZONE_OUTLINE = 0x40ffffff;
static constexpr irr::u32 ELIMINATED_COLOR = 0xb0303030;

static constexpr float CARD_RATIO = 177.f / 254.f;

irr::core::recti Game::ResizeHud(irr::s32 x, irr::s32 y, irr::s32 x2, irr::s32 y2) const {
	if(!dInfo.isMultiplayer)
		return Resize(x, y, x2, y2);
	const auto Move = [](irr::s32 pos) { return static_cast<irr::s32>(HUD_LEFT + (pos - HUD_LEFT) * HUD_SCALE); };
	return Resize(Move(x), y, Move(x2), y2);
}
bool Game::GetSideBoardRect(int view, irr::core::recti& rect) const {
	if(!dInfo.isMultiplayer || view >= dInfo.views || dInfo.IsVisible(view))
		return false;
	// in turn order, from top to bottom
	int place = 0;
	for(int i = 1; i < view; ++i) {
		if(!dInfo.IsVisible(i))
			++place;
	}
	const int height = dInfo.views > 4 ? BOARD_HEIGHT_OF_THREE : BOARD_HEIGHT;
	const int y = BOARD_Y + place * (height + BOARD_GAP);
	rect = Resize(BOARD_X, y, BOARD_X + BOARD_WIDTH, y + height);
	return true;
}
// The zones have the same order as those of the opponent on the big field.
irr::core::recti Game::GetSideBoardCell(int view, uint32_t location, uint32_t sequence) const {
	irr::core::recti board;
	if(!GetSideBoardRect(view, board))
		return {};
	const float scale_x = board.getWidth() / static_cast<float>(BOARD_WIDTH);
	const float scale_y = board.getHeight() / static_cast<float>(BOARD_HEIGHT);
	const auto Cell = [&](float x, float y, float width, float height) {
		return irr::core::recti{
			board.UpperLeftCorner.X + static_cast<irr::s32>(x * scale_x),
			board.UpperLeftCorner.Y + static_cast<irr::s32>(y * scale_y),
			board.UpperLeftCorner.X + static_cast<irr::s32>((x + width) * scale_x),
			board.UpperLeftCorner.Y + static_cast<irr::s32>((y + height) * scale_y)
		};
	};
	if(location == LOCATION_HAND) {
		constexpr float card_width = HAND_HEIGHT * CARD_RATIO;
		constexpr float space = BOARD_WIDTH - 2 * PADDING;
		const auto count = std::max<size_t>(dField.hand[view].size(), 1);
		const float step = std::min(card_width + 1.f, count > 1 ? (space - card_width) / (count - 1) : space);
		const float start = PADDING + (space - card_width - step * (count - 1)) / 2.f;
		return Cell(start + step * sequence, HAND_Y, card_width, HAND_HEIGHT);
	}
	const auto Zone = [&](int column, int row) {
		constexpr float width = (BOARD_WIDTH - 2.f * PADDING) / BOARD_COLUMNS;
		return Cell(PADDING + column * width, static_cast<float>(ZONES_Y + row * ROW_HEIGHT), width - 1.f, ROW_HEIGHT - 1.f);
	};
	switch(location) {
	case LOCATION_DECK: return Zone(0, 0);
	case LOCATION_GRAVE: return Zone(0, 1);
	case LOCATION_REMOVED: return Zone(0, 2);
	case LOCATION_EXTRA: return Zone(6, 0);
	case LOCATION_DMZ: return Zone(5, 2);
	case LOCATION_SKILL: return Zone(6, 2);
	case LOCATION_MZONE:
		if(sequence > 4)
			return Zone(sequence == 5 ? 4 : 2, 2);
		return Zone(5 - sequence, 1);
	case LOCATION_SZONE:
		if(sequence == 5)
			return Zone(6, 1);
		if(sequence > 5)
			return Zone(sequence == 6 ? 5 : 1, 0);
		return Zone(5 - sequence, 0);
	default: return {};
	}
}
// The point where an attack starts or ends; with no location, the player.
irr::core::vector2di Game::GetSidePoint(int view, uint32_t location, uint32_t sequence) const {
	irr::core::recti board;
	if(GetSideBoardRect(view, board)) {
		if(location)
			return GetSideBoardCell(view, location, sequence).getCenter();
		return { board.getCenter().X, board.UpperLeftCorner.Y + board.getHeight() / 5 };
	}
	irr::core::vector3df position{ 3.95f, view == 0 ? 3.5f : -3.5f, 0.f };
	if(location == LOCATION_MZONE) {
		const auto* zone = dField.GetMonsterZone(view, sequence);
		position = (zone[0].Pos + zone[3].Pos) / 2.f;
	}
	return device->getSceneManager()->getSceneCollisionManager()->getScreenCoordinatesFrom3DPosition(position);
}
// Fills a shape with four corners, given like the ones of a letter Z.
static void DrawQuad(irr::video::IVideoDriver* driver, const irr::core::vector2df (&corners)[4], irr::video::SColor color) {
	const auto projection = driver->getTransform(irr::video::ETS_PROJECTION);
	const auto view = driver->getTransform(irr::video::ETS_VIEW);
	const auto world = driver->getTransform(irr::video::ETS_WORLD);
	for(const auto state : { irr::video::ETS_PROJECTION, irr::video::ETS_VIEW, irr::video::ETS_WORLD })
		driver->setTransform(state, irr::core::matrix4());
	const auto size = driver->getScreenSize();
	irr::video::S3DVertex vertices[4];
	for(int i = 0; i < 4; ++i) {
		vertices[i].Pos.set(corners[i].X / size.Width * 2.f - 1.f, 1.f - corners[i].Y / size.Height * 2.f, 1.f);
		vertices[i].Color = color;
	}
	irr::video::SMaterial material;
	material.Lighting = false;
	material.BackfaceCulling = false;
#if IRRLICHT_VERSION_MAJOR==1 && IRRLICHT_VERSION_MINOR==9
	material.ZWriteEnable = irr::video::E_ZWRITE::EZW_OFF;
	material.ZBuffer = irr::video::ECFN_DISABLED;
#else
	material.ZWriteEnable = false;
	material.ZBuffer = irr::video::ECFN_NEVER;
#endif
	material.MaterialType = irr::video::EMT_TRANSPARENT_VERTEX_ALPHA;
	driver->setMaterial(material);
	static constexpr irr::u16 indices[6] = { 0, 1, 2, 3, 2, 1 };
	driver->drawIndexedTriangleList(vertices, 4, indices, 2);
	driver->setTransform(irr::video::ETS_PROJECTION, projection);
	driver->setTransform(irr::video::ETS_VIEW, view);
	driver->setTransform(irr::video::ETS_WORLD, world);
}
void Game::DrawSideCard(const ClientCard* pcard, const irr::core::recti& cell) {
	const bool in_hand = pcard->location == LOCATION_HAND;
	bool face_up = (pcard->position & POS_FACEUP) != 0;
	if(in_hand)
		face_up = pcard->is_public || !(dInfo.isReplay && gGameConfig->hideHandsInReplays);
	face_up = face_up && pcard->code != 0;
	auto* texture = face_up ? imageManager.GetTextureCard(pcard->code, imgType::THUMB) : imageManager.tCover[1];
	if(!face_up && pcard->cover) {
		auto* cover = imageManager.GetTextureCard(pcard->cover, imgType::COVER);
		if(cover != imageManager.tCover[0])
			texture = cover;
	}
	if(!texture)
		return;
	const auto size = texture->getOriginalSize();
	const irr::core::recti source{ 0, 0, static_cast<irr::s32>(size.Width), static_cast<irr::s32>(size.Height) };
	const bool defense = pcard->location == LOCATION_MZONE && (pcard->position & POS_DEFENSE);
	const auto center = cell.getCenter();
	// the longest side of the card, as big as the cell allows
	const float width = static_cast<float>(cell.getWidth());
	const float height = static_cast<float>(cell.getHeight());
	const float length = defense ? std::min(width, height / CARD_RATIO) : std::min(height, width / CARD_RATIO);
	const auto half_long = static_cast<irr::s32>(length / 2.f);
	const auto half_short = static_cast<irr::s32>(length * CARD_RATIO / 2.f);
	irr::core::recti card;
	if(defense) {
		card = { center.X - half_long, center.Y - half_short, center.X + half_long, center.Y + half_short };
		irr::core::vector2di corners[4]{
			{ card.UpperLeftCorner.X, card.LowerRightCorner.Y }, card.UpperLeftCorner,
			card.LowerRightCorner, { card.LowerRightCorner.X, card.UpperLeftCorner.Y }
		};
		// it leaves the world matrix of the last card on the big field
		const auto world = driver->getTransform(irr::video::ETS_WORLD);
		driver->setTransform(irr::video::ETS_WORLD, irr::core::IdentityMatrix);
		irr::gui::Draw2DImageQuad(driver, texture, source, corners, true);
		driver->setTransform(irr::video::ETS_WORLD, world);
	} else {
		card = { center.X - half_short, center.Y - half_long, center.X + half_short, center.Y + half_long };
		driver->draw2DImage(texture, card, source, nullptr, nullptr, true);
	}
	const auto Outline = [&](irr::video::SColor color) {
		driver->draw2DRectangleOutline(card, color);
		driver->draw2DRectangleOutline({ card.UpperLeftCorner - irr::core::vector2di{ 1, 1 }, card.LowerRightCorner + irr::core::vector2di{ 1, 1 } }, color);
	};
	if(pcard->is_highlighting)
		Outline(skin::DUELFIELD_HIGHLIGHTING_CARD_OUTLINE_VAL);
	else if(pcard->is_selectable)
		Outline(pcard->is_selected ? 0xffff8000 : skin::DUELFIELD_SELECTABLE_CARD_OUTLINE_VAL);
	else if(pcard->is_showequip || pcard->is_showtarget || pcard->is_showchaintarget)
		Outline(skin::DUELFIELD_LINKED_VAL);
	// a tick, for who can't tell the two colors apart
	if(pcard->is_selectable && pcard->is_selected) {
		const auto size = std::max(static_cast<irr::s32>(length * 0.4f), 8);
		const irr::core::recti badge{ card.LowerRightCorner.X - size, card.UpperLeftCorner.Y, card.LowerRightCorner.X, card.UpperLeftCorner.Y + size };
		driver->draw2DRectangle(0xff000000, badge);
		const auto Point = [&](int x, int y) {
			return irr::core::vector2di{ badge.UpperLeftCorner.X + size * x / 10, badge.UpperLeftCorner.Y + size * y / 10 };
		};
		const auto thickness = std::max(size / 6, 2);
		for(irr::core::vector2di shift{ 0, -thickness / 2 }; shift.Y < thickness - thickness / 2; ++shift.Y) {
			driver->draw2DLine(Point(2, 5) + shift, Point(4, 8) + shift, 0xffffffff);
			driver->draw2DLine(Point(4, 8) + shift, Point(8, 3) + shift, 0xffffffff);
		}
	}
}
void Game::DrawSideBoard(int view) {
	irr::core::recti board;
	if(!GetSideBoardRect(view, board))
		return;
	const float scale_x = board.getWidth() / static_cast<float>(BOARD_WIDTH);
	const float scale_y = board.getHeight() / static_cast<float>(BOARD_HEIGHT);
	const auto Line = [&](int y, int height) {
		return irr::core::recti{
			board.UpperLeftCorner.X + static_cast<irr::s32>(PADDING * scale_x), board.UpperLeftCorner.Y + static_cast<irr::s32>(y * scale_y),
			board.LowerRightCorner.X - static_cast<irr::s32>(PADDING * scale_x), board.UpperLeftCorner.Y + static_cast<irr::s32>((y + height) * scale_y)
		};
	};
	const auto shadow = Resize(1, 1, 1, 1);
	driver->draw2DRectangle(skin::DUELFIELD_TURNPLAYER_COLOR_VAL, board);

	// name, cards in the hand and life points
	const auto hand_count = epro::format(L"{}: {}", gDataManager->FormatLocation(LOCATION_HAND, 0), dField.hand[view].size());
	auto name_line = Line(NAME_Y, LP_Y - NAME_Y - 1);
	const auto count_width = static_cast<irr::s32>(textFont->getDimensionustring(hand_count).Width);
	auto count_line = name_line;
	count_line.UpperLeftCorner.X = count_line.LowerRightCorner.X - count_width;
	textFont->drawustring(hand_count, count_line, 0xffffffff, false, true);
	name_line.LowerRightCorner.X -= count_width + Scale(4);
	auto photo = name_line;
	photo.LowerRightCorner.X = photo.UpperLeftCorner.X + photo.getHeight();
	if(DrawPhoto(view, photo))
		name_line.UpperLeftCorner.X = photo.LowerRightCorner.X + Scale(3);
	textFont->drawustring(dInfo.GetName(view), name_line, 0xffffffff, false, true, &name_line);

	const auto lp_line = Line(LP_Y, LP_HEIGHT);
	driver->draw2DRectangle(0xff202020, lp_line);
	if(dInfo.lp[view] > 0 && dInfo.StartLP(view) > 0) {
		auto lp_bar = lp_line;
		lp_bar.LowerRightCorner.X = lp_bar.UpperLeftCorner.X
			+ static_cast<irr::s32>(lp_line.getWidth() * std::min(1.0, dInfo.lp[view] / static_cast<double>(dInfo.StartLP(view))));
		driver->draw2DRectangle(lp_bar, skin::LPBAR_2_TOP_LEFT_VAL, skin::LPBAR_2_TOP_RIGHT_VAL, skin::LPBAR_2_BOTTOM_LEFT_VAL, skin::LPBAR_2_BOTTOM_RIGHT_VAL);
	}
	driver->draw2DRectangleOutline(lp_line, BOARD_OUTLINE);
	DrawShadowText(numFont, dInfo.strLP[view], lp_line, shadow, skin::DUELFIELD_LP_2_VAL, 0xff000000, true, true);
	if(dInfo.time_limit && !dInfo.isReplay && !dInfo.isSingleMode && dInfo.time_player == view) {
		auto time_bar = Line(LP_Y + LP_HEIGHT + 1, 3);
		time_bar.LowerRightCorner.X = time_bar.UpperLeftCorner.X + time_bar.getWidth() * dInfo.time_left[view] / dInfo.time_limit;
		driver->draw2DRectangle(skin::TIMEBAR_2_TOP_LEFT_VAL, time_bar);
	}

	// zones
	const auto DrawZone = [&](uint32_t location, uint32_t sequence) {
		const auto cell = GetSideBoardCell(view, location, sequence);
		driver->draw2DRectangleOutline(cell, ZONE_OUTLINE);
		return cell;
	};
	const auto DrawCross = [&](const irr::core::recti& cell) {
		driver->draw2DLine(cell.UpperLeftCorner, cell.LowerRightCorner, skin::DUELFIELD_DISABLED_FIELD_COLOR_VAL);
		driver->draw2DLine({ cell.UpperLeftCorner.X, cell.LowerRightCorner.Y }, { cell.LowerRightCorner.X, cell.UpperLeftCorner.Y }, skin::DUELFIELD_DISABLED_FIELD_COLOR_VAL);
	};
	const uint32_t disabled = dField.disabled_zones[view];
	for(uint32_t i = 0; i < 7; ++i) {
		const auto cell = DrawZone(LOCATION_MZONE, i);
		if(const auto* pcard = dField.mzone[view][i])
			DrawSideCard(pcard, cell);
		if(disabled & (0x1u << i))
			DrawCross(cell);
	}
	const uint32_t szones = dInfo.HasFieldFlag(DUEL_SEPARATE_PZONE) ? 8 : 6;
	for(uint32_t i = 0; i < szones; ++i) {
		const auto cell = DrawZone(LOCATION_SZONE, i);
		if(const auto* pcard = dField.szone[view][i])
			DrawSideCard(pcard, cell);
		if(disabled & (0x100u << i))
			DrawCross(cell);
	}
	if(dField.HasDeckMasterZone()) {
		const auto cell = DrawZone(LOCATION_DMZ, 0);
		driver->draw2DRectangleOutline(cell, skin::DUELFIELD_STACK_VAL);
		if(const auto* pcard = dField.dmz[view])
			DrawSideCard(pcard, cell);
	}
	const std::pair<uint32_t, const std::vector<ClientCard*>*> piles[]{
		{ LOCATION_DECK, &dField.deck[view] }, { LOCATION_GRAVE, &dField.grave[view] },
		{ LOCATION_REMOVED, &dField.remove[view] }, { LOCATION_EXTRA, &dField.extra[view] }
	};
	for(const auto& pile : piles) {
		const auto cell = DrawZone(pile.first, 0);
		if(pile.second->empty())
			continue;
		DrawSideCard(pile.second->back(), cell);
		DrawShadowText(numFont, gDataManager->GetNumString(pile.second->size()), cell, shadow, skin::DUELFIELD_STACK_VAL, 0xff000000, true, true);
	}
	for(const auto& pcard : dField.hand[view])
		DrawSideCard(pcard, GetSideBoardCell(view, LOCATION_HAND, pcard->sequence));

	int number = 0;
	for(const auto& chain : dField.chains) {
		if(chain.solved)
			break;
		++number;
		if(chain.controler != view)
			continue;
		const auto location = (chain.location == 0 && chain.sequence == DMZ_SEQUENCE) ? LOCATION_DMZ : (chain.location & 0x7f);
		const auto cell = GetSideBoardCell(view, location, chain.sequence);
		DrawShadowText(numFont, epro::format(L"[{}]", number), cell, shadow, skin::DUELFIELD_CHAIN_COLOR_VAL, 0xff000000, true, true);
	}

	if(dInfo.eliminated[view]) {
		driver->draw2DRectangle(ELIMINATED_COLOR, board);
		DrawShadowText(textFont, gDataManager->HasSysString(7122) ? gDataManager->GetSysString(7122) : L"Out of the Duel"sv, board, shadow, 0xffffffff, 0xff000000, true, true);
	}

	// the border says if it is their turn, or if there is something to select here
	const auto HasSelection = [&] {
		for(const auto* cards : { &dField.selectable_cards, &dField.selectsum_all }) {
			for(const auto& pcard : *cards) {
				if(pcard->is_selectable && pcard->controler == view)
					return true;
			}
		}
		return dField.select_place_view == view && (dField.selectable_field & 0xffff0000) != 0;
	};
	irr::video::SColor border = BOARD_OUTLINE;
	bool thick = true;
	if(HasSelection())
		border = skin::DUELFIELD_SELECTABLE_CARD_OUTLINE_VAL;
	else if(dInfo.turn_view == view && !dInfo.eliminated[view])
		border = skin::DUELFIELD_TURNPLAYER_OUTLINE_COLOR_VAL;
	else if(dField.hovered_side_board == view)
		border = skin::DUELFIELD_HOVERED_VAL;
	else
		thick = false;
	driver->draw2DRectangleOutline(board, border);
	if(thick)
		driver->draw2DRectangleOutline({ board.UpperLeftCorner - irr::core::vector2di{ 1, 1 }, board.LowerRightCorner + irr::core::vector2di{ 1, 1 } }, border);

	if(lpplayer == view && lpcstring.size())
		DrawShadowText(lpcFont, lpcstring, board, Resize(0, 2, 2, 0), (lpcalpha << 24) | lpccolor, (lpcalpha << 24) | 0x00ffffff, true, true);
}
void Game::DrawSideBoards() {
	if(!dInfo.isMultiplayer)
		return;
	// an eliminated player on the big field
	for(const int view : { 0, static_cast<int>(dInfo.front_view) }) {
		if(!dInfo.eliminated[view])
			continue;
		auto* collision = device->getSceneManager()->getSceneCollisionManager();
		const auto Point = [&](float x, float y) {
			const auto point = collision->getScreenCoordinatesFrom3DPosition({ x, view == 0 ? y : -y, 0.f });
			return irr::core::vector2df{ static_cast<float>(point.X), static_cast<float>(point.Y) };
		};
		const irr::core::vector2df corners[4]{ Point(0.2f, 0.6f), Point(7.7f, 0.6f), Point(0.2f, 3.3f), Point(7.7f, 3.3f) };
		DrawQuad(driver, corners, ELIMINATED_COLOR);
		const auto center = (corners[0] + corners[1] + corners[2] + corners[3]) / 4.f;
		const irr::core::recti text_rect{ static_cast<irr::s32>(center.X) - Scale(150), static_cast<irr::s32>(center.Y) - Scale(15), static_cast<irr::s32>(center.X) + Scale(150), static_cast<irr::s32>(center.Y) + Scale(15) };
		DrawShadowText(textFont, gDataManager->HasSysString(7122) ? gDataManager->GetSysString(7122) : L"Out of the Duel"sv, text_rect, Resize(1, 1, 1, 1), 0xffffffff, 0xff000000, true, true);
	}
	for(int view = 1; view < dInfo.views; ++view)
		DrawSideBoard(view);
}
// An attack from or to a board that is not on the big field.
void Game::DrawSideAttack() {
	const auto* attacker = dField.attacker;
	if(!attacker)
		return;
	const auto* target = dField.attack_target;
	const auto start = GetSidePoint(attacker->controler, attacker->location, attacker->sequence);
	const auto end = target ? GetSidePoint(target->controler, target->location, target->sequence) : GetSidePoint(dField.attacked_view, 0, 0);
	const irr::core::vector2df from{ static_cast<float>(start.X), static_cast<float>(start.Y) };
	const irr::core::vector2df to{ static_cast<float>(end.X), static_cast<float>(end.Y) };
	const float progress = std::min((attack_sv + 1.f) / 8.f, 1.f);
	const auto tip = from + (to - from) * progress;
	auto direction = tip - from;
	if(direction.getLength() < 1.f)
		return;
	direction.normalize();
	const float size = static_cast<float>(Scale(6)) * window_scale.Y;
	const irr::core::vector2df side{ -direction.Y, direction.X };
	const auto neck = tip - direction * (size * 3.f);
	const auto color = skin::DUELFIELD_ATTACK_ARROW_VAL;
	const irr::core::vector2df shaft[4]{ from - side * size, from + side * size, neck - side * size, neck + side * size };
	const irr::core::vector2df head[4]{ neck - side * (size * 2.5f), neck + side * (size * 2.5f), tip, tip };
	DrawQuad(driver, shaft, color);
	DrawQuad(driver, head, color);
	attack_sv += (60.0f / 1000.0f) * delta_time;
	if(static_cast<int>(attack_sv) > 12)
		attack_sv = 0.0f;
}
// Whether the mouse is on one of the boards at the side, and on what there.
bool ClientField::GetHoverSideBoard(const irr::core::vector2d<irr::s32>& mouse) {
	hovered_side_board = 0;
	for(int view = 1; view < mainGame->dInfo.views; ++view) {
		irr::core::recti board;
		if(!mainGame->GetSideBoardRect(view, board) || !board.isPointInside(mouse))
			continue;
		hovered_side_board = static_cast<uint8_t>(view);
		hovered_controler = static_cast<uint8_t>(view);
		hovered_location = 0;
		hovered_sequence = 0;
		const auto IsOn = [&](uint32_t location, uint32_t sequence) {
			if(!mainGame->GetSideBoardCell(view, location, sequence).isPointInside(mouse))
				return false;
			hovered_location = location;
			hovered_sequence = sequence;
			return true;
		};
		// the last cards of the hand are drawn over the first ones
		for(size_t i = hand[view].size(); i > 0; --i) {
			if(IsOn(LOCATION_HAND, static_cast<uint32_t>(i - 1)))
				return true;
		}
		for(uint32_t i = 0; i < 7; ++i) {
			if(IsOn(LOCATION_MZONE, i))
				return true;
		}
		const uint32_t szones = mainGame->dInfo.HasFieldFlag(DUEL_SEPARATE_PZONE) ? 8 : 6;
		for(uint32_t i = 0; i < szones; ++i) {
			if(IsOn(LOCATION_SZONE, i))
				return true;
		}
		for(const uint32_t pile : { LOCATION_DECK, LOCATION_GRAVE, LOCATION_REMOVED, LOCATION_EXTRA }) {
			if(IsOn(pile, 0))
				return true;
		}
		if(HasDeckMasterZone())
			IsOn(LOCATION_DMZ, 0);
		return true;
	}
	return false;
}

}

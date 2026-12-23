---
name: masqpro-ui-review
description: Review or plan a window, menu, deck editor or duel screen of the MASQPro client (gframe/, Irrlicht). Use when adding or changing anything that the player sees or clicks, or when asked whether a screen of the client is clear, usable or accessible.
---

# UI review of the MASQPro client

The client is C++ with the Irrlicht GUI, drawn by hand in `gframe/`. Web and engine UI advice (CSS, Unity, Godot) does
not apply. Review the real screen: read the code, then run it and look at it.

## Steps

1. Name the screen, what the player wants from it, and how they get in and out.
2. Go through the checks below that apply. A small change needs only the ones it touches.
3. Run the client and take a screenshot of each state you judge ("On screen", below).
4. Report each fault with its place (`file:line`), what the player loses, and the fix. Separate what must be fixed
   from what is only better. Say which checks you did not make, and never count them as passed.

## Checks

**Way out**
- Escape goes back or closes the top window. A new window with a way out goes into `GoBack` (`event_handler.cpp`).
- Escape never answers a question of the duel, surrenders, leaves a room, or discards a deck or a replay.
- Anything that can't be undone asks first (`wQuery`) and says what is lost.

**States**
- Empty, loading, error, offline and disabled each show something. An error says what to do next.
- A disabled button has a visible reason. A wait that depends on the network shows that it is running.
- The window still makes sense if its data changes while it is open (a player leaves, a match is found).

**Not by color alone**
- Selected, selectable, raised, lowered, "your turn" and similar states also differ in shape, text, line or position.
- Test it in grayscale: `convert shot.png -colorspace Gray gray.png`.
- Colors come from `custom_skin_enum.inl` (`skin::..._VAL`), so that skins can change them. Text over the field or over
  a card has a shadow (`DrawShadowText`) or a dark box: backgrounds go from black to white.

**Text**
- Short, and in the words of the game: the terms of the official card texts, the same term everywhere.
- Every text has a string number and an English fallback (`HasSysString`, see `Str` in `ranked.cpp`). Texts set once
  are also in `defaultStrings`, or they keep the old language when the player changes it.
- Leave about 40% of room for translations. A player's name can be 19 wide characters: clip it.

**Size**
- Layouts are written for 1024x640. `Scale` follows the UI scale of the settings, `Resize` also the window.
  No bare pixel numbers.
- A new element is also placed in `Game::OnResize`, if it is not a child that moves with its window.
- Look at it at 1024x640, in a large window, and with UI scale 150% (Settings, Client).

**Input**
- Everything works with the left button alone. Hover and right click are shortcuts, never the only way: Android has
  neither. Builds with gamepad support (off in the releases) move the mouse pointer with it: no tiny targets.
- Letter keys do nothing while a text box has the focus (`HasFocus(irr::gui::EGUIET_EDIT_BOX)`).

**Duel**
- The player can always tell whose turn it is, what is being asked, and which cards can be chosen.
- Nothing covers the hand, the phase buttons or the chain buttons. Check with the top-down view (F9) too.
- Order of importance when space is short: the question asked, life points, cards on the field, counts, decoration.

**3 and 4 players**
- The table has one large opponent and one or two side boards (`table_view.cpp`). What the large board shows, the side
  boards show too, or a click brings that board to full size.
- Every message that says "your opponent" names the player.
- Check 2, 3 and 4 players, an eliminated player, and a card that can target every board.

**Threads**
- Windows are touched by the main thread only, or with `gMutex` held. No network or disk wait in the drawing code.

## On screen

- Build with the steps of the Linux job in `.github/workflows/edopro.yml` (`premake5 gmake2`, target `ygoprodll`), in a
  copy of the repository. For a quick test build, remove `-flto` from `build/*.make`.
- The client refuses root: run it as another user with `-C <game folder>`. Fonts, skins and strings come from the public
  ProjectIgnis/Distribution repository, base scripts from CardScripts, `cards.cdb` from BabelCDBZedja.
- `Xvfb`, `openbox` and `xdotool` drive it, `import -window root` takes the picture.
- A puzzle (`puzzles/<name>.lua`: `Debug.ReloadFieldBegin`, `Debug.AddCard`, effects registered by hand) puts any board
  on screen in seconds, without a server. For 3 and 4 players use a local Multirole server and simulated opponents
  (`test/multiplayer/server_test.py` in the Multirole repository).
- If a state is hard to reach, force it in the throwaway copy only, and say so in the report.

The checks are partly based on the `ux-review` and `ux-design` skills of
[Claude-Code-Game-Studios](https://github.com/Donchitos/Claude-Code-Game-Studios) (MIT, copyright 2026 Donchitos),
rewritten for this client.

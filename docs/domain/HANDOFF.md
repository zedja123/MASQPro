# Handoff: Domain format for MASQPro

Written 2026-12-22. Read this first, then `STATE.md`. Report times to the user in GMT-3.

## Goal
The user wants the fan-made Domain format in MASQPro (EDOPro fork) as a master rule like Genesys, with a part in
the deck editor, for **2 players and 4 players**. In the user's words, the engine may be changed for this mode,
and card scripts should not be.

## Where things stand
**Two-player: implemented and reviewed, not merged.** Three draft PRs, all on branch `claude/clever-cori-fy407t`:

| PR | Content | Checks |
|---|---|---|
| zedja123/MASQPro#4 | engine, client, list copy, these docs | CI green on all platforms at `ad6b6e5` |
| zedja123/Multirole#3 | server | no CI; own suite passed in October |
| zedja123/LFListsZedja#3 | list, generator, reference checker | no CI; conflict with master resolved 2026-12-22 |

They belong together: a client and a server without the same list and rules disagree about Domain decks.

**Four-player: not started.** Only the analysis exists (`research/4p/`). The design run on 2026-10-15 stopped at a
usage limit before producing anything.

## Never verified
- Tested on Linux on 2026-12-22, on screen and through Multirole with the MASQPro engine: deck editor, host window,
  illegal decks, best of 3, siding, LAN, replays. Not tested: Windows, Android, spectators, reconnecting, hand test.
- Checked in the engine only: Exosister Elis, Mausoleum of the Emperor, a Ritual Deck Master after a return.
- Multirole must load a `libocgcore.so` built from MASQPro `ocgcore/`; with a stock core the Deck Master is an inert card.
- `Domain.lflist.conf` was generated from BabelCDB as of October; newer cards need a regeneration (this changes the
  list hash, and the MASQPro copy in `lflists/` must be updated with it).

## Next steps
1. The user tests two-player on their own machines; fix what turns up.
2. Merge the three PRs when the user says so. The user has not asked to merge them.
3. Four-player: write a design from `research/4p/` and `multiplayer_rules.md`, have it reviewed against the code,
   then build in separately testable batches: engine, Multirole, client.

## Four-player: starting point
- Engine: about 85 two-element arrays and 190 `1 - player` sites; `PLAYER_NONE` = 2 and `PLAYER_ALL` = 3 collide
  with seats 2 and 3. 9,600 of 22,700 scripts compute `1-tp`, so scripts must keep seeing 0 = self, 1 = opponent
  through a translation layer.
- Of 24 rulebook cards traced on paper, about 15 work with that layer alone. Painful Choice, Summonite, Dangerous
  Machine Type-6, Psychic End Punisher, Dragged Down and Creature Swap need a per-card override table in the engine.
- Defaults Claude proposed and the user did not object to, but never confirmed: free-for-all first, Team Battle
  later; own board and facing player at full size with compact side boards; Multirole only, no four-player LAN host.
- Size: 25-40 files, several thousand lines.

## Questions still open for the user
- Mentioned monsters bring their whole archetype, read literally (Dark Magician Girl gets "Chaos"). Keep?
- Starting hand, draw count and LP stay host options in Domain rooms. Keep?
- Keep or trim `docs/domain/` before merging?

## Setting up a new environment
The October container is gone, with its builds, worktrees and tool caches. All code was pushed.
- Repositories: zedja123/MASQPro, zedja123/Multirole, zedja123/LFListsZedja (push); zedja123/CardScripts (read; the
  engine tests use `.claude/skills/edopro-card-scripting/tools`); ProjectIgnis/BabelCDB (read).
- Engine tests: set `EDOPRO_TOOLS` to that tools folder, `EDOPRO_CORE` to MASQPro `ocgcore/`, `EDOPRO_CDB` to
  BabelCDB, `EDOPRO_CACHE` to a scratch folder; then `python3 tests/domain/build_core.py` and
  `python3 tests/domain/domain_scenarios.py` (44/44 expected).
- Client checks: `tests/domain/client/check_client.py` and `run_dmz_ui_test.sh` (needs a client build tree).
- Client build: premake5 gmake2 with the vcpkg bundle pinned in `.github/workflows/edopro.yml`, target `ygopro`,
  `config=release_x64`.
- Multirole: meson; tests `test/domain/run.sh <LFListsZedja> <BabelCDB> <workdir>`.
- The rulebook PDF is not in any repository; ask the user for it if the digests are not enough.

## Working notes
- LFListsZedja `master` is reset to upstream hourly; only files in `.github/local-files.txt` survive.
- Large agent runs hit usage limits repeatedly in October. Commit and push often.
- User preferences: precise, neutral, factual; lists; no emojis; no automatic agreement, state problems plainly.

#ifndef BUNDLED_GAME_H
#define BUNDLED_GAME_H
#include <string>

// The app for macOS and iOS carries the files of the game in Resources/game, and an app can't write inside itself.
// Copies them to "folder" on the first start and whenever the app brings another version (game/version.txt).
// Settings that the player already has are kept. False if this app carries no files or they could not be copied.
bool MASQPRO_InstallBundledGame(const std::string& folder);

// Where the files go on macOS: ~/Library/Application Support/MASQPro
std::string MASQPRO_GetApplicationSupportFolder();

// An update for macOS is a small app (without the files of the game) in that folder. macOS may refuse changes to the app
// in /Applications, and that one can be started from a read-only place, so it stays and starts the newer one instead.
#define UPDATED_APP "./MASQPro.app"
#define UPDATED_APP_PROGRAM "/Contents/MacOS/MASQPro"

// The path of that app if it is newer than this program, otherwise empty.
std::string MASQPRO_GetUpdatedApp();

// Continues as that app, with the same arguments. Returns only if there is none or it could not be started.
void MASQPRO_StartUpdatedApp(char* argv[]);

#endif

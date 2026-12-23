#ifndef BUNDLED_GAME_H
#define BUNDLED_GAME_H
#include <string>

// The app for macOS and iOS carries the files of the game in Resources/game, and an app can't write inside itself.
// Copies them to "folder" on the first start and whenever the app brings another version (game/version.txt).
// Settings that the player already has are kept. False if this app carries no files or they could not be copied.
bool MASQPRO_InstallBundledGame(const std::string& folder);

// Where the files go on macOS: ~/Library/Application Support/MASQPro
std::string MASQPRO_GetApplicationSupportFolder();

#endif

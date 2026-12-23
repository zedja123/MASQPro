#!/usr/bin/env bash
# Builds MASQPro for Android. See README.md in this folder.
set -euo pipefail
export LC_ALL=C.UTF-8 # the game files have names with accents
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
WORK=${WORK:-$ROOT/build/android}
: "${ANDROID_HOME:?set ANDROID_HOME to the folder of the Android SDK}"

ANDROID_REF=36517642ce8151d9e6e5fb1acb801dfa7a8ef1f5      # edo9300/edopro-android
DISTRIBUTION_REF=54a6e2395c532648ff762540e9615319fac4f51b # ProjectIgnis/Distribution
WINDBOT_URL=https://github.com/ProjectIgnis/windbot/releases/download/20250412
NDK=21.4.7075529 # the ready-made libraries of edopro-android need this one
BUILD_TOOLS=36.0.0
export USE_BUNDLED_FONT=1
export PICS_URL=${PICS_URL:-'https://pics.projectignis.org:2096/pics/{}.jpg'}
export FIELDS_URL=${FIELDS_URL:-'https://pics.projectignis.org:2096/pics/field/{}.png'}
export COVERS_URL=${COVERS_URL:-'https://pics.projectignis.org:2096/pics/cover/{}.jpg'}
# Never updates/update.json: it names the ZIP for Windows, which the app would download as an APK.
export UPDATE_URL=${ANDROID_UPDATE_URL:-https://zedja123.github.io/MASQPro/updates/update-android.json}

fetch() { # <repository> <commit or branch> <folder>
	rm -rf "$3" && git init -q "$3"
	git -C "$3" fetch -q --depth 1 "https://github.com/$1" "$2"
	git -C "$3" checkout -q FETCH_HEAD
	echo "$1 $(git -C "$3" rev-parse HEAD)"
}
version() { sed -n "s/^#define EDOPRO_VERSION_$1 \([0-9]*\).*/\1/p" "$ROOT/gframe/config.h"; }
MAJOR=$(version MAJOR) MINOR=$(version MINOR) PATCH=$(version PATCH)
NAME=$MAJOR.$MINOR.$PATCH

mkdir -p "$WORK" && cd "$WORK"
APP=$WORK/app ASSETS=$WORK/app/src/main/assets
fetch edo9300/edopro-android "$ANDROID_REF" app
fetch ProjectIgnis/Distribution "$DISTRIBUTION_REF" distribution
fetch ProjectIgnis/CardScripts "${CARDSCRIPTS_REF:-master}" scripts
fetch ProjectIgnis/BabelCDB "${BABELCDB_REF:-master}" cdb

# The app: MASQPro's name, icon, folder and list of source files
git -C app apply "$HERE/edopro-android.patch"
sed -i "s/MASQPRO_VERSION_CODE/$((MAJOR * 10000 + MINOR * 100 + PATCH))/; s/MASQPRO_VERSION_NAME/$NAME/" app/build.gradle
python3 "$HERE/icons.py" "$ROOT/installer/masqpro.ico" app/src/main/res
rmdir app/deps/edopro && ln -s "$ROOT" app/deps/edopro
echo "sdk.dir=$ANDROID_HOME" > app/local.properties
mkdir -p app/libs
curl -fsSL --retry 5 -o app/libs/libWindbot.aar $WINDBOT_URL/libWindbot.aar
curl -fsSL --retry 5 -o windbot.7z $WINDBOT_URL/WindBotIgnite-Resources.7z
lua5.3 app/ci/bin2c.lua distribution/fonts/NotoSansJP-Regular.otf "$ROOT/gframe/CGUITTFont/bundled_font.cpp"

(cd app && "$ANDROID_HOME/ndk/$NDK/ndk-build" -j"$(nproc)")

# The game files, which the app copies to the storage of the phone at the first start
GAME=$ASSETS/defaults
mkdir -p "$GAME"/{config,deck,expansions,lflists,script}
cp -r distribution/{fonts,skin,sound,textures} "$GAME/"
rm -rf "$GAME/textures/Backup"
cp -r distribution/config/languages "$GAME/config/"
rm -rf "$GAME/config/languages/Thai"
cp -r "$HERE"/config/* "$GAME/config/"
cp cdb/cards.cdb "$GAME/expansions/"
cp -r scripts/*.lua scripts/{goat,official,pre-errata,pre-release,rush,skill,unofficial} "$GAME/script/"
cp "$ROOT/ocgcore/seats.lua" "$ROOT/ocgcore/seat_rules.lua" "$GAME/script/"
cp "$ROOT/lflists/Domain.lflist.conf" "$GAME/lflists/"
7z x -y -o"$GAME" windbot.7z > /dev/null
find "$GAME" \( -name 'COPYING*' -o -name 'LICENSE*' \) ! -name '*.txt' -exec mv {} {}.txt \;
cp "$ROOT/COPYING" "$GAME/COPYING.txt"
cp "$ROOT/LICENSE" "$GAME/LICENSE.txt"
cp app/libs/armeabi-v7a/libocgcore.so "$GAME/libocgcorev7.so"
cp app/libs/arm64-v8a/libocgcore.so "$GAME/libocgcorev8.so"
cp app/libs/x86/libocgcore.so "$GAME/libocgcorex86.so"
touch "$GAME/.nomedia"

# After an update of the app, only these are copied again; the settings of the player stay.
cp -r "$GAME" "$ASSETS/update"
(cd "$ASSETS/update" && rm -rf config/system.conf deck fonts skin sound textures script/*/)
list() { # <folder> <list of folders> <list of everything>
	(cd "$ASSETS/$1" && find . ! -path . -type d | sed 's|^\./||' > "../$2.txt" && find . ! -path . | sed 's|^\./||' > "../$3.txt")
}
list defaults index filelist
list update indexu filelistu

(cd app && ./gradlew --no-daemon assembleRelease)

# Signing. Players can only update to an APK that has the same key as the one they have.
KEY=${ANDROID_KEYSTORE:-} OUT=$WORK/MASQPro.apk
if [[ -z $KEY ]]; then
	echo 'No ANDROID_KEYSTORE: signing with a throwaway key. This APK is for tests, not for players.'
	KEY=$WORK/throwaway.jks OUT=$WORK/MASQPro-test.apk ANDROID_KEYSTORE_PASSWORD=throwaway
	[[ -f $KEY ]] || keytool -genkeypair -keystore "$KEY" -storepass throwaway -alias test -keyalg RSA -keysize 2048 -validity 10000 -dname CN=Test
fi
export ANDROID_KEYSTORE_PASSWORD
TOOLS=$ANDROID_HOME/build-tools/$BUILD_TOOLS
"$TOOLS/zipalign" -f -P 16 4 app/build/outputs/apk/release/MASQPro-release-unsigned.apk aligned.apk
"$TOOLS/apksigner" sign --ks "$KEY" --ks-pass env:ANDROID_KEYSTORE_PASSWORD --v4-signing-enabled false --out "$OUT" aligned.apk
rm aligned.apk
"$TOOLS/apksigner" verify --print-certs "$OUT"
"$TOOLS/aapt2" dump badging "$OUT" | grep -E "^package|^application-label:|^native-code"
md5sum "$OUT"

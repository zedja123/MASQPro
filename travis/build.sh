#!/usr/bin/env bash

set -euo pipefail

PICS_URL=${PICS_URL:-""}
FIELDS_URL=${FIELDS_URL:-""}
COVERS_URL=${COVERS_URL:-""}
DISCORD_APP_ID=${DISCORD_APP_ID:-""}
UPDATE_URL=${UPDATE_URL:-""}
ARCH=${ARCH:-"x64"}
TARGET_OS=${TARGET_OS:-""}
VCPKG_TRIPLET=${VCPKG_TRIPLET:-""}
EXTRA_CFLAGS=${EXTRA_CFLAGS:-""}
# STATIC_CORE=1 builds MASQPro, with the core inside, instead of ygoprodll, which looks for a core in the repositories.
STATIC_CORE=${STATIC_CORE:-""}
CORE_FLAG="--no-core=true"
PROJECT="ygoprodll"
if [[ -n "$STATIC_CORE" ]]; then
	CORE_FLAG=""
	PROJECT="ygopro"
fi
BUNDLED_FONT=""
if [[ -f "NotoSansJP-Regular.otf" ]]; then
	BUNDLED_FONT="--bundled-font=NotoSansJP-Regular.otf"
fi
# premake puts each value between quotes by itself: another pair around it doesn't compile.
# Only an empty value is written as "".
DEFAULTS=(
	"--pics=${PICS_URL:-\"\"}"
	"--fields=${FIELDS_URL:-\"\"}"
	"--covers=${COVERS_URL:-\"\"}"
	"--discord=${DISCORD_APP_ID:-\"\"}"
	"--update-url=${UPDATE_URL:-\"\"}"
)
# NO_UPDATES=1 leaves the updater out.
if [[ -n "${NO_UPDATES:-""}" ]]; then
	unset 'DEFAULTS[4]'
fi

if [[ "$TRAVIS_OS_NAME" == "windows" ]]; then
	if [[ -z "${VS_GEN:-""}" ]]; then
		./premake5 vs2017 $BUNDLED_FONT --no-core=true --oldwindows=true --sound=miniaudio,sfml --no-joystick=true "${DEFAULTS[@]}"
		msbuild.exe -m -p:Configuration=$BUILD_CONFIG -p:Platform=Win32 ./build/ygo.sln -t:ygoprodll -verbosity:minimal -p:EchoOff=true
	else
		./premake5 $VS_GEN $BUNDLED_FONT --no-core=true --sound=miniaudio,sfml --no-joystick=true "${DEFAULTS[@]}"
		msbuild.exe -m -p:Configuration=$BUILD_CONFIG -p:Platform=Win32 ./build/ygo.sln -t:ygoprodll -verbosity:minimal -p:EchoOff=true
	fi
	exit 0
fi
PREMAKE_FLAGS=""
SOUND_BACKEND="sfml"
if [[ -n "${ARCH:-""}" ]]; then
	PREMAKE_FLAGS=" --architecture=$ARCH"
fi
if [[ -n "${TARGET_OS:-""}" ]]; then
	PREMAKE_FLAGS="$PREMAKE_FLAGS --os=$TARGET_OS"
fi
if [[ -n "${VCPKG_TRIPLET:-""}" ]]; then
	PREMAKE_FLAGS="$PREMAKE_FLAGS --vcpkg-triplet=$VCPKG_TRIPLET"
fi
if [[ "$TARGET_OS" == "windows" ]]; then
	SOUND_BACKEND="miniaudio,sfml"
	if [[ -n "${EXTRA_CFLAGS:-""}" ]]; then
		PREMAKE_FLAGS="$PREMAKE_FLAGS --oldwindows=true"
	fi
fi
if [[ "$TARGET_OS" != "windows" ]]; then
	PREMAKE_FLAGS="$PREMAKE_FLAGS --no-direct3d"
fi
if [[ "$TARGET_OS" == "ios" ]]; then
	SOUND_BACKEND="miniaudio"
fi
./premake5 gmake2 $PREMAKE_FLAGS $BUNDLED_FONT $CORE_FLAG --vcpkg-root=$VCPKG_ROOT --sound=$SOUND_BACKEND --no-joystick=true "${DEFAULTS[@]}"
PROCS=""
if [[ "$TRAVIS_OS_NAME" == "macosx" ]]; then
    PROCS=$(sysctl -n hw.ncpu)
else
    PROCS=$(nproc)
fi
MAKE_FLAGS=""
if [[ -n "${EXTRA_CFLAGS:-""}" ]]; then
	MAKE_FLAGS="CFLAGS=${EXTRA_CFLAGS} CPPFLAGS=${EXTRA_CFLAGS}"
fi
if [[ "$TARGET_OS" == "windows" ]]; then
	MAKE_FLAGS="${MAKE_FLAGS} RESCOMP=i686-w64-mingw32-windres"
fi
if [[ "$TRAVIS_OS_NAME" == "linux" ]]; then
    make $MAKE_FLAGS -Cbuild -j$PROCS config="${BUILD_CONFIG}_${ARCH}" $PROJECT
fi
if [[ "$TRAVIS_OS_NAME" == "macosx" ]]; then
    AR=ar make $MAKE_FLAGS -Cbuild -j$PROCS config="${BUILD_CONFIG}_${ARCH}" $PROJECT
fi

#!/usr/bin/env bash
# package.sh <folder with the files of the game> <MASQPro program> <output folder>
# Makes MASQPro-linux.deb and MASQPro-linux.AppImage, and MASQPro-linux.zip, which the automatic update extracts over
# the folder of the game. APPIMAGETOOL is the path of appimagetool.
set -euo pipefail
GAME=$1 PROGRAM=$2 OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$HERE/../..
VERSION=$(cat "$GAME/version.txt")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$OUT"

fill() { # <root of the package>
	mkdir -p "$1/usr/lib/masqpro" "$1/usr/share/applications" "$1/usr/share/icons/hicolor/256x256/apps" "$1/usr/share/doc/masqpro"
	cp -r "$GAME" "$1/usr/lib/masqpro/game"
	install -m 755 "$PROGRAM" "$1/usr/lib/masqpro/game/MASQPro"
	# Otherwise the first start asks about the experimental Wayland backend.
	echo 'useWayland = 0' >> "$1/usr/lib/masqpro/game/config/system.conf"
	install -m 755 "$HERE/masqpro.sh" "$1/usr/lib/masqpro/masqpro.sh"
	cp "$HERE/masqpro.desktop" "$1/usr/share/applications/"
	cp "$HERE/../masqpro.png" "$1/usr/share/icons/hicolor/256x256/apps/masqpro.png"
	cat "$ROOT/COPYING" "$ROOT/LICENSE" > "$1/usr/share/doc/masqpro/copyright"
	find "$1" -type d -exec chmod 755 {} +
	find "$1" -type f ! -perm -u+x -exec chmod 644 {} +
}

# version.txt must stay out of the update: the launcher of 1.0.18 would put its own, older program back.
mkdir -p "$WORK/update/script" "$WORK/update/lflists"
install -m 755 "$PROGRAM" "$WORK/update/MASQPro"
cp "$ROOT/ocgcore/seats.lua" "$ROOT/ocgcore/seat_rules.lua" "$WORK/update/script/"
cp "$ROOT/lflists/Domain.lflist.conf" "$WORK/update/lflists/"
echo "${VERSION%%-*}" > "$WORK/update/updated.txt"
rm -f "$OUT/MASQPro-linux.zip"
(cd "$WORK/update" && zip -qr - .) > "$OUT/MASQPro-linux.zip"

fill "$WORK/deb"
mkdir -p "$WORK/deb/usr/games" "$WORK/deb/DEBIAN"
ln -s ../lib/masqpro/masqpro.sh "$WORK/deb/usr/games/masqpro"
sed -i 's|^Exec=.*|Exec=/usr/games/masqpro|' "$WORK/deb/usr/share/applications/masqpro.desktop"
cat > "$WORK/deb/DEBIAN/control" <<EOF
Package: masqpro
Version: ${VERSION%%-*}
Architecture: amd64
Section: games
Priority: optional
Maintainer: zedja123 <zedja123@users.noreply.github.com>
Homepage: https://github.com/zedja123/MASQPro
Installed-Size: $(du -sk "$WORK/deb/usr" | cut -f1)
Depends: libc6 (>= 2.27), libgl1, libx11-6, xdg-utils
Recommends: mono-runtime, libmono-system-core4.0-cil, libmono-system-data4.0-cil, libmono-system-runtime-serialization4.0-cil, libmono-system-xml4.0-cil, libsqlite3-0
Description: Duel simulator with custom cards, Domain and Genesys
 MASQPro is a fork of EDOPro. The recommended packages run the computer opponent.
EOF
dpkg-deb --root-owner-group -Zxz --build "$WORK/deb" "$OUT/MASQPro-linux.deb"

fill "$WORK/AppDir"
ln -s usr/lib/masqpro/masqpro.sh "$WORK/AppDir/AppRun"
cp "$HERE/masqpro.desktop" "$HERE/../masqpro.png" "$WORK/AppDir/"
ARCH=x86_64 VERSION=${VERSION%%-*} "$APPIMAGETOOL" --appimage-extract-and-run --no-appstream "$WORK/AppDir" "$OUT/MASQPro-linux.AppImage"

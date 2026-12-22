#!/usr/bin/env bash

set -euxo pipefail

EXTRACT_ZIP="$PWD/travis/extract-zip.sh"
mkdir -p "$VCPKG_ROOT"
cd "$VCPKG_ROOT"
curl --retry 5 --connect-timeout 30 --location --remote-header-name --output installed.zip $VCPKG_CACHE_ZIP_URL
"$EXTRACT_ZIP" installed.zip
if [[ "$TRAVIS_OS_NAME" == "windows" ]]; then
	mkdir ports
	mkdir triplets
	mkdir triplets/community
	./vcpkg.exe integrate install
fi

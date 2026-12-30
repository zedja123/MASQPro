#!/bin/bash
# The steps of .github/workflows/release.yml:
#   release.sh check                    the version is new and has a text, and the approval step is set up
#   release.sh collect <parts> <files>  puts the files of the builds together
#   release.sh sign <files>             signs the APK
#   release.sh publish <files>          creates the release, compares every file, publishes it
#   release.sh updates                  offers the release to the players (updates/*.json)
# Each step can run again after a failure. A published release is never changed.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=${GITHUB_REPOSITORY:-zedja123/MASQPro}
# The signature that every APK of MASQPro has. With another one, players can't install the update.
CERTIFICATE=040f2256ce48ad3b7e5641670f85578dc3687cda8f4a193d98ba87f23f13c085
# The README, the website and the updates link to these names.
FILES=(MASQProSetup.exe MASQPro.zip MASQPro-linux.deb MASQPro-linux.AppImage MASQPro-linux.zip
       MASQPro-macos.dmg MASQPro-macos.zip MASQPro-ios.ipa MASQPro.apk)
fail() { echo "::error::$*"; exit 1; }
version() { for part in MAJOR MINOR PATCH; do sed -n "s/^#define EDOPRO_VERSION_$part //p" gframe/config.h; done | paste -sd.; }
# Drafts are only in the list of releases, not under their tag.
releases() { gh api "repos/$REPO/releases?per_page=100"; }
check_files() {
  (( $(find "$1" -type f | wc -l) == ${#FILES[@]} )) || fail "Not ${#FILES[@]} files: $(ls "$1")"
  local file
  for file in "${FILES[@]}"; do [[ -s $1/$file ]] || fail "$file is missing"; done
}

case ${1:-} in
check)
  version=$(version)
  [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "No version in gframe/config.h"
  echo "version=$version" >> "$GITHUB_OUTPUT"
  echo "MASQPro $version, $GITHUB_SHA"
  [[ $PUBLISH == true ]] || { echo "A rehearsal: nothing will be published."; exit 0; }
  [[ $GITHUB_REF == refs/heads/master ]] || fail "Only master is published"
  [[ -s docs/releases/$version.md ]] || fail "docs/releases/$version.md, the text of the release, is missing"
  # A tag that already exists would keep its own commit.
  ! gh api "repos/$REPO/git/ref/tags/$version" > /dev/null 2>&1 || fail "$version is already there: raise the version"
  # GitHub creates a missing environment by itself, without any approval.
  gh api "repos/$REPO/environments/release" --jq '.protection_rules[].type' | grep -x required_reviewers > /dev/null ||
    fail "The environment \"release\" has no required reviewer. See docs/releases/README.md"
  ;;
collect)
  mkdir -p "$3"
  cp "$2"/MASQPro-release/MASQPro.zip "$2"/windows/MASQProSetup.exe "$2"/linux/MASQPro-linux.* \
     "$2"/macos/MASQPro-macos.* "$2"/ios/MASQPro-ios.ipa "$3"
  cp "$2"/MASQPro-android/*.apk "$3/MASQPro.apk"
  check_files "$3"
  {
    echo "## MASQPro $VERSION"
    echo "Commit $GITHUB_SHA. The APK gets its signature after the approval."
    echo '```'
    (cd "$3" && sha256sum -- *)
    echo '```'
    if [[ -f docs/releases/$VERSION.md ]]; then cat "docs/releases/$VERSION.md"; fi
  } | tee -a "$GITHUB_STEP_SUMMARY"
  ;;
sign)
  [[ -n ${KEY:-} && -n ${ANDROID_KEYSTORE_PASSWORD:-} ]] || fail "The secrets of the signing key are missing. See docs/releases/README.md"
  tools=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)
  key=$(mktemp)
  trap 'rm -f "$key"' EXIT
  base64 -di <<< "$KEY" > "$key"
  "$tools/apksigner" sign --ks "$key" --ks-key-alias masqpro --ks-pass env:ANDROID_KEYSTORE_PASSWORD "$2/MASQPro.apk"
  rm -f "$2"/*.idsig
  # No "grep -q": it stops reading early, which pipefail takes for a failure.
  "$tools/apksigner" verify --print-certs "$2/MASQPro.apk" | grep "$CERTIFICATE" > /dev/null || fail "Not the signature of MASQPro"
  "$tools/aapt2" dump badging "$2/MASQPro.apk" | grep "versionName='$VERSION'" > /dev/null || fail "Not the APK of $VERSION"
  echo "MASQPro.apk is signed"
  ;;
publish)
  check_files "$2"
  if [[ $(releases | jq -r --arg v "$VERSION" '.[] | select(.tag_name == $v and .draft == false) | .id') ]]; then
    echo "$VERSION is already published"
    exit 0
  fi
  # What an earlier try left.
  for id in $(releases | jq -r --arg v "$VERSION" '.[] | select(.tag_name == $v and .draft) | .id'); do
    gh api -X DELETE "repos/$REPO/releases/$id"
  done
  # The title of the release is the codename of the version.
  title=$(sed -n 's/^#define EDOPRO_VERSION_CODENAME "\(.*\)"\r\{0,1\}$/\1/p' gframe/config.h)
  id=$(jq -n --arg v "$VERSION" --arg title "${title:-$VERSION}" --arg sha "$GITHUB_SHA" --rawfile text "docs/releases/$VERSION.md" \
         '{tag_name: $v, target_commitish: $sha, name: $title, body: $text, draft: true}' |
       gh api -X POST "repos/$REPO/releases" --input - --jq .id)
  for file in "${FILES[@]}"; do
    curl -fsS -X POST -H @- -H 'Content-Type: application/octet-stream' -T "$2/$file" \
      "https://uploads.github.com/repos/$REPO/releases/$id/assets?name=$file" <<< "Authorization: Bearer $GH_TOKEN" | jq -r .name
  done
  # The size is not enough: a damaged file once had the right one.
  for try in 1 2 3 4 5 6; do
    if diff <(cd "$2" && sha256sum -- * | awk '{print $2, "sha256:" $1}' | sort) \
            <(gh api "repos/$REPO/releases/$id/assets?per_page=100" --jq '.[] | "\(.name) \(.digest)"' | sort); then
      gh api -X PATCH "repos/$REPO/releases/$id" -F draft=false -f make_latest=true --jq .html_url
      exit 0
    fi
    sleep ${WAIT:-10}
  done
  fail "The files on GitHub are not the ones that were tested. The release stays a draft."
  ;;
updates)
  git fetch -q origin master
  git checkout -q -B lists origin/master
  python3 tools/updates.py "$VERSION"
  if ! git diff --quiet; then
    git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
      commit -qm "Automatic update to version $VERSION" updates
    git push -q origin lists:master
  fi
  # GitHub Pages does not notice a push made by a workflow.
  gh api -X POST "repos/$REPO/pages/builds" --jq .status
  for try in $(seq 40); do
    old=
    for list in updates/update*.json; do
      curl -fsS "https://zedja123.github.io/MASQPro/$list?$RANDOM" | cmp -s - "$list" || old+=" $list"
    done
    [[ -n $old ]] || { echo "Players are offered $VERSION"; exit 0; }
    sleep 30
  done
  fail "GitHub Pages still serves the earlier lists:$old. Run this job again later."
  ;;
*)
  sed -n '2,8p' "$0"
  exit 1
  ;;
esac

#!/usr/bin/env bash
# Builds the OmaFilee engine archive: Filee's command line at the commit pinned in filee.lock.json, without the
# desktop app, plus the two small helpers Filee bundles (7-Zip and rhwp) and the catalogue the plugin reads.
#
#   engine/build.sh <output folder>
#
# Needs git, curl, tar, zstd, python3 and the .NET SDK named in filee.lock.json. Prints the archive's name, size and
# SHA-256; those three go into ../engine.lock.json. Nothing here runs on a user's machine.
set -euo pipefail

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
out="$(mkdir -p -- "${1:?usage: engine/build.sh <output folder>}" && cd -- "$1" && pwd -P)"
lock="$here/filee.lock.json"
field() { python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$lock" "$1"; }

repository="$(field repository)"
commit="$(field commit)"
engine_id="$(field engineId)"
sdk="$(field sdk)"

# Filee's source is built only at a full commit SHA, never a branch or tag that could move after review.
if [[ ! "$commit" =~ ^[0-9a-f]{40}$ ]]; then
  echo "engine/build.sh: commit in filee.lock.json must be a full 40-character SHA, not '$commit'" >&2
  exit 1
fi

case "$(uname -m)" in
  x86_64) rid=linux-x64 ;;
  aarch64) rid=linux-arm64 ;;
  *) echo "engine/build.sh: unsupported machine $(uname -m)" >&2; exit 1 ;;
esac

export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1

work="$out/work"
mkdir -p -- "$work"
# Every dotnet command runs in $work, whose global.json pins the exact SDK:
# a machine may have newer ones installed beside it, and dotnet picks the
# newest unless told otherwise.
printf '{ "sdk": { "version": "%s", "rollForward": "disable" } }\n' "$sdk" > "$work/global.json"
cd -- "$work"
if [[ "$(dotnet --version)" != "$sdk" ]]; then
  echo "engine/build.sh: needs .NET SDK $sdk installed (found: $(dotnet --list-sdks | tr '\n' ' '))" >&2
  exit 1
fi

source="$work/filee"
stage="$work/omafilee-engine-$engine_id"
rm -rf -- "$stage" "$work/catalog"

# Everything built from Filee's source. Run only from the pinned checkout below.
build_from_source() {
  # The command line only: no desktop app, no debug symbols, no API documentation, English resources.
  dotnet publish "$source/src/Filee.Cli/Filee.Cli.csproj" -c Release -r "$rid" --self-contained true \
    -p:FileeRelease=true -p:PublishReadyToRun=false -p:DebugType=none -p:GenerateDocumentationFile=false \
    -p:SatelliteResourceLanguages=en -o "$stage"
  # Debugger support and the crash dumper: never used by a converter the plugin starts and stops.
  rm -f -- "$stage"/libmscordaccore.so "$stage"/libmscordbi.so "$stage"/createdump "$stage"/*.pdb "$stage"/*.xml

  # 7-Zip and rhwp, as Filee's own packages carry them: pinned by SHA-256 in Filee's engines.json.
  python3 -I "$here/fetch-bundled.py" "$source/src/Filee.Engines/Infrastructure/engines.json" "$rid" "$work/downloads" "$stage/engines"

  dotnet build "$here/catalog/Catalog.csproj" -c Release -p:FileeSource="$source" -o "$work/catalog"
  "$work/catalog/omafilee-catalog" "$engine_id" "$stage/catalog.json"

  cp -- "$source/LICENSE" "$stage/FILEE-LICENSE.txt"
  cp -- "$source/THIRD-PARTY-NOTICES.md" "$stage/THIRD-PARTY-NOTICES.md"
  printf '%s\n' "$engine_id" > "$stage/ENGINE-ID"
}

# Filee's source, at exactly the commit pinned here and in filee.lock.json. The hash is written out in full in
# the checkout itself, so this script can't build a branch or tag that moved after review; keep the two equal.
if [[ "$commit" != aee96c3d04f452ccbd5ba4192f579b08c34d9e20 ]]; then
  echo "engine/build.sh: filee.lock.json names $commit; update the commit pinned in this script to match" >&2
  exit 1
fi
if [[ ! -d "$source/.git" ]]; then
  git init --quiet "$source"
  git -C "$source" remote add origin "$repository"
fi
git -C "$source" fetch --quiet --depth 1 origin aee96c3d04f452ccbd5ba4192f579b08c34d9e20
git -C "$source" -c advice.detachedHead=false checkout --quiet --force --detach aee96c3d04f452ccbd5ba4192f579b08c34d9e20 \
  && [[ "$(git -C "$source" rev-parse HEAD)" == "$commit" ]] \
  && build_from_source
# A failure inside an && chain doesn't stop the script under set -e: check the build happened.
if [[ ! -s "$stage/catalog.json" ]]; then
  echo "engine/build.sh: the build from Filee's pinned source did not complete" >&2
  exit 1
fi

# Fixed order, owners and times. (The bytes still vary with the build machine and folder, so engine.lock.json
# always names the exact archive the Engine workflow published.)
archive="$out/omafilee-engine-$engine_id-$rid.tar.zst"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime='2026-01-01 00:00:00Z' \
  -C "$work" -cf - "omafilee-engine-$engine_id" | zstd -19 -T0 --quiet --force -o "$archive"

printf 'archive  %s\nsize     %s\nsha256   %s\n' "$(basename -- "$archive")" "$(stat -c %s -- "$archive")" \
  "$(sha256sum -- "$archive" | cut -d' ' -f1)"

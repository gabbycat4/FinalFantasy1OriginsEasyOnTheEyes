#!/usr/bin/env bash
# Builds "Final Fantasy I Origins - Easy on the Eyes" as an AppImage on this PC.
#
# bash tools/release/make_appimage.sh
#
# Runs scripts/package_release.sh, which builds the game from scratch in a new folder
# (build-package-<version>-<date>, can be deleted afterwards), starts the game once by
# itself to tune the build, and checks the result. It needs your disc (game.toml).
# The AppImage ends up in dist/, and a copy with its .sha256 in this folder.
set -euo pipefail
cd "$(dirname "$0")/../.."
version=$(tr -d '[:space:]' < VERSION)
name="FF1-Origins-Easy-on-the-Eyes-v${version}-linux-x86_64.AppImage"
scripts/package_release.sh --channel public --platform linux --allow-dirty \
    --work-dir "build-package-${version}-$(date +%Y%m%d-%H%M%S)"
cp "dist/$name" "dist/$name.sha256" .
echo "Done: $name"

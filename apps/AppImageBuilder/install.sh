#!/usr/bin/env bash
# Adds "Recomp AppImage Builder" to the applications menu (for this user only).
#   bash install.sh
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
chmod +x "$HERE/recomp_appimage_builder.py"
mkdir -p ~/.local/share/applications
cat > ~/.local/share/applications/recomp-appimage-builder.desktop <<EOF
[Desktop Entry]
Type=Application
Name=Recomp AppImage Builder
Comment=Build the AppImage of a recomp project (tools/release/make_appimage.sh) and copy it for Warpinator
Exec=python3 "$HERE/recomp_appimage_builder.py"
Icon=package-x-generic
Terminal=false
Categories=Development;
EOF
update-desktop-database ~/.local/share/applications 2>/dev/null || true
echo "Installed: look for 'Recomp AppImage Builder' in the menu (or run: python3 $HERE/recomp_appimage_builder.py)"

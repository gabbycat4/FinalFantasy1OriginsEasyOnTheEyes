#!/usr/bin/env bash
# Adds Recomp Save Mover to the KDE menu.   bash install.sh   (once)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
APPS="$HOME/.local/share/applications"
if ! python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null; then
    echo "GTK for Python is missing; installing it (asks for your password once):"
    sudo pacman -S --needed --noconfirm python-gobject gtk3
fi
mkdir -p "$APPS"
cat > "$APPS/recomp-save-mover.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Recomp Save Mover
Comment=Copy your saves between the Projects folder and the AppImage
Exec=python3 "$HERE/recomp_save_mover.py"
Icon=document-save-as
Terminal=false
Categories=Game;Utility;
DESK
update-desktop-database "$APPS" 2>/dev/null || true
kbuildsycoca6 >/dev/null 2>&1 || true
echo "Installed. Start 'Recomp Save Mover' from the menu."

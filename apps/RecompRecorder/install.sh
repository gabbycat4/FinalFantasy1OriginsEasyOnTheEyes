#!/usr/bin/env bash
# Installs Recomp Recorder for this user and adds it to the KDE menu.
#   bash install.sh          (once; run it again after Claude gives you a newer version)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DEST="$HOME/.local/share/recomp-recorder"
APPS="$HOME/.local/share/applications"

if ! python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null; then
    echo "GTK for Python is missing; installing it (asks for your password once):"
    sudo pacman -S --needed --noconfirm python-gobject gtk3
fi

missing=()
command -v gpu-screen-recorder >/dev/null || missing+=(gpu-screen-recorder)
command -v spectacle >/dev/null || missing+=(spectacle)
if [ ${#missing[@]} -gt 0 ]; then
    echo
    echo "Optional, for video and screenshots: ${missing[*]}"
    read -r -p "Install them now? [Y/n] " ans
    if [[ ! "$ans" =~ ^[Nn] ]]; then
        sudo pacman -S --needed --noconfirm "${missing[@]}" || \
            echo "Could not install with pacman (gpu-screen-recorder may need: paru -S gpu-screen-recorder). The app works without it."
    fi
fi

mkdir -p "$DEST" "$APPS" "$HOME/Projects/RecompRuns"
cp "$HERE/recomp_recorder.py" "$HERE/README.md" "$DEST/"
chmod +x "$DEST/recomp_recorder.py"

cat > "$APPS/recomp-recorder.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Recomp Recorder
Comment=Play a recomp and record the logs, timing and marks for Claude
Exec=python3 "$DEST/recomp_recorder.py"
Icon=media-record
Terminal=false
Categories=Game;Development;
DESK

cat > "$APPS/recomp-recorder-mark.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Recomp Recorder - Mark moment
Comment=Mark the moment in the game that is being recorded (bind this to a key)
Exec=python3 "$DEST/recomp_recorder.py" --mark
Icon=flag
Terminal=false
NoDisplay=false
Categories=Game;Development;
DESK

update-desktop-database "$APPS" 2>/dev/null || true
kbuildsycoca6 >/dev/null 2>&1 || true
echo
echo "Installed. Start 'Recomp Recorder' from the menu."
echo "Runs are saved in $HOME/Projects/RecompRuns"
echo
echo "Hotkey for Mark moment (recommended, works while the game is fullscreen):"
echo "  System Settings > Keyboard > Shortcuts > Add New > Application..."
echo "  pick 'Recomp Recorder - Mark moment' and give it a key, e.g. Pause or Meta+M."

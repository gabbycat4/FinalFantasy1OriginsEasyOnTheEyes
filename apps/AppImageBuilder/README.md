# Recomp AppImage Builder

One window to build the AppImage of any recomp project and get it to the plasma PC.

## Set up once
```
bash ~/Projects/AppImageBuilder/install.sh
```
It then appears in the menu as **Recomp AppImage Builder**.

## Use
1. **Project**: every folder in `~/Projects` with `tools/release/make_appimage.sh` is listed
   (Other folder... for one elsewhere). The box below shows what that project's script does and needs.
2. **Build the game first**: e.g. `python3 tools/lunar_generate.py build` (guessed, editable, remembered
   per project). Leave it off/empty for projects whose script builds the game itself (BOS, DuckTales, WotES, SawGod).
3. **Copy it to**: the send folder (default `~/Projects/PlasmaTVtest/to-plasma`) - drag from there in Warpinator.
4. **Build AppImage**. The log shows everything; Stop ends it.

Older AppImages in the project folder are moved to `old-appimages/<date>/` (never deleted), because
the project scripts refuse to overwrite an existing one.

## A new project
The builder needs `tools/release/make_appimage.sh` in the project: copy one from the closest project
(Vay/Lunar for Sega CD, WotES for Genesis, BOS/DuckTales for NES) and adjust its names and checks.
The release rules (no ROM/BIOS/disc/saves/logs inside) live in that script.

## Terminal
```
python3 recomp_appimage_builder.py --cli ~/Projects/LunarEternalBlueRecomp --build --send ~/Projects/PlasmaTVtest/to-plasma
```

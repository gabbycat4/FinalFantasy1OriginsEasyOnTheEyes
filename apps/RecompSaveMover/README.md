# Recomp Save Mover

Copies your saves between the test build (the project folder) and the AppImage, in either direction.

The same game keeps two separate sets of saves: the test build in `saves/` inside the project, the AppImage in
`~/.local/share/FF1-Origins-Easy-on-the-Eyes/saves`. This program shows both side by side with their dates.

1. Install once: `bash install.sh`. It then appears in the menu.
2. Pick the game. Tick the saves you want.
3. Press **Copy Projects -> AppImage** or the other way round.

Nothing is ever deleted. Every file that is about to be replaced goes to `backups/` first, and **Undo last copy** brings it back.
It won't copy while the game is running. Save states only load in a build that made them or one that is very similar;
memory card saves work everywhere.

It looks for projects in `~/Projects`, with the folder name `FF1OriginsRecomp`. For any other place use **Other folder...**.

Terminal: `python3 recomp_save_mover.py --list`

# Helper apps

Three small programs that were used to make this port, for people who **build it from source**. You don't need them to play.
They know a few of my other recomps too, so you'll see those names in the lists.

| App | What it's for |
|---|---|
| [**Recomp Save Mover**](RecompSaveMover) | Copies saves between your own build and the AppImage, with backups and an undo |
| [**Recomp AppImage Builder**](AppImageBuilder) | One window that builds the AppImage and copies it wherever you like |
| [**Recomp Recorder**](RecompRecorder) | Plays the game and records its logs, picture timing, notes and "something looked wrong here" marks in one folder |

They need Python 3 and GTK 3 for Python (`python-gobject` and `gtk3` on Arch, `python3-gi` and `gir1.2-gtk-3.0` on Debian and Ubuntu).
Run `bash install.sh` in an app's folder to add it to your menu, or start the `.py` file directly. The install scripts for the
Save Mover and the Recorder use `pacman` if something is missing; on other systems install the packages above first.

The apps expect your projects in `~/Projects`. The Recorder's folder of results contains details about your PC (its name, processor,
graphics card and screens). Look through it before you share it.

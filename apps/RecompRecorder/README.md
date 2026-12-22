# Recomp Recorder

One window on the main PC: pick a game project, press **Play & record**, play, and every log
Claude needs ends up in one folder. Start a new chat, paste the note, done. No terminal
commands after the install.

## Install once
In Dolphin, right-click inside `~/Projects/RecompRecorder` -> **Open Terminal Here**, type
`bash install.sh` and press Enter. It installs GTK for Python if missing and offers
`gpu-screen-recorder` (video) and `spectacle` (screenshots). Then start **Recomp Recorder**
from the menu.

Recommended: give **Mark moment** a key so you can mark while the game is fullscreen:
System Settings -> Keyboard -> Shortcuts -> Add New -> Application... -> "Recomp Recorder -
Mark moment" -> pick a key (Pause or Meta+M).

## Each test
1. **Game project**: your games are at the top (Final Fantasy I, Albert Odyssey, Mystic Quest, Lagoon, Double Dragon II, Ninja
   Gaiden II, Blades of Steel, Yo! Noid, Contra, Lunar EB, Vay, Warriors of the Eternal Sun ...).
2. **Program**: the playable build is preselected (e.g. `build-port/...`, `build-play/...`,
   `build/native/runtime/...`, or the AppImage). A red line means the source changed after
   that build - rebuild first if you want that change.
3. **Command**: filled in with the game's timing log switched on. When Claude gives you a
   command, paste it here exactly as written - a folder or `cd` line on top and
   `> run.log 2>&1` at the end are handled. It is remembered per game; **Default command**
   puts the standard one back.
4. **Play & record**. When something looks wrong press **Mark moment** (or your hotkey).
5. Close the game normally. Type what you saw in "What did you see?", press
   **Copy note for Claude** and paste it into a new chat (with the folder connected).

## What a run folder holds (`~/Projects/RecompRuns/<Game>-<date_time>/`)
- `game.log` - everything the game printed, each line with the seconds since start
- `markers.txt` - your marks on the same clock, plus `mark-NN.png` screenshots
- `info.txt` - build (path, date, SHA-256, git commit, uncommitted files), this PC (CPU, GPU,
  kernel, KDE, Wayland/X11, screen modes and VRR, power profile, sched_ext), exit code/crash
- `summary.txt` - a quick look: exit, marks, frame-time numbers, important lines
- `command.txt` - the exact command, to repeat the run
- the game's own timing files (`frame_timing.csv`, `pacing.log`, `tv_frames.csv`, ...)
- `written/` - copies of any file the game wrote in its folders during the run
  (e.g. `glide-bone.csv`, `last_run_report.json`, config)
- `coredump.txt` - if it crashed (from systemd-coredump)
- `notes.txt` - what you typed
- video: `clips/` (the 30 s before each mark) or `video.mp4` (whole run), if switched on

It is the same layout as the plasma PC's results (game.log, info.txt, notes.txt, timing files),
so both kinds of folders read the same way.

## Video - when to switch it on
- **No video** (default) for stutter/smoothness tests: the timing files measure every frame,
  and a 60 fps recording can't show what happens at 240 Hz anyway.
- **Last 30 s at each Mark** for things you *see*: wrong graphics, flicker, a sprite in the
  wrong place, a glitchy transition. Small files, exactly around the problem.
- **Whole run** only when Claude asks for it (big files).
The first time, KDE asks which screen to share; it remembers the choice.

Settings live in `~/.config/recomp-recorder.json` (e.g. `"capture": "screen"` to record through
KMS instead of the KDE share dialog, `"fps": 120`, `"video_audio": false`).

Terminal (no window):
`python3 recomp_recorder.py --cli ~/Projects/LagoonSNESRecomp [--command "..."] [--video clips]`

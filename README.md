# Final Fantasy I Origins: Easy on the Eyes

A native Linux port of **Final Fantasy I** from *Final Fantasy Origins* (PlayStation, USA, SLUS-01541), built for players who are sensitive to motion blur, flashing, shaking and uneven scrolling.

The game was statically recompiled to native code with [psxrecomp](https://github.com/mstan/psxrecomp), so it runs as a PC program rather than in an emulator. On top of that, this project adds **smooth 240 Hz scrolling**, **gliding townspeople**, **calmer flashes** and a **world-map dash**. Every addition is a switch on the launcher's **Mods** page, with comfortable defaults.

**Linux only, released as an AppImage. You need your own copy of the game disc.**

---

## Features

### Only Final Fantasy I
*Final Fantasy Origins* normally starts at a menu where you choose between FF1 and FF2. This build **boots straight into Final Fantasy I**: no compilation menu, and FF2 isn't part of it. FF2 still exists on your disc, but this project doesn't run or support it.

### Easy on the Eyes (Mods page)

| Switch | Default | What it does |
|---|---|---|
| **Smooth Motion (240 Hz)** | On | Scrolling on the world map, in towns, in dungeons and at the Inn is shown as four even pictures per game step on a 240 Hz display, instead of one picture held for four refreshes. The game itself still runs at its normal 60 steps per second. |
| **Smooth People** | On | Townspeople glide evenly instead of hopping one pixel ten times a second. The party and townspeople move in quarter-pixel steps with the map while you walk, so they no longer wobble against the ground. |
| **Calm Poison Flash** | On | Walking while poisoned no longer darkens the whole screen green on every tile. Instead you get a faint green tint (one tenth of the original strength) that fades in and out smoothly. Scrolling stays smooth during it. |
| **Hide Poison Flash Completely** | Off | No poison flash or tint at all. |
| **Hide Critical Hit Flash** | On | Removes the one-frame white flash over the battle area on a critical hit. The hit, its damage and its sound are unchanged. |

### Gameplay (Mods page)

| Switch | Default | What it does |
|---|---|---|
| **World Map Dash** | On | Hold **Circle** on the world map to run, the same 2-pixels-per-step run the game already has in towns and dungeons. |

Every switch takes effect on the next launch. Turn any of them off to get the original behaviour back. None of them change your saves.

---

## Download and play

1. Download the `.AppImage` from the [Releases](../../releases) page.
2. Make it executable: right-click it, open **Properties → Permissions**, and tick **Allow executing as program**. Or run `chmod +x` on the file in a terminal.
3. Double-click it. When asked, choose your own **Final Fantasy Origins (USA)** disc image (`.cue` + `.bin`).
4. Open the **Mods** page in the launcher to see or change the switches above.

Settings, saves and the Mods page choices are kept in `~/.local/share/` under the app's name, so they survive updates.

**Display:** Smooth Motion was built and tested on a **240 Hz** monitor. On other refresh rates the game still runs, but the smoothing is untested.

**Controller:** any controller SDL recognises. A PS4 controller was used for testing. **Circle** is the run button.

---

## How the smooth 240 Hz picture works

FF1 draws a new picture 60 times a second, and on the world map it scrolls exactly **1 pixel per game step**. On a 240 Hz monitor, each of those pictures normally stays on screen for 4 refreshes and then the whole map jumps a pixel. People who are sensitive to motion see that as judder and smearing. Here's what this project changed, step by step, measuring the game before each change.

**1. A steady display clock.** The framework normally hands finished pictures to the screen "when they're done". That gave uneven timing: 239.8 Hz doesn't divide evenly into 59.94 Hz, so some pictures stayed for 3 refreshes and some for 5. A new **present thread** now owns the screen. It keeps a queue of finished pictures and shows each one at an exact, evenly spaced time on its own clock. A small **phase lock** keeps those times in the middle of a refresh, never on its edge, so jitter can't push two pictures into the same refresh. Pictures are shown about 33 ms later than without it, which is two game steps of buffer.

**2. Taking the picture apart.** We recorded every drawing command the game sends to the PlayStation graphics chip. A field frame turned out to be: clear the screen, about 900 map tiles of 16×16 pixels in two layers, then the party, townspeople and the black border bars. The renderer now keeps a **snapshot after each layer**: map, people, roofs, more people, borders.

**3. Knowing how far the map moved.** Each map tile "votes" for how far it moved since the previous frame, by finding tiles with the same picture. When at least 70% of tiles agree, that's the scroll. A jump, fade or new scene doesn't get a clear majority and counts as a cut, so no in-betweens are made.

**4. Three in-between pictures per step.** Between game step N and N+1, three extra pictures are made. The map layers are slid by ¼, ½ and ¾ of the measured move, while everything else is stacked on top in the right order. The picture is drawn at 4× size internally, so a quarter-pixel is exactly one internal pixel: crisp steps, no blurring. The result is **239.7 pictures per second**, each shown for exactly one refresh.

**5. Fixing the hitches found along the way.**
- **Once-a-second hitch:** the framework's built-in replay recorder hashed all 2 MB of game memory every 60 frames (20–39 ms each time). It's now **off by default** for this game and can still be turned on in the Mods page.
- **Queue too small:** four pictures per step plus the two-step buffer filled the old 8-slot queue and stalled the game. It now has **16 slots**.
- **Upside-down in-betweens:** the first attempt drew them vertically flipped, so walking looked "backwards". Fixed.
- **Wrong slide at the Inn:** a simple "grid offset" guess sometimes aliased large camera jumps into small ones. The tile vote (step 3) replaced it.

**6. Smooth People.** Townspeople move **1 pixel every 6 game steps**: 10 hops a second, which looked like ticking against the gliding map. Each person is now tracked from frame to frame, in world coordinates rather than screen coordinates. Their shown position glides toward their real one at their own walking speed, so a 1-pixel hop becomes six even sixth-of-a-pixel steps. They trail the game by at most one pixel (about 0.1 s) and never overshoot. The party walks 1 pixel per step, so it's never delayed at all.

**7. Calmer flashes.** The poison flash turned out to be a full-screen green box blended 50/50 with the picture, 4 steps on and 12 off. It also forced the map to hitch on every flash. That box is no longer drawn. Instead, the in-between pictures fade a light tint in and out. The critical-hit flash is a single white box over the battle area, which is simply not drawn.

**8. World Map Dash.** The world-map movement code already supports the same "running" flag the towns use. It's just never switched on outside towns. A small per-frame mod switches it on while Circle is held, and only where a step begins, so the party never stops off the grid.

The framework changes are in [`patches/`](patches) (0001–0006). The mod code is in [`src/`](src), and the Mods-page packages are in [`mods/preloaded/packages/`](mods/preloaded/packages). The full measurement diary is in [`notes.txt`](notes.txt).

---

## Building from source

You need Linux, a C/C++ toolchain, CMake, Ninja, Python 3.11+, SDL3, and your own disc.

```bash
git clone --recursive https://github.com/gabbycat4/FinalFantasy1OriginsEasyOnTheEyes.git
cd FinalFantasy1OriginsEasyOnTheEyes
# apply this project's framework patches
for p in patches/*.patch; do patch -d psxrecomp -p1 < "$p"; done
# extract FF1/START.UP from your disc into disc/FF1/ (see psxrecomp/docs/GAME_PROJECT_SETUP.md)
python3 psxrecomp/psxrecomp_cli.py generate --config game.toml --project-root . --disc /path/to/your.cue
python3 psxrecomp/psxrecomp_cli.py rebuild --config game.toml --project-root . --build-dir build-release --no-pgo
./build-release/FF1Origins_Recompiled
```

To make the AppImage: `scripts/package_release.sh --channel public --platform linux --allow-dirty`. The `--allow-dirty` flag is needed because the patches are applied inside the framework folder.

### Windows (unsupported, untested)

There's no Windows release, and none is planned. psxrecomp itself supports Windows builds (see `psxrecomp/docs/GAME_PROJECT_SETUP.md`, which uses the MSYS2 MinGW toolchain), so you're welcome to try building it yourself with the same steps: clone with submodules, apply `patches/`, generate from your disc, then rebuild.

What to expect:
- **Should work the same:** booting straight into FF1, Calm Poison Flash, Hide Critical Hit Flash and World Map Dash. These are plain cross-platform code.
- **Unknown:** Smooth Motion (240 Hz) and Smooth People were built and tuned only on Linux (Wayland). Part of the present thread uses a Linux-specific path and falls back to a different one elsewhere. It may work, it may stay at plain 60 Hz, or it may misbehave. If it does, turn those two switches off on the Mods page.

Please don't open issues asking for a Windows build. If you get it working, notes are welcome.

---

## Legal

You must own *Final Fantasy Origins*. No disc image, game data or BIOS dump is included in this repository or the release. The recompiled game code is generated from your own disc and isn't committed here. Releases run on the bundled, MIT-licensed OpenBIOS.

*Final Fantasy* is a trademark of Square Enix. This is an unofficial fan project, not affiliated with or endorsed by Square Enix or Sony.

## Credits

- [psxrecomp](https://github.com/mstan/psxrecomp): the PlayStation static recompiler and runtime this is built on.
- [recomp-ui](https://github.com/RetroPortingToolKit/recomp-ui) and [Retro Launcher](https://github.com/RetroPortingToolKit/Retro-Launcher): launcher and Mods page.
- OpenBIOS: the free PlayStation BIOS replacement used at runtime.
- Easy-on-the-Eyes work by gabbycat4, with Claude (Anthropic).

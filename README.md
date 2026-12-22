# Final Fantasy I Origins: Easy on the Eyes

**The PlayStation version of Final Fantasy I, rebuilt as a native Linux program for people whose eyes notice everything.**

A 1987 adventure in its 2003 PlayStation clothes, now in widescreen, gliding at 240 pictures a second, with a camera that starts and stops softly, an airship that really flies, and battles that no longer begin with a white flash in your face.

It started with one question: *why does walking across this map hurt my eyes?* The answer turned out to be a chain of small things: uneven frame timing, whole-pixel jumps, sudden stops, hard flashes. Each one was measured in the running game first, then fixed. This page shows how.

**Linux only, released as an AppImage. You need your own copy of the game disc.**

| | |
|---|---|
| **239.7** | pictures a second while scrolling, from a game that draws 60 |
| **¼ pixel** | the size of one step of the map while walking |
| **16:9** | world map, towns, castles, caves and the airship, with more world instead of a stretched picture |
| **0** | changes to the game's story, balance or music, unless you ask for them |

**Jump to:** [Features](#features) · [Download and play](#download-and-play) · [What computer you need](#what-computer-you-need) · [How the tricks work](#how-the-tricks-work) · [Building from source](#building-from-source)

---

## Features

Everything here is a switch. Don't like one? Turn it off, and that part of the game is back to the original.

### Easy on the eyes

| Switch | Default | What it does |
|---|---|---|
| **Smooth Motion (240 Hz)** | On | Four even pictures per game step instead of one picture held for four refreshes: world map, towns, dungeons, the Inn and the airship. |
| **Smooth People** | On | Townspeople glide instead of hopping one pixel ten times a second, and nobody wobbles against the ground. |
| **Gentle Camera** | On | The map picks up speed and slows down softly for walking, dashing and flying. |
| **Still Softening** | On, 40 % | For monitors. No sudden snap to razor sharpness when the picture stops. Not needed on a plasma or tube TV. |
| **Calm Battle Start** | On | The map stands still and fades to black, instead of tearing into stripes under a white flash. |
| **Calm Poison Flash** | On | A faint green tint that fades in and out, instead of the whole screen going dark green on every tile. |
| **Hide Poison Flash Completely** | Off | No tint at all. |
| **Hide Critical Hit Flash** | On | No white flash on a critical hit. The hit, its damage and its sound are unchanged. |

### Widescreen

| Switch | Default | What it does |
|---|---|---|
| **Widescreen 16:9** | On | More of the world at the sides. Turn it off for the original 4:3 picture. |
| **Battles and menus** | Bigger | **Original**: the game's black border all around. **Bigger**: full height, same shape. **Stretched**: the whole screen, about a quarter wider. |

### Gameplay

| Switch | Default | What it does |
|---|---|---|
| **World Map Dash** | On | Hold **Circle** to run on the world map, like in towns. |
| **Battle Speed 2x** | On | Battles run twice as fast, but at normal speed while you choose. The music keeps its own speed. |
| **Fewer Random Battles** | Off | **Half**, **A third** or **None**. Story battles and bosses don't go through this switch. |

### The in-game menu

Press **Share** (Select) or **Ctrl+M**, and the game waits for you. Change random battles, battle speed, the size of battles and menus, the camera and the softening, then carry on playing. Your choices are remembered, and the launcher's **Mods** page always shows the same ones. The other switches are on the Mods page and apply on the next launch.

### Straight into Final Fantasy I

*Final Fantasy Origins* normally starts at a menu where you choose between FF1 and FF2. This build boots straight into FF1. FF2 is still on your disc, but this project doesn't run or support it.

---

## Download and play

1. Download the `.AppImage` from the [Releases](../../releases) page.
2. Make it executable: right-click it, open **Properties → Permissions**, and tick **Allow executing as program**. Or run `chmod +x` on the file in a terminal.
3. Double-click it. When asked, choose your own **Final Fantasy Origins (USA)** disc image (`.cue` + `.bin`).
4. Open the **Mods** page in the launcher to see or change the switches above.

| Key | What it does |
|---|---|
| **Circle** (hold) | Run |
| **Share** or **Ctrl+M** | In-game menu |
| **F7** | Save states: 12 places with pictures and dates, plus **Undo**, the game as it was before the last load |
| **F5** / **Shift+F5** | Quick save / quick load |
| **Tab** (hold) | Fast forward |

Settings and saves are kept in `~/.local/share/` under the app's name, so they survive updates. Save states may stop loading after an update, so save inside the game as well.

**Controller:** any controller SDL recognises. A PS4 controller was used for testing.

---

## What computer you need

It's a PlayStation game, but this is not a light program. It draws 240 pictures a second at four times the original size, and it takes every one of them apart in layers.

| | Tested, runs smoothly | My estimate for a good time |
|---|---|---|
| **Processor** | AMD Ryzen 7 2700 | Ryzen 5 2600, Intel Core i5-10400, or anything newer. Speed per core matters more than the number of cores. |
| **Graphics card** | AMD Radeon RX 6600 | A dedicated card from the last six or seven years |
| **Memory** | 16 GB | 8 GB |
| **Screen** | 1920 × 1080 at 240 Hz | 240 Hz for the full effect. Other refresh rates are untested. |
| **System** | CachyOS (Arch), KDE Plasma, Wayland | 64-bit Linux with **glibc 2.43 or newer** |

**Too slow:** an Intel Core i5-4570 with a Radeon HD 7800. That's a good PC from 2013, and it couldn't keep up.

The middle column is what was really tested. The right column is an educated guess, so if you try something else, I'd love to hear how it went.

**Where the work goes.** The game has 16.7 milliseconds for each step. In measurements on the Ryzen 7 2700, half of all steps were done in about 7, but the slowest one in a hundred needed about 15. So there's room to spare most of the time, and very little in the worst moments.

**About glibc.** That's the basic library of every Linux system, and the AppImage uses the one you have. Up-to-date Arch, CachyOS and Fedora 44 are new enough. Debian 13 and Fedora 43 are too old, and there you'd need to build from source. To see your version, run `ldd --version`.

**If it stutters,** try these on the Mods page, one at a time: **Battle Speed 2x** off (it doubles the work in battles), then **Widescreen** off, then **Smooth Motion** off. The last one helps most, but it also takes Gentle Camera and Still Softening with it.

---

## How the tricks work

The game was statically recompiled to native code with [psxrecomp](https://github.com/mstan/psxrecomp), so it runs as a PC program rather than in an emulator. It still thinks it is on a PlayStation: it makes 60 steps a second and sends drawing commands to a graphics chip. That is the key to nearly everything below. **We listen to those commands, and paint a better picture from them.** The game itself never notices.

**In this section:** [Smooth Motion](#smooth-motion-four-pictures-out-of-one) · [Still Softening](#still-softening-blurring-the-picture-so-it-looks-sharper) · [Gentle Camera](#gentle-camera-a-map-with-weight) · [Airship](#the-airship-flying-over-a-real-plane) · [Widescreen](#widescreen-asking-the-game-for-more-world) · [Calm Battle Start](#calm-battle-start-the-trick-with-the-239-strips) · [Fewer Random Battles](#fewer-random-battles-stretching-the-games-own-dice) · [Battle Speed](#battle-speed-2x-fast-fights-normal-music) · [Smaller ones](#smaller-ones)

### Smooth Motion: four pictures out of one

Walking on the world map scrolls exactly **1 pixel per game step**. A 240 Hz monitor shows each of those pictures four times, and then the whole map jumps. Eyes that follow the map see that as judder and smear.

**Taking the picture apart.** A field picture is always built in the same order: clear the screen, about 900 map tiles of 16 × 16 pixels, then people, roofs, and windows. The renderer keeps a **snapshot after each layer**.

**Letting the tiles vote.** How far did the map move? Every tile looks for its twin in the previous picture and votes. If at least 70 % agree, that's the scroll. A door, a fade or a new scene gets no clear majority, so nothing is invented there.

**Filling the gap.** Three more pictures are made between two game steps, with the map slid by ¼, ½ and ¾ of the measured distance and everything else stacked back on top. The picture is drawn at four times its size inside, so a quarter of a game pixel is exactly one pixel of that bigger picture. Nothing gets blurred by the move.

**Showing them on time.** Good pictures at the wrong moment still judder. A separate thread owns the screen, with its own steady clock and a queue of finished pictures. A small **phase lock** aims each one at the *middle* of a refresh, never at its edge, so a little jitter can't put two pictures into the same one. The price is about 33 ms of delay.

### Still Softening: blurring the picture so it looks sharper

This is the strangest trick here, and the one you'll miss most when it's off.

On an LCD or OLED monitor, every picture stays lit until the next one arrives. While your eyes follow a moving map, each held picture smears a tiny bit across your retina. Even at 240 Hz a scrolling map looks *slightly* soft. The moment you stop walking, the smear is gone and the picture snaps to razor sharp. That snap happens every time you stop, hundreds of times an hour, and sensitive eyes read it as a small flash.

You can't remove the smear, because it happens in your eye. So this goes the other way: **it softens the still picture to match the moving one.**

![Softening fades out while walking and comes back after stopping](docs/images/still-softening.svg)

- The softening is a very light 3 × 3 blur of the finished picture, mixed in at **40 %**.
- It follows the speed of the map. At walking speed it is **completely gone**, because your eyes are already doing the job.
- It never switches. It fades by at most 6 points per game step, so going either way takes about a tenth of a second, and the in-between pictures fade it too.

Nothing gets sharper or softer from one moment to the next. The world just stays the same as you move through it.

A plasma or tube TV flashes each picture briefly instead of holding it, so it has almost no smear to match. Turn the switch off there.

### Gentle Camera: a map with weight

The game's camera has no weight. One step it stands still, the next it moves at full speed. When you dash, that's a jolt twice as big.

Here the map on screen follows the real one like something with a little mass:

![The game's camera jumps to full speed, the gentle camera ramps up and down](docs/images/gentle-camera.svg)

- **Walking** reaches full speed in 5 steps, trailing the real position by about 2 pixels.
- **Dashing** gets more room: up to 7 pixels behind, 8 steps to full speed. The biggest change of speed from one step to the next drops from 2 pixels to **0.25**.
- **Braking is planned.** On every step it works out the fastest speed it can still stop from in time. So it lands *exactly* on the real position, with no overshoot and no wobble.
- **It hides its own edges.** The trailing map would show a gap at the side of the picture. The missing strip is filled in from the previous picture.

Only the picture trails. The party's real position, doors, walls and encounters are exactly where they always were.

**The door bug.** For a while the map leapt by about 6 pixels whenever you dashed through a door, but never when you walked. The fade to black was to blame: it is one big grey rectangle over the whole screen, and the renderer took it for a window, which must never trail. So at the first step of every fade the trailing vanished at once. Now the fade is lifted off, the map underneath keeps gliding, and the fade is painted back on top, with 56 brightness levels instead of 14.

### The airship: flying over a real plane

In the air the camera tilts, and the ground becomes a plane stretching to the horizon: more than 800 four-sided pieces, small at the top and large at the bottom. You can't slide *that* picture sideways by a quarter pixel, because the near ground has to move much further than the far ground.

So the port learned the game's own perspective formula and **recomputes the plane** for every picture in between.

- **Exact corners.** The PlayStation rounds every corner to a whole pixel, up to 1.9 pixels off and different every step, which makes the ground shimmer. The port repeats the formula twice: once with the game's rounding, to be sure it is the same corner, and once without, to draw it. The error of the in-between pictures sideways went from 0.40 pixels to **0.00**.
- **A soft camera, eight pictures deep.** The airship flies at 8 pixels a step, so an eased camera trails by about 22 pixels. That is more ground than one picture holds. So the **last eight pictures of the ground are kept**. Every shown picture starts from the one closest to where the camera is now, slides it the rest of the way on the plane, and borrows the missing edges from two others.
- **Take-off and landing** tilt in even steps, drawn at the exact angle of that moment, and the sky's edge follows the horizon.
- **A calm sea.** The waves are thin dashes one texel high. Flying north or south moved them by twice their own thickness every refresh, so they strobed. In the air they are now drawn at half their contrast.
- **The same land.** The game draws flying ground slightly differently from walking ground: tiles one texel narrower, with a dotted pattern on top. At every take-off, **41 %** of the ground's pixels changed at once. Now it's **0 %**.

### Widescreen: asking the game for more world

The lazy way to widescreen is to stretch the picture. This one shows **342 game pixels across instead of 256**, and the extra ones are real map. Every kind of place needed its own answer.

**The world map** was a gift. The game already draws 27 columns of tiles, far more than it shows, and covers the rest with black bars. Leaving out the bars was nearly enough.

**Towns, castles and caves** draw 18 columns, and then the map just ends. So while Widescreen is on, a dozen single instructions of the game's own drawing code are changed in memory: start three columns further left, stop at 24 instead of 18. The PlayStation code does the rest itself, including doors, chests and roofs.

![18 columns of tiles do not fill a wide picture, 24 do](docs/images/widescreen-columns.svg)

**Townspeople** had their own idea of where the screen ends, and popped out of existence near the old edge. Five more instructions, and they walk in from the new one.

**The airship** needs more ground only where the plane is narrow: at the top. The game had *fetched* 38 columns all along and drew 27. The catch was the table of corners, with no room for one more column. It moved to a patch of memory that was watched for 45 seconds of flying, landing and menus to prove that nothing else uses it.

![The airship's ground with the eleven added columns](docs/images/airship-plane.svg)

**Battles and menus** have nothing more to show. The game only uses 240 × 208 pixels for them, with a black rim around. So the rim is cut off and the rest shown bigger. **Bigger** keeps the shape. **Stretched** fills the screen, and on a 1080p screen every game pixel comes out exactly 8 pixels wide, so the columns stay perfectly even. The port knows these screens by the very first thing they draw: the battle's scenery, or the menu's blue background.

### Calm Battle Start: the trick with the 239 strips

In the original, the world comes apart when a battle starts. Here's how the PlayStation does it, and it's clever:

1. The game copies the finished picture into its texture memory.
2. It draws that copy again as **239 strips, each one pixel high**.
3. Every second strip slides left, the others slide right, 5 pixels further each step.
4. Over all that lies a white sheet that gets brighter with every step, until the whole screen is pure white.
5. The white then fades to black, and the battle begins.

It's a lovely effect, and for some eyes it's the worst second in the game: fine stripes tearing apart, then a full-screen white flash. It comes dozens of times an hour.

![The original battle start and the calm one, step by step](docs/images/battle-start.svg)

**The calm version uses those strips as a signal.** The renderer sees the first one, knows a battle is starting, and holds the last good picture of the map. It lets the camera settle for 14 steps, then fades evenly to black over 40, with 240 brightness steps a second. Meanwhile the game does its whole strip show as usual. You just don't see it. The effect takes exactly as long as before, **1.13 seconds**, and the battle sound fits perfectly.

There was one trap. The copy in step 1 lands right on top of the map's own tile sheet, and the game draws the map **once more** with that ruined sheet. On a PlayStation the strips cover it. In widescreen the ruined map stuck out at both sides. So the picture is now held from the moment of the copy, one step earlier.

In recordings of more than 3,600 pictures, the detector found 44 of 44 battle-start pictures and raised no false alarms.

### Fewer Random Battles: stretching the game's own dice

Most "no encounter" cheats just switch battles off. This one keeps the feel of the game.

**How FF1 decides.** Every step you take on dangerous ground ends in one small routine. It counts your steps since the last battle, looks up a chance for that count, and rolls a number from 0 to 1023. The chance starts tiny and grows with every step for 16 steps. That's why you almost never get two battles back to back, and why a long quiet walk feels more and more dangerous.

**What the port does.** Lowering the chances would have spoiled that rhythm. Instead, on **Half** only every second step reaches the routine, and on **A third** every third. For the skipped steps, the game believes you never took them. So you get the same dice and the same rising tension, stretched over a longer walk.

![Half the walks meet a battle by step 15, 30 or 45](docs/images/random-battles.svg)

Running the game's own code offline, 250 battles for each setting, gave these averages:

| Ground | Normal | Half | A third |
|---|---|---|---|
| Most dangerous of the three | 12 steps | 25 | 37 |
| In between | 16 steps | 32 | 48 |
| Safest of the three | 22 steps | 44 | 67 |

**Bosses are safe from this.** Story battles are started by the game's event scripts and never pass through this routine. Keep in mind that fewer battles also mean less experience and Gil.

### Battle Speed 2x: fast fights, normal music

Two game steps run for every picture, so spells and attacks take half the time. Doing only that would also play the music at double speed. So:

- **Sound effects** keep their pitch and length, because the sound chip stays on *your* clock instead of the game's.
- **Music** is played by a routine that the game calls 120 times a second. At 2x it would be 240, so every second call is left out.
- **Choosing is never rushed.** The battle keeps a note of its current phase in memory. While it says "the player is choosing", everything runs at normal speed, so the cursor doesn't race.

### Smaller ones

**Smooth People.** Townspeople move 1 pixel every 6 steps, which looks like ticking against a gliding map. Each person is followed in *world* coordinates, and a hop becomes six even slides. They trail by at most a pixel. The party is never delayed.

**Calm Poison Flash.** The original is a full-screen green box, on for 4 steps and off for 12, on every single tile. The box is no longer drawn. A tint at a tenth of its strength fades in and out instead.

**World Map Dash.** The world map already knew how to run. The code reads the same "running" flag that towns use, but nobody ever set it out there. Now Circle does, and only at the start of a tile, so the party never stops off the grid.

**The hitch that came once a second.** Everything was smooth, except for a tiny stumble every second. The framework's replay recorder was checking all 2 MB of game memory every 60 steps, 20–39 ms each time. It's now off by default.

**The queue that never recovered.** After a pause or a 2x battle, finished pictures could pile up in front of the screen for good, and now and then the game had to wait for a free place. The clock now notices, and works the pile off one refresh at a time.

### Want even more detail?

The framework changes are in [`patches/`](patches) (0001–0044), the mod code is in [`src/`](src), and the Mods-page packages are in [`mods/preloaded/packages/`](mods/preloaded/packages). Every measurement, wrong turn and fix is in the diary, [`notes.txt`](notes.txt). The figures on this page are drawn by [`docs/readme_figures.py`](docs/readme_figures.py) from the same formulas the port uses.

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
./build-release/Final_Fantasy_I_Origins___Easy_on_the_Eyes
```

To make the AppImage: `scripts/package_release.sh --channel public --platform linux --allow-dirty`. The `--allow-dirty` flag is needed because the patches are applied inside the framework folder.

### Helper apps

Three small programs with windows are in [`apps/`](apps): one **moves your saves** between your own build and the AppImage, one **builds the AppImage** with a click, and one **records a test run** with its logs and timing. They were made along the way and helped a lot, so they're included. You don't need them to play.

### Windows (unsupported, untested)

There's no Windows release, and none is planned. psxrecomp itself supports Windows builds (see `psxrecomp/docs/GAME_PROJECT_SETUP.md`, which uses the MSYS2 MinGW toolchain), so you're welcome to try the same steps yourself.

- **Should work the same:** booting straight into FF1, Hide Critical Hit Flash, World Map Dash, Battle Speed 2x and Fewer Random Battles. These are plain cross-platform code.
- **Unknown:** Smooth Motion and everything that builds on it (Smooth People, Gentle Camera, Still Softening, Calm Battle Start), and Widescreen. They were built and tuned only on Linux (Wayland), and part of the display thread uses a Linux-specific path. If something misbehaves, turn those switches off on the Mods page.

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

#!/usr/bin/env python3
"""Recomp Recorder - play one of your recomps on the main PC and record everything Claude needs.

  1. pick the project (a folder in ~/Projects) and the program (newest build is preselected),
  2. the command is filled in with the game's logging switches - or paste the one Claude gave you,
  3. Play & record: the game runs, everything is saved in ~/Projects/RecompRuns/<Game>-<date_time>/,
  4. press "Mark moment" (or your hotkey) when something looks wrong,
  5. close the game, type what you saw, press "Copy note for Claude" and paste it in a new chat.

Every run folder has:
  game.log      everything the game printed, each line with the time since the game started
  command.txt   the exact command, folder and switches used (so the run can be repeated)
  info.txt      which build (path, date, SHA-256, git commit + uncommitted files), this PC
                (CPU, GPU, kernel, KDE, Wayland/X11, screen modes, power profile, scheduler),
                start/end time, exit code or crash signal
  summary.txt   quick look: exit, marks, frame-time numbers, warning lines
  markers.txt   each "Mark moment": time in the game.log clock (+ screenshot / clip name)
  notes.txt     what you typed in "What did you see?"
plus the game's own timing files (frame_timing.csv, pacing.log, tv_frames.csv ...), any file the
game wrote in its folders during the run (in written/), mark-NN.png screenshots, video/clips if
switched on, coredump.txt if it crashed.

Terminal:   python3 recomp_recorder.py --mark            (mark the running game - bind it to a key)
            python3 recomp_recorder.py --cli <project folder> [--command "..."] [--video none|full|clips]
"""
import collections
import datetime
import fnmatch
import glob
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time

VERSION = "1.0"
HOME = os.path.expanduser("~")
PROJECTS = os.path.join(HOME, "Projects")
RUNS = os.path.join(PROJECTS, "RecompRuns")
SETTINGS = os.path.join(HOME, ".config", "recomp-recorder.json")
ACTIVE = os.path.join(HOME, ".cache", "recomp-recorder", "active.json")

NES_ENV = {"CYC_PACING_LOG": "{out}/pacing.log"}
SNES_ENV = {"SNESRECOMP_FRAME_TIMING": "{out}/frame_timing.csv"}
BIOS = "@Sega CD (U) - Model 1 v1.10 (1992).bin"

# One entry per game. "folders": project folder names. "prefer": programs to pick first (paths
# relative to the project, * allowed). "cwd": run in the "project" folder or the program's
# own folder ("exe"). "args": arguments for a built program (not for AppImages); "@x" = the file
# x in the project. "env": logging switches, {out} = this run's folder. "copy": files the game
# writes somewhere else, copied in afterwards. "check": text worth showing from game.log.
# "run": how the first "prefer" program is started, if not directly (e.g. by the project's own script).
PROFILES = [
    {"key": "FF1", "title": "Final Fantasy I (Origins)", "folders": ["FF1OriginsRecomp", "FinalFantasy1OriginsEasyOnTheEyes"],
     "prefer": ["build-release/Final_Fantasy_I_Origins*", "FF1-Origins*.AppImage", "dist/FF1-Origins*.AppImage"],
     "cwd": "project", "args": [],
     "env": {"PSX_PRESENT_LOG": "{out}/present.csv", "PSX_FF1_CAMERA_LOG": "{out}/camera.csv"},
     "check": ["producer waits", "comfort menu", "full screen", "Battle Speed", "error", "failed"]},
    {"key": "Albert", "title": "Albert Odyssey", "folders": ["AlbertOdessyRecomp", "AlbertOdysseyRecomp"],
     "prefer": ["build/recomp-build/saturn", "AlbertOdyssey*.AppImage"],
     "cwd": "project", "args": [], "run": "python3 tools/run.py --play -- --fullscreen",
     "env": {"SATURNKIT_FRAME_CSV": "{out}/frames.csv"},
     "check": ["window:", "comfort menu", "graphics card", "pictures:", "audio stream", "BATTLE", "stopped", "ERROR", "error"]},
    {"key": "FFMQ", "title": "Final Fantasy Mystic Quest", "folders": ["FinalFantasyMysticQuestSNESRecomp"],
     "prefer": ["build-port/FinalFantasyMysticQuestSNESRecomp", "build/FinalFantasyMysticQuestSNESRecomp",
                "*.AppImage"],
     "cwd": "exe", "args": ["@Final Fantasy - Mystic Quest.sfc"], "env": dict(SNES_ENV),
     "copy": ["~/.local/share/FFMQEyeComfort/last_run_report.json"],
     "check": ["[tv]", "[ffmq]", "[second-core]", "exit report", "[brk]", "interp_cap", "audio"]},
    {"key": "Lagoon", "title": "Lagoon", "folders": ["LagoonSNESRecomp"],
     "prefer": ["build-port/LagoonSNESRecomp", "build-release/linux/LagoonSNESRecomp", "dist/release/*.AppImage"],
     "cwd": "exe", "args": ["@lagoon.sfc"],
     "env": dict(SNES_ENV, LAGOON_SMOOTH_LOG="{out}/smooth.log"),
     "copy": ["~/.local/share/LagoonEyeComfort/last_run_report.json"],
     "check": ["[tv]", "[lagoon", "[second-core]", "audio gaps", "VSync lock", "exit report"]},
    {"key": "DD2", "title": "Double Dragon II", "folders": ["DD2Recomp"],
     "prefer": ["build-play/dd2recomp"], "cwd": "project", "args": ["@dd2.nes"], "env": dict(NES_ENV)},
    {"key": "NG2", "title": "Ninja Gaiden II", "folders": ["NinjaGaiden2Recomp"],
     "prefer": ["build-play/ng2recomp"], "cwd": "project", "args": ["@ninjagaiden2.nes"], "env": dict(NES_ENV)},
    {"key": "NG1", "title": "Ninja Gaiden", "folders": ["NinjaGaiden1Recomp"],
     "prefer": ["build-play/*"], "cwd": "project", "args": ["@*.nes"], "env": dict(NES_ENV)},
    {"key": "BOS", "title": "Blades of Steel", "folders": ["BOSRecomp"],
     "prefer": ["build-play/bosrecomp", "*.AppImage"], "cwd": "project", "args": ["@bos.nes"], "env": dict(NES_ENV)},
    {"key": "YoNoid", "title": "Yo! Noid", "folders": ["YoNoidRecomp"],
     "prefer": ["build-play/yonoidrecomp"], "cwd": "project", "args": ["@yonoid.nes"], "env": dict(NES_ENV)},
    {"key": "Contra", "title": "Contra", "folders": ["ContraRecomp"],
     "prefer": ["build-play/contrarecomp"], "cwd": "project", "args": ["@contra.nes"], "env": dict(NES_ENV)},
    {"key": "LunarEB", "title": "Lunar: Eternal Blue", "folders": ["LunarEternalBlueRecomp"],
     "prefer": ["build/native/runtime/LunarRecomp", "LunarEternalBlue-*.AppImage"], "cwd": "project",
     "args": ["--bios", BIOS, "--disc", "@work/lunar.sgcd"], "env": {"LUNAR_TV_CSV": "{out}/tv_frames.csv"},
     "check": ["[tv]", "audio", "VSync", "[gamepad]"]},
    {"key": "Vay", "title": "Vay", "folders": ["VayRecomp"],
     "prefer": ["build/native/runtime/VayRecomp", "Vay-*.AppImage"], "cwd": "project",
     "args": ["--bios", BIOS, "--disc", "@work/vay.sgcd"], "env": {"VAY_TV_LOG": "{out}/tv_frames.csv"},
     "check": ["[tv]", "audio", "VSync"]},
    {"key": "WotES", "title": "Warriors of the Eternal Sun", "folders": ["WarriorsOfTheEternalSunRecomp"],
     "prefer": ["build/WotESRecomp", "build-release/WotESRecomp", "*.AppImage"], "cwd": "project",
     "args": ["@game/wotes.bin"], "env": {"GENESIS_TV_LOG": "{out}/tv_frames.csv"},
     "check": ["[tv]", "audio", "VSync"]},
    {"key": "MM2", "title": "Mega Man 2", "folders": ["megaman2recomp"],
     "prefer": ["build-play/*"], "cwd": "project", "args": ["@*.nes"],
     "env": dict(NES_ENV, MM2_PERF_LOG="{out}/perf.log")},
    {"key": "DuckTales", "title": "DuckTales", "folders": ["DuckTalesRecomp"],
     "prefer": ["build-play/*"], "cwd": "project", "args": ["@*.nes"], "env": dict(NES_ENV)},
]
DEFAULT_CHECK = ["[tv]", "audio", "VSync", "error", "Error", "warning", "fail", "assert", "abort"]
WARN_WORDS = re.compile(r"error|warn|fail|assert|abort|crash|underrun|gap|missed|stall|timeout", re.I)

SKIP_DIRS = {".git", "_to_delete", "old-appimages", "external", "third_party", "CMakeFiles", "node_modules",
             "nesrecomp-host", "src", "assets", "shots", "frames", "work", "game", "snesrecomp", "nesrecomp",
             "segagenesisrecomp", "recomp-ui", "SonicCDRecomp", "patches", "docs", "licenses", "soundtrack",
             "_deps", "generated", "Vay (USA)", "appimage-tools", "claude-dry", "userdata", "squashfs-root",
             "AppDir", "measure", "__pycache__", "tests"}
SKIP_EXE = ["appimagetool*", "jgenesis*", "*recompiler*", "*probe*", "*analyze*", "NESRecomp", "nes_game",
            "linuxdeploy*", "GenesisRecomp", "*.so*", "*test*", "*Test*", "cmake*", "a.out"]
NOT_GAMES = {"RecompRuns", "RecompRecorder", "PlasmaTVtest", "PlasmaTestRunner", "AppImageBuilder",
             "segagenesisrecomp", "snesrecomp", "nesrecomp", "RecompLab", "vocalinux"}
SOURCE_EXT = (".c", ".h", ".cc", ".cpp", ".hpp", ".inc", ".toml", ".glsl", ".frag", ".vert")


# ----------------------------------------------------------------------------------- helpers

def run_quiet(cmd, timeout=5):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def sha256_of(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        return h.hexdigest()
    except OSError as e:
        return "? (%s)" % e


def is_program(path):
    name = os.path.basename(path)
    if any(fnmatch.fnmatch(name, p) for p in SKIP_EXE):
        return False
    if name.lower().endswith(".appimage"):
        return True
    try:
        if not os.access(path, os.X_OK) or os.path.getsize(path) < 100_000:
            return False
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def find_programs(project, max_depth=4):
    """Playable builds in a project: ELF programs and AppImages, skipping tools and headless builds."""
    found = []
    base_depth = project.rstrip("/").count("/")
    for root, dirs, files in os.walk(project):
        depth = root.rstrip("/").count("/") - base_depth
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and "headless" not in d and not d.startswith(".")
                   and not (depth == 0 and d == "tools")]
        if depth >= max_depth:
            dirs[:] = []
        for f in files:
            p = os.path.join(root, f)
            if os.path.isfile(p) and is_program(p):
                found.append(p)
    return found


def profile_for(project):
    name = os.path.basename(project.rstrip("/"))
    for p in PROFILES:
        if name in p["folders"]:
            return p
    # Unknown project: guess the logging switch from the ROM type.
    g = {"key": re.sub(r"(?i)recomp.*$", "", name) or name, "title": name, "folders": [name],
         "prefer": ["build-play/*", "build-port/*", "build/*"], "cwd": "project", "args": [], "env": {}}
    if glob.glob(os.path.join(project, "*.nes")):
        g.update(args=["@*.nes"], env=dict(NES_ENV))
    elif glob.glob(os.path.join(project, "*.sfc")) or glob.glob(os.path.join(project, "*.smc")):
        g.update(args=["@*.sfc"], env=dict(SNES_ENV), cwd="exe")
    return g


def rank_programs(project, programs, profile):
    def key(p):
        rel = os.path.relpath(p, project)
        for i, pat in enumerate(profile.get("prefer", [])):
            if fnmatch.fnmatch(rel, pat):
                return (i, -os.path.getmtime(p))
        return (99, -os.path.getmtime(p))
    return sorted(programs, key=key)


def list_projects():
    """Folders in ~/Projects that contain something playable. Games with a profile come first."""
    out = []
    try:
        names = sorted(os.listdir(PROJECTS), key=str.lower)
    except OSError:
        return out
    known = {f: p for p in PROFILES for f in p["folders"]}
    for n in names:
        path = os.path.join(PROJECTS, n)
        if not os.path.isdir(path) or n.startswith(".") or n in NOT_GAMES:
            continue
        if n in known:
            out.append((0, n, path))
        elif find_programs(path, max_depth=3):
            out.append((1, n, path))
    order = {f: i for i, p in enumerate(PROFILES) for f in p["folders"]}
    out.sort(key=lambda t: (t[0], order.get(t[1], 999), t[1].lower()))
    return [(n, path, k == 0) for k, n, path in out]


def default_command(project, program, profile):
    """(folder to run in, command text) for a program, with the game's logging switches."""
    cwd = project if profile.get("cwd") == "project" else os.path.dirname(program)
    rel = os.path.relpath(program, cwd)
    exe = shlex.quote(rel if rel.startswith("..") else "./" + rel)
    words = ["%s=%s" % (k, v) for k, v in profile.get("env", {}).items()] + [exe]
    if profile.get("run") and fnmatch.fnmatch(os.path.relpath(program, project), profile["prefer"][0]):
        return cwd, " ".join(words[:-1] + [profile["run"]])
    if not program.lower().endswith(".appimage"):
        for a in profile.get("args", []):
            if a.startswith("@"):
                matches = sorted(glob.glob(os.path.join(project, a[1:]))) or [os.path.join(project, a[1:])]
                path = os.path.relpath(matches[0], cwd)
                words.append(shlex.quote(path))
            else:
                words.append(a)
    return cwd, " ".join(words)


def stale_warning(project, program):
    """Text if source files in the project are newer than the program (forgot to rebuild?)."""
    if program.lower().endswith(".appimage"):
        return ""
    try:
        built = os.path.getmtime(program)
    except OSError:
        return ""
    newest, newest_path, count = 0, "", 0
    for sub in ("src", "saturnkit", "game", "launcher", "snesrecomp/src", "recomp"):
        top = os.path.join(project, sub)
        if not os.path.isdir(top):
            continue
        for root, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("build", "CMakeFiles")]
            for f in files:
                if f.endswith(SOURCE_EXT):
                    count += 1
                    try:
                        m = os.path.getmtime(os.path.join(root, f))
                    except OSError:
                        continue
                    if m > newest:
                        newest, newest_path = m, os.path.join(root, f)
            if count > 40000:
                break
    if newest > built + 60:
        return "Source changed after this build (%s, %s) - rebuild if you want that change." % (
            os.path.relpath(newest_path, project), time.strftime("%b %d %H:%M", time.localtime(newest)))
    return ""


REDIRECT = re.compile(r"""\s+(?:\d?>>?|&>>?)\s*(?!&)("[^"]*"|'[^']*'|[^\s|;&]+)""")


def clean_command(text, cwd):
    """Accepts a command pasted from a chat. Returns (cwd, command, notes).
    - a first line that is a folder, or 'cd folder' / 'cd folder && ...', sets the folder to run in
    - '> file 2>&1', '2> file', '&> file' are removed: the output goes to game.log instead
    - lines ending in a backslash are joined; # comment lines are dropped"""
    notes = []
    raw = text.replace("\\\n", " ").strip()
    lines = [l.strip() for l in raw.splitlines() if l.strip() and not l.strip().startswith("#")]
    if lines:
        first = lines[0]

        def as_dir(path):
            full = os.path.expanduser(os.path.expandvars(path.strip("\"'")))
            if not os.path.isabs(full):
                full = os.path.normpath(os.path.join(cwd, full))
            return full
        m = re.match(r"^cd\s+(\"[^\"]+\"|'[^']+'|\S+)\s*(?:&&\s*(.*))?$", first)
        if m:
            full, rest = as_dir(m.group(1)), m.group(2)
            lines = ([rest] if rest else []) + lines[1:]
            if os.path.isdir(full):
                cwd = full
                notes.append("Run in: %s (from the pasted 'cd' line)" % full)
            else:
                notes.append("Folder %s does not exist - kept %s" % (full, cwd))
        elif len(lines) > 1 and "=" not in first and os.path.isdir(as_dir(first)):
            cwd = as_dir(first)       # a bare folder line above the command, as Claude often writes it
            lines = lines[1:]
            notes.append("Run in: %s (from the folder line above the command)" % cwd)
    out = []
    for line in lines:
        line2 = re.sub(r"\s+2>&1", "", line)
        for target in REDIRECT.findall(line2):
            notes.append("Removed the redirect to %s: the output is saved in game.log instead" % target)
        line2 = REDIRECT.sub("", line2).rstrip()
        if line2:
            out.append(line2)
    return cwd, "\n".join(out), notes


def fmt_time(seconds):
    seconds = max(0.0, seconds)
    return "%d:%04.1f" % (int(seconds // 60), seconds % 60)


def libstdbuf():
    for p in ("/usr/lib/coreutils/libstdbuf.so", "/usr/libexec/coreutils/libstdbuf.so",
              "/usr/lib/x86_64-linux-gnu/coreutils/libstdbuf.so", "/usr/lib64/coreutils/libstdbuf.so"):
        if os.path.exists(p):
            return p
    return None


def session_type():
    return os.environ.get("XDG_SESSION_TYPE") or ("wayland" if os.environ.get("WAYLAND_DISPLAY") else "x11")


def machine_info():
    cpu = ""
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    gpu = ""
    for line in run_quiet(["glxinfo", "-B"]).splitlines():
        if "OpenGL renderer string" in line or "OpenGL version string" in line:
            gpu += ("; " if gpu else "") + line.split(":", 1)[1].strip()
    if not gpu:
        gpu = "; ".join(l.split(": ", 1)[-1] for l in run_quiet(["lspci"]).splitlines()
                        if " VGA " in l or "3D controller" in l)
    screens = []
    kd = re.sub(r"\x1b\[[0-9;]*m", "", run_quiet(["kscreen-doctor", "-o"]))
    out_name = ""
    for line in kd.splitlines():
        line = line.strip()
        if line.startswith("Output:"):
            parts = line.split()
            out_name = parts[2] if len(parts) > 2 else line
        elif line.startswith("Modes:"):
            cur = re.findall(r"(\d+x\d+@[\d.]+)\*", line)
            if cur:
                screens.append("%s %s" % (out_name, cur[0]))
        elif line.startswith(("Vrr:", "VRR:", "Adaptive sync")) or "Vrr" in line.split(":")[0]:
            screens.append("%s %s" % (out_name, line))
    if not screens:
        for line in run_quiet(["xrandr", "--current"]).splitlines():
            if "*" in line:
                screens.append(" ".join(line.split()))
    gov = ""
    try:
        gov = open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor").read().strip()
    except OSError:
        pass
    scx = ""
    try:
        state = open("/sys/kernel/sched_ext/state").read().strip()
        scx = state
        if state == "enabled":
            scx += " (%s)" % open("/sys/kernel/sched_ext/root/ops").read().strip()
    except OSError:
        scx = "not available"
    plasma = run_quiet(["plasmashell", "--version"])
    return [
        "host:       %s" % platform.node(),
        "cpu:        %s  (governor %s)" % (cpu or "?", gov or "?"),
        "gpu:        %s" % (gpu or "? (glxinfo/lspci missing)"),
        "kernel:     %s" % platform.release(),
        "desktop:    %s %s, %s session" % (os.environ.get("XDG_CURRENT_DESKTOP", "?"), plasma, session_type()),
        "screens:    %s" % ("; ".join(screens) or "? (kscreen-doctor/xrandr missing)"),
        "power:      %s" % (run_quiet(["powerprofilesctl", "get"]) or "?"),
        "sched_ext:  %s" % scx,
    ]


def git_info(project):
    if not os.path.isdir(os.path.join(project, ".git")):
        return ["git:        (not a git folder)"]
    head = run_quiet(["git", "-C", project, "log", "-1", "--format=%h %cd %s", "--date=format:%Y-%m-%d %H:%M"])
    branch = run_quiet(["git", "-C", project, "rev-parse", "--abbrev-ref", "HEAD"])
    dirty = [l for l in run_quiet(["git", "-C", project, "status", "--porcelain", "-uno"], 15).splitlines() if l]
    lines = ["git:        %s  [%s]" % (head or "(no commits yet)", branch or "?"),
             "uncommitted: %d changed file(s)%s" % (len(dirty), ":" if dirty else "")]
    lines += ["   " + l for l in dirty[:25]]
    if len(dirty) > 25:
        lines.append("   ... and %d more" % (len(dirty) - 25))
    return lines


def snapshot(dirs, skip):
    """mtimes of files in the given folders (2 levels deep) - to find what the game wrote."""
    seen = {}
    for top in dirs:
        base = top.rstrip("/").count("/")
        for root, ds, files in os.walk(top):
            if root.rstrip("/").count("/") - base >= 2:
                ds[:] = []
            ds[:] = [d for d in ds if d not in SKIP_DIRS and not d.startswith(".") and d != "CMakeFiles"
                     and not os.path.join(root, d).startswith(skip)]
            for f in files:
                p = os.path.join(root, f)
                try:
                    st = os.stat(p)
                    seen[p] = (st.st_mtime, st.st_size)
                except OSError:
                    pass
    return seen


def comfort_dirs():
    out = []
    for pat in ("~/.local/share/*EyeComfort*", "~/.local/share/*Recomp*", "~/.local/share/*recomp*"):
        out += [d for d in glob.glob(os.path.expanduser(pat)) if os.path.isdir(d)]
    return sorted(set(out))


def frame_stats(folder):
    """Short numbers from the timing files: present_seconds, t_us (each picture's time) or ms (since the one before)."""
    lines = []
    for path in sorted(glob.glob(os.path.join(folder, "*.csv"))):
        try:
            with open(path, errors="replace") as f:
                header = f.readline().strip().split(",")
                rows = [l.rstrip("\n").split(",") for l in f]
        except OSError:
            continue
        name = os.path.basename(path)
        col = next((c for c in ("present_seconds", "t_us", "ms") if c in header), None)
        if col:
            i = header.index(col)
            t = []
            for r in rows:
                try:
                    t.append(float(r[i]))
                except (ValueError, IndexError):
                    pass
            if col == "ms":
                d = sorted(x for x in t if x > 0)
            else:
                d = sorted((b - a) * (1000 if col == "present_seconds" else 0.001) for a, b in zip(t, t[1:]) if b > a)
            if d:
                med = d[len(d) // 2]
                p99 = d[min(len(d) - 1, int(len(d) * 0.99))]
                longf = sum(1 for x in d if x > med * 1.5)
                lines.append("%s: %d frames, typical %.2f ms (%.0f Hz), 99%% under %.2f ms, worst %.2f ms, "
                             "%d frames over 1.5x typical" % (name, len(t), med, 1000 / med if med else 0,
                                                             p99, d[-1], longf))
                continue
        lines.append("%s: %d rows, columns: %s" % (name, len(rows), ", ".join(header[:12])))
    return lines


# ----------------------------------------------------------------------------------- marks

def read_active():
    try:
        with open(ACTIVE) as f:
            st = json.load(f)
        if st.get("app_pid") and not os.path.exists("/proc/%d" % st["app_pid"]):
            return None
        return st
    except (OSError, ValueError):
        return None


def do_mark(source="button", notify=False):
    """Mark the running game: a line in markers.txt, a screenshot, and the last 30 s as a clip."""
    st = read_active()
    if not st:
        msg = "No game is being recorded right now."
        if notify and shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "-t", "2000", "Recomp Recorder", msg])
        return msg
    folder = st["folder"]
    t = time.time() - st["start"]
    path = os.path.join(folder, "markers.txt")
    n = 1
    if os.path.exists(path):
        with open(path) as f:
            n = 1 + sum(1 for l in f if l.strip() and not l.startswith("#"))
    extra = []
    if st.get("shots") and shutil.which("spectacle"):
        shot = os.path.join(folder, "mark-%02d.png" % n)
        subprocess.Popen(["spectacle", "-b", "-n", "-f", "-o", shot],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        extra.append("screenshot mark-%02d.png" % n)
    if st.get("replay") and st.get("gsr_pid"):
        try:
            os.kill(st["gsr_pid"], signal.SIGUSR1)
            extra.append("clip of the 30 s before this (in clips/)")
        except OSError:
            extra.append("clip failed: the recorder is not running")
    new = not os.path.exists(path)
    with open(path, "a") as f:
        if new:
            f.write("# Marks - time is the game.log clock (seconds since the game started)\n")
        f.write("mark %2d  %8.2f s  (%s)  [%s]  %s\n" % (n, t, fmt_time(t), source, ", ".join(extra)))
    msg = "Mark %d at %s" % (n, fmt_time(t))
    if notify and shutil.which("notify-send"):
        subprocess.Popen(["notify-send", "-t", "1500", "Recomp Recorder", msg])
    return msg


# ----------------------------------------------------------------------------------- one run

class Run:
    """Runs one game in a thread. log(text), tail(line) and done(summary, folder) are callbacks."""

    def __init__(self, project, program, cwd, command, opts, log, tail, done):
        self.project, self.program, self.cwd, self.command = project, program, cwd, command
        self.opts = opts            # video: none|full|clips, shots: bool, mangohud: bool
        self.log, self.tail, self.done = log, tail, done
        self.profile = profile_for(project)
        self.proc = None
        self.gsr = None
        self.folder = None
        self.start_time = None
        self.lines = 0

    def start(self):
        threading.Thread(target=self._safe_run, daemon=True).start()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except OSError:
                self.proc.terminate()

    def _safe_run(self):
        try:
            self._run()
        except Exception as e:      # never leave the window stuck in "running"
            import traceback
            self.log("\nRecorder problem: %s\n%s" % (e, traceback.format_exc()))
            self._clear_active()
            self.done("Recorder problem: %s\n" % e, self.folder)

    def _make_folder(self):
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
        folder = os.path.join(RUNS, "%s-%s" % (self.profile["key"], stamp))
        n = 2
        while os.path.exists(folder):
            folder = os.path.join(RUNS, "%s-%s-%d" % (self.profile["key"], stamp, n))
            n += 1
        os.makedirs(folder)
        return folder

    def _clear_active(self):
        try:
            os.remove(ACTIVE)
        except OSError:
            pass

    def _start_video(self, folder):
        mode = self.opts.get("video", "none")
        if mode == "none":
            return None
        gsr = shutil.which("gpu-screen-recorder")
        if not gsr:
            self.log("Video is on, but gpu-screen-recorder is not installed (see the README) - no video.\n")
            return None
        target = self.opts.get("capture") or ("portal" if session_type() == "wayland" else "screen")
        cmd = [gsr, "-w", target, "-f", str(self.opts.get("fps", 60)), "-c", "mp4"]
        if target == "portal":
            cmd += ["-restore-portal-session", "yes"]
        if self.opts.get("audio", True):
            cmd += ["-a", "default_output"]
        if mode == "clips":
            os.makedirs(os.path.join(folder, "clips"), exist_ok=True)
            cmd += ["-r", "30", "-o", os.path.join(folder, "clips")]
        else:
            cmd += ["-o", os.path.join(folder, "video.mp4")]
        rec_log = open(os.path.join(folder, "recorder.log"), "w")
        rec_log.write("$ %s\n" % " ".join(shlex.quote(c) for c in cmd))
        rec_log.flush()
        p = subprocess.Popen(cmd, stdout=rec_log, stderr=subprocess.STDOUT, start_new_session=True)
        self.log("Video recorder started (%s, %s). The first time KDE asks which screen to share.\n"
                 % ("whole run" if mode == "full" else "last 30 s at each Mark", target))
        time.sleep(1.5)             # let it start before the game grabs the screen
        if p.poll() is not None:
            self.log("The video recorder stopped right away - see recorder.log. Playing without video.\n")
            return None
        return p

    def _run(self):
        folder = self.folder = self._make_folder()
        prof = self.profile
        cwd, command, notes = clean_command(self.command, self.cwd)
        self.cwd, self.command = cwd, command
        for n in notes:
            self.log(n + "\n")
        if not command.strip():
            self.done("The command is empty.\n", folder)
            return
        final = command.replace("{out}", folder)

        env = dict(os.environ)
        env["OUT"] = folder
        env["RECOMP_RUN_DIR"] = folder
        sb = libstdbuf()
        if sb:          # line-buffered output so every log line gets an honest time
            env["LD_PRELOAD"] = (sb + " " + env.get("LD_PRELOAD", "")).strip()
            env["_STDBUF_O"] = "L"
            env["_STDBUF_E"] = "L"
        argv = ["bash", "-c", final]
        if self.opts.get("mangohud") and shutil.which("mangohud"):
            os.makedirs(os.path.join(folder, "mangohud"), exist_ok=True)
            env["MANGOHUD_CONFIG"] = "no_display,output_folder=%s,autostart_log=1,log_interval=0" % \
                os.path.join(folder, "mangohud")
            argv = ["mangohud"] + argv

        copies = [os.path.expanduser(p) for p in prof.get("copy", [])]
        before_copy = {p: (os.path.getmtime(p) if os.path.exists(p) else None) for p in copies}
        watch = sorted({cwd, self.project} | set(comfort_dirs()))
        before = snapshot(watch, folder)

        with open(os.path.join(folder, "command.txt"), "w") as f:
            f.write("# Run again from a terminal (output went to game.log):\n")
            f.write("cd %s\n%s\n\n" % (shlex.quote(cwd), command.replace("{out}", "$OUT")))
            f.write("# OUT=%s\n# program: %s\n" % (folder, self.program))
            f.write("# video: %s, screenshots at marks: %s, mangohud: %s\n" % (
                self.opts.get("video"), self.opts.get("shots"), self.opts.get("mangohud")))

        size = os.path.getsize(self.program) if os.path.exists(self.program) else 0
        info = ["Recomp Recorder %s results" % VERSION, "",
                "game:       %s" % prof["title"],
                "project:    %s" % self.project,
                "program:    %s" % os.path.relpath(self.program, self.project),
                "built:      %s, %d bytes" % (time.strftime("%Y-%m-%d %H:%M:%S",
                                                            time.localtime(os.path.getmtime(self.program)))
                                              if size else "?", size),
                "sha256:     %s" % sha256_of(self.program),
                "run in:     %s" % cwd,
                "command:    %s" % command.replace("\n", " ; "),
                ""] + git_info(self.project) + [""] + machine_info() + [""]
        stale = stale_warning(self.project, self.program)
        if stale:
            info.insert(6, "WARNING:    " + stale)

        self.gsr = self._start_video(folder)
        gsr_start = time.time() if self.gsr else None
        replay = self.opts.get("video") == "clips" and self.gsr is not None

        self.log("Run folder: %s\nStarting: %s\n" % (folder, command.replace("\n", " ; ")))
        self.start_time = time.time()
        info.append("started:    %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
        os.makedirs(os.path.dirname(ACTIVE), exist_ok=True)
        with open(ACTIVE, "w") as f:
            json.dump({"folder": folder, "start": self.start_time, "app_pid": os.getpid(),
                       "gsr_pid": self.gsr.pid if self.gsr else None, "replay": replay,
                       "shots": bool(self.opts.get("shots"))}, f)

        code = None
        try:
            self.proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, start_new_session=True)
            self.log("The game is running. Press Mark moment (or your hotkey) when something looks wrong.\n")
            with open(os.path.join(folder, "game.log"), "w") as out:
                out.write("# time = seconds since the game started (same clock as markers.txt)\n")
                for raw in self.proc.stdout:
                    t = time.time() - self.start_time
                    line = raw.decode("utf-8", "replace").rstrip("\n")
                    out.write("%9.3f  %s\n" % (t, line))
                    self.lines += 1
                    if self.lines % 50 == 0:
                        out.flush()
                    self.tail("%9.3f  %s" % (t, line))
            code = self.proc.wait()
        except OSError as e:
            self.log("Could not start it: %s\n" % e)
        ended = time.time()
        self._clear_active()

        if self.gsr and self.gsr.poll() is None:
            self.log("Saving the video ...\n")
            self.gsr.send_signal(signal.SIGINT)
            try:
                self.gsr.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.gsr.kill()

        info.append("ended:      %s (%.0f s played)" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                                        ended - self.start_time))
        crashed = False
        if code is None:
            info.append("exit:       did not start")
        elif code < 0 or code >= 128:
            sig = -code if code < 0 else code - 128
            try:
                name = signal.Signals(sig).name
            except ValueError:
                name = "signal %d" % sig
            crashed = sig not in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
            info.append("exit:       %s (%s)" % (name, "CRASH" if crashed else "stopped"))
        else:
            info.append("exit:       code %d%s" % (code, "" if code == 0 else " (error)"))
        if gsr_start:
            off = self.start_time - gsr_start
            info.append("video:      started %.1f s before the game: video time = game.log time + %.1f s "
                        "(roughly, the recorder needs a moment to start)" % (off, off))

        if crashed and shutil.which("coredumpctl"):
            time.sleep(2)       # systemd-coredump needs a moment
            since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.start_time - 1))
            cd = run_quiet(["coredumpctl", "--no-pager", "info", "-S", since], 60)
            if cd:
                with open(os.path.join(folder, "coredump.txt"), "w") as f:
                    f.write("\n".join(cd.splitlines()[:600]) + "\n")
                info.append("coredump:   coredump.txt")

        for p in copies:
            if os.path.exists(p) and os.path.getmtime(p) != before_copy[p]:
                shutil.copy2(p, os.path.join(folder, os.path.basename(p)))
                info.append("copied:     %s" % p)
        after = snapshot(watch, folder)
        written = []
        for p, (m, s) in sorted(after.items()):
            if before.get(p, (None, None))[0] == m or p.startswith(folder) or s > 200 * 1024 * 1024:
                continue
            if p in copies:
                continue
            rel = os.path.relpath(p, HOME)
            dest = os.path.join(folder, "written", rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            try:
                shutil.copy2(p, dest)
                written.append("~/" + rel)
            except OSError:
                pass
        if written:
            info.append("written:    files the game wrote or changed (copies in written/):")
            info += ["   " + w for w in written[:60]]
        with open(os.path.join(folder, "info.txt"), "w") as f:
            f.write("\n".join(info) + "\n")
        summary = self.summary(folder, info, code)
        with open(os.path.join(folder, "summary.txt"), "w") as f:
            f.write(summary)
        self.done(summary, folder)

    def summary(self, folder, info, code):
        out = ["%s - %s" % (self.profile["title"], os.path.basename(folder))]
        out += [l for l in info if l.startswith(("exit:", "ended:", "WARNING:", "coredump:", "video:"))]
        mk = os.path.join(folder, "markers.txt")
        if os.path.exists(mk):
            out += ["", "Marks:"] + ["  " + l.rstrip() for l in open(mk) if not l.startswith("#")]
        stats = frame_stats(folder)
        if stats:
            out += ["", "Frame timing:"] + ["  " + s for s in stats]
        checks = self.profile.get("check", DEFAULT_CHECK)
        important, warns = [], []
        try:
            with open(os.path.join(folder, "game.log"), errors="replace") as f:
                for line in f:
                    body = line[11:]
                    if any(c in body for c in checks):
                        important.append(line.rstrip()[:170])
                    elif WARN_WORDS.search(body):
                        warns.append(line.rstrip()[:170])
        except OSError:
            pass
        out += ["", "Important lines from game.log:"] + (important[-20:] or ["  (none)"])
        if warns:
            out += ["", "Warning-like lines (%d, last 15):" % len(warns)] + warns[-15:]
        out += ["", "Files: " + ", ".join(sorted(os.listdir(folder)))]
        return "\n".join(out) + "\n"


def write_notes(folder, text):
    if not folder or not os.path.isdir(folder):
        return
    path = os.path.join(folder, "notes.txt")
    if text.strip():
        with open(path, "w") as f:
            f.write(text.strip() + "\n")
    elif os.path.exists(path):
        os.remove(path)


def claude_note(folder, title, notes_text):
    short = folder.replace(HOME, "~")
    marks = []
    mk = os.path.join(folder, "markers.txt")
    if os.path.exists(mk):
        for l in open(mk):
            m = re.search(r"\((\d+:\d+\.\d)\)", l)
            if m and not l.startswith("#"):
                marks.append(m.group(1))
    txt = "New %s run to look at: %s" % (title, short)
    if marks:
        txt += "\nI marked problems at %s." % ", ".join(marks)
    if notes_text.strip():
        txt += "\nWhat I saw: %s" % notes_text.strip()
    return txt + "\n"


# ----------------------------------------------------------------------------------- settings

def load_settings():
    try:
        with open(SETTINGS) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(s):
    os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=1)
    os.replace(tmp, SETTINGS)


# ----------------------------------------------------------------------------------- terminal

def cli(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Recomp Recorder (no window)")
    ap.add_argument("--cli", required=True, metavar="PROJECT")
    ap.add_argument("--program")
    ap.add_argument("--command")
    ap.add_argument("--cwd")
    ap.add_argument("--video", default="none", choices=["none", "full", "clips"])
    a = ap.parse_args(argv)
    project = os.path.abspath(os.path.expanduser(a.cli))
    prof = profile_for(project)
    progs = rank_programs(project, find_programs(project), prof)
    program = os.path.abspath(a.program) if a.program else (progs[0] if progs else None)
    if not program:
        sys.exit("No program found in %s" % project)
    cwd, command = default_command(project, program, prof)
    if a.cwd:
        cwd = os.path.abspath(a.cwd)
    if a.command:
        command = a.command
    result = {}
    run = Run(project, program, cwd, command, {"video": a.video, "shots": False, "mangohud": False},
              lambda t: print(t, end="", flush=True), lambda line: None,
              lambda s, folder: result.update(summary=s, folder=folder))
    run._safe_run()
    print(result.get("summary", ""))
    print("Run folder: %s" % result.get("folder"))


# ----------------------------------------------------------------------------------- window

def gui():
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk, Gdk, GLib, Pango
    except (ImportError, ValueError):
        msg = ("Recomp Recorder needs GTK for Python. Install it once with:\n"
               "  sudo pacman -S --needed python-gobject gtk3")
        print(msg, file=sys.stderr)
        if shutil.which("kdialog"):
            subprocess.run(["kdialog", "--error", msg])
        sys.exit(1)

    settings = load_settings()
    per = settings.setdefault("projects", {})
    state = {"run": None, "folder": None, "title": ""}
    tail = collections.deque(maxlen=400)
    tail_dirty = [False]

    win = Gtk.Window(title="Recomp Recorder %s" % VERSION)
    win.set_default_size(980, 760)
    win.set_border_width(10)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    win.add(box)

    grid = Gtk.Grid(column_spacing=10, row_spacing=8)
    box.pack_start(grid, False, False, 0)

    def label(text):
        l = Gtk.Label(label=text, xalign=0)
        return l

    grid.attach(label("Game project:"), 0, 0, 1, 1)
    proj_combo = Gtk.ComboBoxText()
    proj_combo.set_hexpand(True)
    grid.attach(proj_combo, 1, 0, 1, 1)
    refresh_btn = Gtk.Button(label="Refresh")
    grid.attach(refresh_btn, 2, 0, 1, 1)

    grid.attach(label("Program:"), 0, 1, 1, 1)
    prog_combo = Gtk.ComboBoxText()
    grid.attach(prog_combo, 1, 1, 1, 1)
    other_btn = Gtk.Button(label="Other file...")
    grid.attach(other_btn, 2, 1, 1, 1)
    stale_label = Gtk.Label(xalign=0)
    stale_label.set_line_wrap(True)
    grid.attach(stale_label, 1, 2, 2, 1)

    grid.attach(label("Run in folder:"), 0, 3, 1, 1)
    cwd_entry = Gtk.Entry()
    grid.attach(cwd_entry, 1, 3, 1, 1)
    reset_btn = Gtk.Button(label="Default command")
    grid.attach(reset_btn, 2, 3, 1, 1)

    grid.attach(label("Command:"), 0, 4, 1, 1)
    cmd_view = Gtk.TextView()
    cmd_view.set_monospace(True)
    cmd_view.set_wrap_mode(Gtk.WrapMode.CHAR)
    csw = Gtk.ScrolledWindow()
    csw.set_min_content_height(64)
    csw.add(cmd_view)
    grid.attach(csw, 1, 4, 2, 1)
    hint = Gtk.Label(xalign=0)
    hint.set_markup("<small>Paste a command from Claude as it is (a <tt>cd</tt> line and <tt>&gt; file 2&gt;&amp;1</tt> "
                    "are handled). <tt>{out}</tt> or <tt>$OUT</tt> = this run's folder. Remembered per game.</small>")
    hint.set_line_wrap(True)
    grid.attach(hint, 1, 5, 2, 1)

    opts_box = Gtk.Box(spacing=14)
    grid.attach(label("Also record:"), 0, 6, 1, 1)
    grid.attach(opts_box, 1, 6, 2, 1)
    video_combo = Gtk.ComboBoxText()
    for key, text in (("none", "No video"), ("clips", "Video: last 30 s at each Mark"),
                      ("full", "Video: whole run")):
        video_combo.append(key, text)
    video_combo.set_active_id(settings.get("video", "none"))
    shots_chk = Gtk.CheckButton(label="Screenshot at each Mark")
    shots_chk.set_active(settings.get("shots", True))
    mango_chk = Gtk.CheckButton(label="MangoHud frame-time log")
    mango_chk.set_active(settings.get("mangohud", False))
    mango_chk.set_sensitive(shutil.which("mangohud") is not None)
    for w in (video_combo, shots_chk, mango_chk):
        opts_box.pack_start(w, False, False, 0)
    if not shutil.which("gpu-screen-recorder"):
        video_combo.set_tooltip_text("Needs gpu-screen-recorder (see README)")
    if not shutil.which("spectacle"):
        shots_chk.set_sensitive(False)

    buttons = Gtk.Box(spacing=8)
    box.pack_start(buttons, False, False, 0)
    run_btn = Gtk.Button(label="  Play & record  ")
    run_btn.get_child().modify_font(Pango.FontDescription("Sans Bold 13"))
    mark_btn = Gtk.Button(label="Mark moment")
    stop_btn = Gtk.Button(label="Stop game")
    open_btn = Gtk.Button(label="Open run folder")
    copy_btn = Gtk.Button(label="Copy note for Claude")
    runs_btn = Gtk.Button(label="All runs")
    for b in (run_btn, mark_btn, stop_btn, open_btn, copy_btn, runs_btn):
        buttons.pack_start(b, False, False, 0)
    for b in (mark_btn, stop_btn, open_btn, copy_btn):
        b.set_sensitive(False)
    clock = Gtk.Label(xalign=1)
    clock.modify_font(Pango.FontDescription("Monospace Bold 13"))
    buttons.pack_end(clock, False, False, 0)

    status = Gtk.Label(xalign=0)
    status.modify_font(Pango.FontDescription("Sans 11"))
    status.set_line_wrap(True)
    box.pack_start(status, False, False, 0)

    box.pack_start(label("What did you see? (saved as notes.txt - type before, during or after the game)"),
                   False, False, 0)
    notes = Gtk.TextView()
    notes.set_wrap_mode(Gtk.WrapMode.WORD)
    nsw = Gtk.ScrolledWindow()
    nsw.set_min_content_height(70)
    nsw.add(notes)
    box.pack_start(nsw, False, False, 0)

    view = Gtk.TextView()
    view.set_editable(False)
    view.set_monospace(True)
    sw = Gtk.ScrolledWindow()
    sw.add(view)
    box.pack_start(sw, True, True, 0)
    buf = view.get_buffer()

    def log(text):
        def add():
            buf.insert(buf.get_end_iter(), text)
            view.scroll_to_iter(buf.get_end_iter(), 0, False, 0, 0)
            return False
        GLib.idle_add(add)

    def on_tail(line):
        tail.append(line)
        tail_dirty[0] = True

    def tick():
        r = state["run"]
        if r and r.start_time:
            marks = 0
            mk = os.path.join(r.folder, "markers.txt")
            if os.path.exists(mk):
                marks = sum(1 for l in open(mk) if l.startswith("mark"))
            clock.set_text("%s  %d mark%s" % (fmt_time(time.time() - r.start_time), marks, "" if marks == 1 else "s"))
        if tail_dirty[0]:
            tail_dirty[0] = False
            buf.set_text("\n".join(tail) + "\n")
            view.scroll_to_iter(buf.get_end_iter(), 0, False, 0, 0)
        return True

    GLib.timeout_add(300, tick)

    projects, programs = [], []

    def get_cmd():
        b = cmd_view.get_buffer()
        s, e = b.get_bounds()
        return b.get_text(s, e, False)

    def set_cmd(text):
        cmd_view.get_buffer().set_text(text)

    def cur_project():
        i = proj_combo.get_active()
        return projects[i][1] if 0 <= i < len(projects) else None

    def cur_program():
        i = prog_combo.get_active()
        return programs[i] if 0 <= i < len(programs) else None

    def fill_projects():
        nonlocal projects
        projects = list_projects()
        proj_combo.remove_all()
        for name, path, known in projects:
            p = profile_for(path)
            proj_combo.append_text("%s   (%s)" % (p["title"], name) if known else name)
        last = settings.get("last_project")
        idx = next((i for i, t in enumerate(projects) if t[1] == last), 0)
        if projects:
            proj_combo.set_active(idx)
        else:
            status.set_text("No game projects found in %s" % PROJECTS)

    def fill_programs(select=None):
        nonlocal programs
        project = cur_project()
        if not project:
            return
        prof = profile_for(project)
        programs = rank_programs(project, find_programs(project), prof)
        saved = per.get(project, {})
        if select and select not in programs:
            programs.insert(0, select)
        elif saved.get("program") and saved["program"] not in programs and os.path.exists(saved["program"]):
            programs.insert(0, saved["program"])
        prog_combo.remove_all()
        for p in programs:
            stamp = time.strftime("%b %d %H:%M", time.localtime(os.path.getmtime(p)))
            prog_combo.append_text("%s   (built %s)" % (os.path.relpath(p, project), stamp))
        want = select or saved.get("program")
        prog_combo.set_active(programs.index(want) if want in programs else (0 if programs else -1))
        if not programs:
            stale_label.set_markup("<i>No playable build found - build it first, or use Other file...</i>")
            run_btn.set_sensitive(False)

    def on_project(_):
        project = cur_project()
        if project:
            settings["last_project"] = project
            fill_programs()

    def on_program(_):
        project, program = cur_project(), cur_program()
        if not project or not program:
            return
        run_btn.set_sensitive(state["run"] is None)
        saved = per.get(project, {})
        if saved.get("program") == program and saved.get("command"):
            cwd_entry.set_text(saved.get("cwd", ""))
            set_cmd(saved["command"])
        else:
            cwd, cmd = default_command(project, program, profile_for(project))
            cwd_entry.set_text(cwd)
            set_cmd(cmd)
        warn = stale_warning(project, program)
        stale_label.set_markup('<span foreground="#c0392b">%s</span>' % GLib.markup_escape_text(warn)
                               if warn else "")

    def on_reset(_):
        project, program = cur_project(), cur_program()
        if project and program:
            cwd, cmd = default_command(project, program, profile_for(project))
            cwd_entry.set_text(cwd)
            set_cmd(cmd)
            per.pop(project, None)
            save_settings(settings)

    def on_other(_):
        d = Gtk.FileChooserDialog(title="Choose the program or AppImage", parent=win,
                                  action=Gtk.FileChooserAction.OPEN)
        d.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        d.set_current_folder(cur_project() or PROJECTS)
        if d.run() == Gtk.ResponseType.OK:
            fill_programs(d.get_filename())
        d.destroy()

    def save_notes():
        if state["folder"]:
            s, e = notes.get_buffer().get_bounds()
            write_notes(state["folder"], notes.get_buffer().get_text(s, e, False))

    def finished(summary, folder):
        def ui():
            r = state["run"]
            state["run"] = None
            state["folder"] = folder
            if r and r.folder:
                # store the cleaned command (pasted 'cd' line folded into "Run in")
                per[r.project] = {"program": r.program, "cwd": r.cwd, "command": r.command}
                save_settings(settings)
                if cur_project() == r.project:
                    cwd_entry.set_text(r.cwd)
                    set_cmd(r.command)
            save_notes()
            tail.clear()
            buf.set_text(summary)
            status.set_markup("<b>Done.</b> %s\nType what you saw above, then <b>Copy note for Claude</b> and "
                              "paste it into a chat." % GLib.markup_escape_text(folder or ""))
            clock.set_text("")
            for b in (run_btn, open_btn, copy_btn, proj_combo, prog_combo, refresh_btn):
                b.set_sensitive(True)
            for b in (mark_btn, stop_btn):
                b.set_sensitive(False)
            return False
        GLib.idle_add(ui)

    def on_run(_):
        project, program = cur_project(), cur_program()
        if not project or not program or state["run"]:
            return
        opts = {"video": video_combo.get_active_id() or "none", "shots": shots_chk.get_active(),
                "mangohud": mango_chk.get_active() and mango_chk.get_sensitive(),
                "capture": settings.get("capture"), "fps": settings.get("fps", 60),
                "audio": settings.get("video_audio", True)}
        settings.update(video=opts["video"], shots=opts["shots"], mangohud=opts["mangohud"])
        per[project] = {"program": program, "cwd": cwd_entry.get_text(), "command": get_cmd()}
        save_settings(settings)
        if state["folder"]:
            save_notes()
            notes.get_buffer().set_text("")
        state["folder"] = None
        state["title"] = profile_for(project)["title"]
        buf.set_text("")
        tail.clear()
        status.set_markup("<b>Running.</b> Press <b>Mark moment</b> (or your hotkey) when something looks wrong, "
                          "then close the game normally.")
        run_btn.set_sensitive(False)
        for b in (open_btn, copy_btn, proj_combo, prog_combo, refresh_btn):
            b.set_sensitive(False)
        mark_btn.set_sensitive(True)
        stop_btn.set_sensitive(True)
        r = Run(project, program, cwd_entry.get_text(), get_cmd(), opts, log, on_tail, finished)
        state["run"] = r
        r.start()

    def on_mark(_):
        msg = do_mark("button")
        log(msg + "\n")
        status.set_markup("<b>Running.</b> %s" % GLib.markup_escape_text(msg))

    def on_copy(_):
        if not state["folder"]:
            return
        save_notes()
        s, e = notes.get_buffer().get_bounds()
        text = claude_note(state["folder"], state["title"], notes.get_buffer().get_text(s, e, False))
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        status.set_markup("<b>Copied:</b> %s" % GLib.markup_escape_text(text.strip()))

    def on_notes_changed(_):
        if state["folder"] and state["run"] is None:
            save_notes()

    def on_close(*_):
        if state["run"]:
            state["run"].stop()
        save_notes()
        per_p = cur_project()
        if per_p and cur_program() and not state["run"]:
            per[per_p] = {"program": cur_program(), "cwd": cwd_entry.get_text(), "command": get_cmd()}
        save_settings(settings)
        Gtk.main_quit()

    proj_combo.connect("changed", on_project)
    prog_combo.connect("changed", on_program)
    refresh_btn.connect("clicked", lambda _: fill_projects())
    other_btn.connect("clicked", on_other)
    reset_btn.connect("clicked", on_reset)
    run_btn.connect("clicked", on_run)
    mark_btn.connect("clicked", on_mark)
    stop_btn.connect("clicked", lambda _: state["run"] and state["run"].stop())
    open_btn.connect("clicked", lambda _: state["folder"] and subprocess.Popen(["xdg-open", state["folder"]]))
    runs_btn.connect("clicked", lambda _: (os.makedirs(RUNS, exist_ok=True), subprocess.Popen(["xdg-open", RUNS])))
    copy_btn.connect("clicked", on_copy)
    notes.get_buffer().connect("changed", on_notes_changed)
    win.connect("destroy", on_close)

    fill_projects()
    if not status.get_text():
        status.set_text("Pick the game and the program, then press Play & record.")
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    if "--mark" in sys.argv:
        print(do_mark("hotkey", notify=True))
    elif "--cli" in sys.argv:
        cli(sys.argv[1:])
    else:
        gui()

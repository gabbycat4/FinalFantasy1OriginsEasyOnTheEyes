#!/usr/bin/env python3
"""Recomp Save Mover - find a recomp's saves and copy them between the Projects folder and the AppImage.

Why it exists: the same game keeps two separate sets of saves.
  * Played from ~/Projects (the test build): the saves are inside the project's build folder.
  * Played as an AppImage: the saves are NOT beside the AppImage (except Vay and Lunar); they are in
    ~/.local/share/<game>, wherever the .AppImage file itself is.

What it does: pick a game, see both sets with their dates, press an arrow button. It only copies,
it never deletes, and every file it is about to replace is put in backups/ first (Undo brings it back).

Window:   python3 recomp_save_mover.py
Terminal: python3 recomp_save_mover.py --list        (prints every game and where its saves are)
"""
import filecmp
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

APP_NAME = "Recomp Save Mover"
HOME = os.path.expanduser("~")
PROJECTS = os.environ.get("SAVEMOVER_PROJECTS", os.path.join(HOME, "Projects"))
GAMES_DIR = os.environ.get("SAVEMOVER_GAMES", os.path.join(HOME, "Games"))
DATA_HOME = os.environ.get("SAVEMOVER_DATA", os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share"))
BACKUPS = os.environ.get("SAVEMOVER_BACKUPS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups"))

# title, project folder, save folders in the project, save folder of the AppImage (in ~/.local/share),
# file name pattern of an AppImage that keeps "userdata" beside itself (Vay, Lunar), program names.
GAMES = [
    ("Final Fantasy II", "FinalFantasyIISNESRecomp", ["build-port/saves"], "FF2EyeComfort/saves", "FinalFantasyII-*", None, ["FinalFantasyIISNESRecomp"]),
    ("Final Fantasy Mystic Quest", "FinalFantasyMysticQuestSNESRecomp", ["build-port/saves"], "FFMQEyeComfort/saves", "FinalFantasyMysticQuest-*", None, ["FinalFantasyMysticQuestSNESRecomp"]),
    ("Final Fantasy I (Origins)", "FF1OriginsRecomp", ["saves"], "FF1-Origins-Easy-on-the-Eyes/saves", "FF1-Origins*", None, ["FF1Origins_Recompiled"]),
    ("Lagoon", "LagoonSNESRecomp", ["build-port/saves", "build-release/linux/saves"], "LagoonEyeComfort/saves", "Lagoon*", None, ["LagoonSNESRecomp"]),
    ("Albert Odyssey", "AlbertOdessyRecomp", ["saves"], "AlbertOdysseyEyeComfort/saves", "AlbertOdyssey*", None, ["saturn", "AlbertOdysseyRecomp"]),
    ("Vay", "VayRecomp", ["build/native/runtime"], None, "Vay*", "userdata", ["VayRecomp"]),
    ("Lunar: Eternal Blue", "LunarEternalBlueRecomp", ["build/native/runtime"], None, "LunarEternalBlue*", "userdata", ["LunarRecomp"]),
    ("Warriors of the Eternal Sun", "WarriorsOfTheEternalSunRecomp", ["build", "build-release"], "WarriorsOfTheEternalSunRecomp", "WarriorsOfTheEternalSun*", None, ["WotESRecomp"]),
    ("SawGod (SaGa)", "SawGodEasyOnTheEyes-data", ["saves"], "sawgod/sawgod/saves", "SawGod*", None, ["sawgod"]),
    ("Ninja Gaiden", "NinjaGaiden1Recomp", ["build-play/saves"], "NinjaGaiden1Recomp/bin/saves", "NinjaGaiden1*", None, ["ng1recomp"]),
    ("Ninja Gaiden II", "NinjaGaiden2Recomp", ["build-play/saves"], "NG2Recomp/bin/saves", "NinjaGaiden2*", None, ["ng2recomp"]),
    ("Mega Man 2", "megaman2recomp", ["build-play/saves"], "MegaMan2Recomp/bin/saves", "Megaman2*", None, ["mm2recomp"]),
    ("Contra", "ContraRecomp", ["build-play/saves"], "ContraRecomp/bin/saves", "Contra*", None, ["contrarecomp"]),
    ("Double Dragon II", "DD2Recomp", ["build-play/saves"], "DD2Recomp/bin/saves", "DD2*", None, ["dd2recomp"]),
    ("DuckTales", "DuckTalesRecomp", ["build-play/saves"], "DuckTales Recompiled/bin/saves", "DuckTales*", None, ["ducktales"]),
    ("Battletoads", "BattletoadsRecomp", ["build-play/saves"], "BattletoadsRecomp/bin/saves", "Battletoads*", None, ["battletoadsrecomp"]),
    ("Blades of Steel", "BOSRecomp", ["build-play/saves"], "BOSRecomp/bin/saves", "BladesOfSteel*", None, ["bosrecomp"]),
    ("Yo! Noid", "YoNoidRecomp", ["build-play/saves"], "YoNoidRecomp/bin/saves", "YoNoid*", None, ["yonoidrecomp"]),
]

# The save files of all the engines. {stem} = the ROM's file name: those games name their saves after the ROM,
# which can be called differently in the two places, so the copy gets the name the other side looks for.
STEM = r"(?P<stem>.+)"
RULES = [  # (pattern relative to the save folder, label, order, "main" = the game's own save / "state" = save state)
    (r"save\.srm", lambda m: "In-game save", 0, "main"),
    (STEM + r"\.srm", lambda m: "In-game save", 0, "main"),
    (r"(lunar|vay)\.brm", lambda m: "In-game save (Sega CD backup memory)", 0, "main"),
    (r"card(?P<n>[12])\.mcd", lambda m: "Memory card %s" % m["n"], 0, "main"),
    (r"slot(?P<n>\d+)\.toml", lambda m: "In-game save, slot %s" % m["n"], 0, "main"),
    (r"auto\.toml", lambda m: "Autosave", 1, "main"),
    (r"store\.toml", lambda m: "Save list (goes with the slots)", 2, "main"),
    (r"lagoon-(?P<n>exploration|scenery)\.maps?", lambda m: "Explored map (%s)" % m["n"], 3, "main"),
    (r"save(?P<n>\d)\.sav", lambda m: "Save state F%d" % (int(m["n"]) + 1), 10, "state"),
    (STEM + r"\.slot(?P<n>\d+)\.cycstate", lambda m: "Save state %d" % int(m["n"]), 10, "state"),
    (STEM + r"\.cycstate", lambda m: "Save state (quick)", 9, "state"),
    (r"backup\.bin", lambda m: "In-game saves (the crystals)", 0, "main"),
    (r"state-(?P<n>[1-5])\.sav", lambda m: "Save state %s" % m["n"], 10, "state"),
    (r"state-undo\.sav", lambda m: "Save state (undo)", 11, "state"),
    (r"DuckTales\.native-state", lambda m: "Save state", 10, "state"),
    (r"native_save_(?P<n>\d+)\.bin", lambda m: "Save state %s" % m["n"], 10, "state"),
    (r"states/\w+_state_(?P<n>\d+)\.bin", lambda m: "Save state %s" % m["n"], 10, "state"),
    (r"openbios/state_\w+_slot(?P<n>\d+)\.pst", lambda m: "Save state %d" % (int(m["n"]) + 1), 10, "state"),
    (r"openbios/state_\w+_undo\.pst", lambda m: "Save state (undo)", 11, "state"),
    (r"openbios/state_\w+\.pst", lambda m: "Save state (quick)", 10, "state"),
]
RULES = [(re.compile(p + r"\Z"), l, o, k) for p, l, o, k in RULES]


class SaveError(Exception):
    pass


def tilde(p):
    return "~" + p[len(HOME):] if p == HOME or p.startswith(HOME + os.sep) else p


def when(t):
    return time.strftime("%a %b %d %Y, %H:%M", time.localtime(t))


class Place:
    """One folder where a game keeps its saves (it may not exist yet)."""

    def __init__(self, root, label, only=None):
        self.root, self.label = root, label
        self.only = only            # Sega CD games can share one folder: take this game's files only

    def rom_stem(self):
        """The ROM's file name without its ending, from rom.cfg beside the program."""
        for d in (self.root, os.path.dirname(self.root)):
            try:
                with open(os.path.join(d, "rom.cfg"), errors="replace") as f:
                    line = f.readline().strip()
            except OSError:
                continue
            if line:
                return os.path.splitext(os.path.basename(line.replace("\\", "/")))[0]
        return None

    def _files(self):
        out = []
        for d, sub in ((self.root, ""), (os.path.join(self.root, "states"), "states/"), (os.path.join(self.root, "openbios"), "openbios/")):
            try:
                names = os.listdir(d)
            except OSError:
                continue
            for n in names:
                p = os.path.join(d, n)
                if os.path.isfile(p):
                    out.append((sub + n, p))
        return out

    def scan(self):
        """{key: Save}. key is the same on both sides even when the ROM is named differently."""
        found = []
        for rel, path in self._files():
            if self.only and not rel.replace("states/", "", 1).startswith(self.only):
                continue
            for rx, label, order, kind in RULES:
                m = rx.match(rel)
                if m:
                    stem = m.groupdict().get("stem")
                    key = "{stem}" + rel[len(stem):] if stem is not None else rel
                    found.append((key, stem, Save(key, rel, path, label(m), order, kind)))
                    break
        stems = {}
        for _, s, sv in found:
            if s is not None:
                stems[s] = max(stems.get(s, 0), sv.mtime)
        use = self.rom_stem()
        if use not in stems:
            use = max(stems, key=stems.get) if stems else None
        self.file_stem = use
        return {k: sv for k, s, sv in found if s is None or s == use}

    def target(self, key, source_stem):
        """Where a save with this key belongs in this place."""
        if key.startswith("{stem}"):
            self.scan()
            stem = self.rom_stem() or self.file_stem or source_stem
            key = stem + key[len("{stem}"):]
        return os.path.join(self.root, *key.split("/"))


class Save:
    def __init__(self, key, rel, path, label, order, kind):
        self.key, self.rel, self.path, self.label, self.order, self.kind = key, rel, path, label, order, kind
        self.mtime = os.path.getmtime(path)


def companions(path):
    """The little picture that belongs to a save state, as (file, how to name it for another save state)."""
    if path.endswith(".pst"):
        return path[:-4] + ".thumb"
    return path + ".thumb"


# ------------------------------------------------------------------ finding the games
class Game:
    def __init__(self, title, project, subdirs, data, pattern, portable, exes):
        self.title, self.exes = title, exes
        self.project_places, self.app_places = [], []
        proot = os.path.join(PROJECTS, project)
        only = {"Vay": "vay", "Lunar: Eternal Blue": "lunar"}.get(title)
        for s in subdirs:
            p = os.path.join(proot, s)
            # the folder with the saves, or at least the folder that the test build runs in
            if os.path.isdir(p) or (os.path.basename(p) == "saves" and os.path.isdir(os.path.dirname(p)) and s != "saves"):
                self.project_places.append(Place(p, s, only))
        self.appimages = find_appimages(pattern)
        if data:
            d = os.path.join(DATA_HOME, data)
            if os.path.isdir(os.path.join(DATA_HOME, data.split("/")[0])) or self.appimages or self.project_places:
                self.app_places.append(Place(d, "the AppImage's own folder"))
        if portable:
            seen = set()
            for a in self.appimages:
                d = os.path.join(os.path.dirname(a), portable)
                if d not in seen:
                    seen.add(d)
                    self.app_places.append(Place(d, "AppImage in " + tilde(os.path.dirname(a)), only))

    def running(self):
        """Is this game open? It writes its save when it closes and would overwrite the copy."""
        for pid in filter(str.isdigit, os.listdir("/proc")):
            names = []
            try:
                names.append(os.path.basename(os.readlink("/proc/%s/exe" % pid)).replace(" (deleted)", ""))
            except OSError:
                pass
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as f:
                    names.append(os.path.basename(f.read().split(b"\0")[0].decode(errors="replace")))
            except OSError:
                pass
            if any(n in self.exes for n in names):
                return True
        return False


_appimages = None


def find_appimages(pattern):
    """AppImages in ~/Games, ~/Projects/<project> and the plasma send folder whose name starts like the pattern."""
    global _appimages
    if _appimages is None:
        _appimages = []
        for root, depth in ((GAMES_DIR, 3), (PROJECTS, 1), (os.path.join(PROJECTS, "PlasmaTVtest", "to-plasma"), 0)):
            for d in range(depth + 1):
                _appimages += glob.glob(os.path.join(glob.escape(root), *(["*"] * d), "*.[Aa]pp[Ii]mage"))
        _appimages = sorted(set(_appimages), key=lambda p: (not p.startswith(GAMES_DIR + os.sep), p))
    if not pattern:
        return []
    start = pattern.rstrip("*").lower()
    return [a for a in _appimages if os.path.basename(a).lower().startswith(start)]


def find_new_projects(known):
    """Recomps made after this program: read the AppImage's save folder from the project's AppRun."""
    out = []
    for run in sorted(glob.glob(os.path.join(glob.escape(PROJECTS), "*", "packaging", "linux", "AppRun"))
                      + glob.glob(os.path.join(glob.escape(PROJECTS), "*", "scripts", "release", "AppRun"))):
        proj = os.path.relpath(run, PROJECTS).split(os.sep)[0]
        if proj in known or any(proj.startswith(k) for k in ("SawGod",)):
            continue
        try:
            with open(run, errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        m = re.search(r"\.local/share\}?/([^}\"\n]+)\}?\"", text)
        subs = [s for s in ("build-port/saves", "build-play/saves") if os.path.isdir(os.path.join(PROJECTS, proj, os.path.dirname(s)))]
        if not m or not subs:
            continue
        data = m.group(1) + ("/bin/saves" if 'cd "$DATA/bin"' in text else "/saves")
        exe = re.findall(r'exec "[^"]*/([^"/]+)"', text)
        out.append((proj, proj, subs, data, None, None, exe[-1:]))
    return out


def all_games():
    global _appimages
    _appimages = None
    specs = GAMES + find_new_projects({g[1] for g in GAMES})
    games = [Game(*s) for s in specs]
    return [g for g in games if g.project_places or g.app_places]


def resolve_folder(folder):
    """A folder the user picked by hand: use it, or the save folder inside it."""
    for sub in ("", "saves", "bin/saves", "userdata", "build-port/saves", "build-play/saves", "build/native/runtime"):
        p = os.path.join(folder, sub) if sub else folder
        if os.path.isdir(p) and Place(p, "").scan():
            return p
    return folder


# ------------------------------------------------------------------ copying
def safe_copy(src, dst):
    """Copy under a temporary name, compare, then put it in place: never a half-written save."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".savemover-tmp"
    try:
        shutil.copy2(src, tmp)
        if not filecmp.cmp(src, tmp, shallow=False):
            raise SaveError("The copy of %s does not match the original." % os.path.basename(src))
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def new_backup_dir(title):
    base = os.path.join(BACKUPS, re.sub(r"[^\w.-]+", "_", title).strip("_"), time.strftime("%Y-%m-%d_%H%M%S"))
    d, n = base, 2
    while os.path.exists(d):
        d, n = "%s_%d" % (base, n), n + 1
    os.makedirs(d)
    return d


def copy_saves(title, src, dst, keys):
    """Copy the saves in keys from place src to place dst. Returns (number of saves, backup folder)."""
    if os.path.realpath(src.root) == os.path.realpath(dst.root):
        raise SaveError("Both sides are the same folder.")
    have = src.scan()
    jobs = []
    for k in keys:
        s = have.get(k)
        if not s:
            continue
        to = dst.target(k, src.file_stem)
        jobs.append((s.path, to))
        pic, to_pic = companions(s.path), companions(to)
        if s.kind == "state" and os.path.isfile(pic):
            jobs.append((pic, to_pic))
    if not jobs:
        raise SaveError("Nothing to copy.")
    backup = new_backup_dir(title)
    record = {"title": title, "from": src.root, "to": dst.root, "files": []}
    # every backup first, so a problem here changes nothing
    for i, (_, to) in enumerate(jobs):
        kept = None
        if os.path.exists(to):
            kept = "%02d_%s" % (i, os.path.basename(to))
            safe_copy(to, os.path.join(backup, kept))
        record["files"].append({"file": to, "backup": kept})
    with open(os.path.join(backup, "undo.json"), "w") as f:
        json.dump(record, f, indent=2)
    for frm, to in jobs:
        safe_copy(frm, to)
    return sum(1 for k in keys if k in have), backup


def last_copy():
    """The newest backup folder that was not undone yet, with its record."""
    for j in sorted(glob.glob(os.path.join(glob.escape(BACKUPS), "*", "*", "undo.json")),
                    key=os.path.getmtime, reverse=True):
        try:
            with open(j) as f:
                return os.path.dirname(j), json.load(f)
        except (OSError, ValueError):
            continue
    return None, None


def undo(folder, record):
    """Put the files back as they were before the copy. What is there now is kept in <backup>/undone/."""
    aside = os.path.join(folder, "undone")
    os.makedirs(aside, exist_ok=True)
    for i, e in enumerate(record["files"]):
        if os.path.exists(e["file"]):
            safe_copy(e["file"], os.path.join(aside, "%02d_%s" % (i, os.path.basename(e["file"]))))
    for e in record["files"]:
        if e["backup"]:
            safe_copy(os.path.join(folder, e["backup"]), e["file"])
        elif os.path.exists(e["file"]):
            os.remove(e["file"])            # was not there before the copy; it is in undone/ now
    os.replace(os.path.join(folder, "undo.json"), os.path.join(folder, "undone.json"))


def same_file(a, b):
    return filecmp.cmp(a.path, b.path, shallow=False)


def print_list():
    for g in all_games():
        print("\n%s%s" % (g.title, "   (RUNNING)" if g.running() else ""))
        for side, places in (("Projects", g.project_places), ("AppImage", g.app_places)):
            for p in places:
                saves = sorted(p.scan().values(), key=lambda s: (s.order, s.key))
                print("  %s: %s%s" % (side, tilde(p.root), "" if saves else "   (no saves yet)"))
                for s in saves:
                    print("      %-38s %s   %s" % (s.label, when(s.mtime), s.rel))
        for a in g.appimages:
            print("  .AppImage file: %s" % tilde(a))


# ------------------------------------------------------------------ window (GTK 3)
def gui():
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk, Gdk, GLib, Pango
    except (ImportError, ValueError):
        print("GTK for Python is missing. Run:  bash install.sh   (beside this file)", file=sys.stderr)
        return 1

    win = Gtk.Window(title=APP_NAME)
    win.set_default_size(980, 620)
    win.set_border_width(12)
    win.set_icon_name("document-save-as")
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    win.add(root)

    top = Gtk.Box(spacing=8)
    root.pack_start(top, False, False, 0)
    top.pack_start(Gtk.Label(label="Game:"), False, False, 0)
    combo = Gtk.ComboBoxText()
    top.pack_start(combo, True, True, 0)
    refresh = Gtk.Button(label="Refresh")
    top.pack_start(refresh, False, False, 0)

    st = {"games": [], "game": None, "left": None, "right": None, "extra": {}}

    def open_folder(path):
        while path and not os.path.isdir(path):
            path = os.path.dirname(path)
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    class Side:
        def __init__(self, title, name, box):
            self.name = name
            self.places = []
            frame = Gtk.Frame(label=" %s " % title)
            box.pack_start(frame, True, True, 0)
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            b.set_border_width(8)
            frame.add(b)
            self.pick = Gtk.ComboBoxText()
            for c in self.pick.get_cells():
                c.set_property("ellipsize", Pango.EllipsizeMode.MIDDLE)
            b.pack_start(self.pick, False, False, 0)
            self.note = Gtk.Label(xalign=0)
            self.note.set_line_wrap(True)
            self.note.set_selectable(True)
            self.note.set_max_width_chars(48)
            b.pack_start(self.note, False, False, 0)
            row = Gtk.Box(spacing=6)
            b.pack_end(row, False, False, 0)
            self.open = Gtk.Button(label="Open this folder")
            self.other = Gtk.Button(label="Other folder...")
            row.pack_start(self.open, False, False, 0)
            row.pack_start(self.other, False, False, 0)
            self.open.connect("clicked", lambda _: self.place() and open_folder(self.place().root))
            self.other.connect("clicked", self.choose)
            self.sig = self.pick.connect("changed", lambda _: show())

        def place(self):
            i = self.pick.get_active()
            return self.places[i] if 0 <= i < len(self.places) else None

        def fill(self, places, want=None):
            self.places = list(places)
            self.pick.handler_block(self.sig)
            self.pick.remove_all()
            for p in self.places:
                self.pick.append_text(tilde(p.root))
            roots = [p.root for p in self.places]
            if want not in roots and self.places:      # the first one is the usual one (~/Games before ~/Projects)
                want = self.places[0].root
            self.pick.set_active(roots.index(want) if want in roots else -1)
            self.pick.handler_unblock(self.sig)

        def choose(self, _):
            d = Gtk.FileChooserDialog(title="Choose the folder with the saves", parent=win,
                                      action=Gtk.FileChooserAction.SELECT_FOLDER)
            d.add_buttons("_Cancel", Gtk.ResponseType.CANCEL, "_Select", Gtk.ResponseType.OK)
            start = self.place().root if self.place() else HOME
            while not os.path.isdir(start):
                start = os.path.dirname(start)
            d.set_current_folder(start)
            path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
            d.destroy()
            if path and st["game"]:
                path = resolve_folder(path)
                st["extra"].setdefault((st["game"].title, self.name), [])
                ex = st["extra"][(st["game"].title, self.name)]
                if path not in [p.root for p in self.places]:
                    ex.append(path)
                load_game(**{self.name: path})

    sides = Gtk.Box(spacing=10, homogeneous=True)
    root.pack_start(sides, False, False, 0)
    left = Side("Projects folder (test build)", "left", sides)
    right = Side("AppImage (the one in Games)", "right", sides)

    # tick, label, left date, right date, which is newer, key
    store = Gtk.ListStore(bool, str, str, str, str, str)
    view = Gtk.TreeView(model=store)
    tick = Gtk.CellRendererToggle()
    tick.set_property("activatable", True)

    def on_tick(_, path):
        store[path][0] = not store[path][0]
        buttons()
    tick.connect("toggled", on_tick)
    view.append_column(Gtk.TreeViewColumn("Copy", tick, active=0))
    for i, t in ((1, "Save"), (2, "In Projects"), (3, "In the AppImage"), (4, "")):
        c = Gtk.TreeViewColumn(t, Gtk.CellRendererText(), text=i)
        c.set_resizable(True)
        c.set_expand(i != 4)
        view.append_column(c)
    sw = Gtk.ScrolledWindow()
    sw.set_shadow_type(Gtk.ShadowType.IN)
    sw.set_vexpand(True)
    sw.add(view)
    root.pack_start(sw, True, True, 0)

    bar = Gtk.Box(spacing=8, homogeneous=True)
    root.pack_start(bar, False, False, 0)
    to_right = Gtk.Button(label="Copy  Projects  →  AppImage")
    to_left = Gtk.Button(label="Copy  AppImage  →  Projects")
    for b in (to_right, to_left):
        b.set_size_request(-1, 44)
        bar.pack_start(b, True, True, 0)

    bottom = Gtk.Box(spacing=8)
    root.pack_start(bottom, False, False, 0)
    status = Gtk.Label(xalign=0)
    status.set_line_wrap(True)
    bottom.pack_start(status, True, True, 0)
    undo_b = Gtk.Button(label="Undo last copy")
    back_b = Gtk.Button(label="Open backups")
    bottom.pack_end(back_b, False, False, 0)
    bottom.pack_end(undo_b, False, False, 0)

    def ask(title, text, choices, kind=Gtk.MessageType.QUESTION):
        d = Gtk.MessageDialog(transient_for=win, modal=True, message_type=kind, buttons=Gtk.ButtonsType.NONE, text=title)
        d.format_secondary_text(text)
        for label, rid in choices:
            d.add_button(label, rid)
        d.set_default_response(choices[-1][1])
        r = d.run()
        d.destroy()
        return r

    def tell(title, text, kind=Gtk.MessageType.INFO):
        ask(title, text, [("OK", 1)], kind)

    def ticked():
        return [r[5] for r in store if r[0]]

    def buttons():
        l, r = left.place(), right.place()
        keys = ticked()
        ls, rs = (l.scan() if l else {}), (r.scan() if r else {})
        to_right.set_sensitive(bool(l and r and any(k in ls for k in keys)))
        to_left.set_sensitive(bool(l and r and any(k in rs for k in keys)))
        undo_b.set_sensitive(last_copy()[0] is not None)

    def show(message=None):
        store.clear()
        l, r, g = left.place(), right.place(), st["game"]
        ls, rs = (l.scan() if l else {}), (r.scan() if r else {})
        allk = {**rs, **ls}
        for k in sorted(allk, key=lambda k: (allk[k].order, k)):
            a, b = ls.get(k), rs.get(k)
            if a and b:
                verdict = "same save" if same_file(a, b) else \
                          "Projects is newer" if a.mtime > b.mtime else "AppImage is newer"
            else:
                verdict = "only in Projects" if a else "only in the AppImage"
            store.append([verdict != "same save", allk[k].label, when(a.mtime) if a else "-",
                          when(b.mtime) if b else "-", verdict, k])
        for side, place, saves in ((left, l, ls), (right, r, rs)):
            if not place:
                side.note.set_text("No saves found here. Use Other folder... if you know where they are.")
            elif saves:
                side.note.set_text("%d save file%s. Last played: %s" % (
                    len(saves), "" if len(saves) == 1 else "s", when(max(s.mtime for s in saves.values()))))
            else:
                side.note.set_text("No saves here yet.")
            side.open.set_sensitive(place is not None)
        if g and g.appimages:
            right.note.set_text(right.note.get_text() + "\nThe game itself: " + tilde(g.appimages[0]))
        status.set_text(message or ("" if allk else "This game has no saves in either place."))
        buttons()

    def load_game(left_=None, right_=None, message=None, **kw):
        left_, right_ = kw.get("left", left_), kw.get("right", right_)
        i = combo.get_active()
        g = st["games"][i] if 0 <= i < len(st["games"]) else None
        if g is not st["game"]:
            pass
        elif g:                                         # keep what is chosen now
            left_ = left_ or (left.place() and left.place().root)
            right_ = right_ or (right.place() and right.place().root)
        st["game"] = g
        if not g:
            return
        for side, places, want in ((left, g.project_places, left_), (right, g.app_places, right_)):
            extra = [Place(p, "your choice", {"Vay": "vay", "Lunar: Eternal Blue": "lunar"}.get(g.title)) for p in st["extra"].get((g.title, side.name), [])]
            side.fill(list(places) + extra, want)
        show(message)

    def load_all(message=None):
        old = st["game"].title if st["game"] else None
        st["games"] = all_games()
        st["game"] = None
        combo.handler_block(csig)
        combo.remove_all()
        for g in st["games"]:
            combo.append_text(g.title)
        titles = [g.title for g in st["games"]]
        combo.set_active(titles.index(old) if old in titles else (0 if titles else -1))
        combo.handler_unblock(csig)
        if not titles:
            status.set_text("No recomps found in %s." % tilde(PROJECTS))
        load_game(message=message)

    def do_copy(src, dst, names):
        g = st["game"]
        if g.running():
            tell("Close the game first", "%s is running. It writes its save when it closes, which would replace the one "
                 "you copy. Close it and try again." % g.title, Gtk.MessageType.WARNING)
            return
        s, d = src.place(), dst.place()
        ss, ds = s.scan(), d.scan()
        keys = [k for k in ticked() if k in ss]
        newer = [k for k in keys if k in ds and ds[k].mtime > ss[k].mtime and not same_file(ss[k], ds[k])]
        replaced = [k for k in keys if k in ds]
        lines = ["%d save file%s from %s to %s." % (len(keys), "" if len(keys) == 1 else "s", names[0], names[1])]
        choices = [("Cancel", 0), ("Copy", 1)]
        if newer:
            lines.append("These were played more recently in %s and will be replaced:" % names[1])
            lines += ["   • %s:  %s  →  %s" % (ds[k].label, when(ds[k].mtime), when(ss[k].mtime)) for k in newer]
            choices = [("Cancel", 0), ("Copy all", 1)]
            if len(newer) < len(keys):
                choices.insert(1, ("Skip those", 2))
        if replaced:
            lines.append("The replaced files are kept in the backups folder, and Undo last copy puts them back.")
        answer = ask("Copy the saves of %s?" % g.title, "\n".join(lines), choices,
                     Gtk.MessageType.WARNING if newer else Gtk.MessageType.QUESTION)
        if answer not in (1, 2):
            return
        if answer == 2:
            keys = [k for k in keys if k not in newer]
        try:
            n, _ = copy_saves(g.title, s, d, keys)
        except (OSError, SaveError) as e:
            tell("The copy did not finish", "%s\n\nUndo last copy puts back anything that was already replaced." % e, Gtk.MessageType.ERROR)
            show()
            return
        load_game(message="Done: %d save%s copied to %s. Start the game there and load it." % (n, "" if n == 1 else "s", names[1]))

    NAMES = {"left": "Projects", "right": "the AppImage"}
    to_right.connect("clicked", lambda _: do_copy(left, right, (NAMES["left"], NAMES["right"])))
    to_left.connect("clicked", lambda _: do_copy(right, left, (NAMES["right"], NAMES["left"])))

    def on_undo(_):
        folder, rec = last_copy()
        if not folder:
            return
        for g in st["games"]:
            if g.title == rec["title"] and g.running():
                tell("Close the game first", "%s is running. Close it and try again." % g.title, Gtk.MessageType.WARNING)
                return
        if ask("Undo the last copy?", "%s: put the saves in\n%s\nback as they were before %s.\n\nAnything saved there since then "
               "is kept in the backups folder." % (rec["title"], tilde(rec["to"]), os.path.basename(folder).replace("_", " ", 1)),
               [("Cancel", 0), ("Undo", 1)]) != 1:
            return
        try:
            undo(folder, rec)
        except (OSError, SaveError) as e:
            tell("The undo did not finish", str(e), Gtk.MessageType.ERROR)
        load_all(message="Undone: %s is back as it was." % rec["title"])

    undo_b.connect("clicked", on_undo)

    def on_backups(_):
        os.makedirs(BACKUPS, exist_ok=True)
        open_folder(BACKUPS)
    back_b.connect("clicked", on_backups)
    refresh.connect("clicked", lambda _: load_all())
    csig = combo.connect("changed", lambda _: load_game())
    win.connect("destroy", lambda *_: Gtk.main_quit())
    load_all()
    win.show_all()
    want = os.environ.get("SAVEMOVER_GAME")
    if want in [g.title for g in st["games"]]:
        combo.set_active([g.title for g in st["games"]].index(want))
    gui.ui = dict(win=win, combo=combo, left=left, right=right, store=store, to_right=to_right, to_left=to_left,
                  undo=undo_b, status=status)
    Gtk.main()
    return 0


if __name__ == "__main__":
    if "--list" in sys.argv[1:]:
        print_list()
        sys.exit(0)
    sys.exit(gui())

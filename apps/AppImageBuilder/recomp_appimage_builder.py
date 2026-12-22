#!/usr/bin/env python3
"""Recomp AppImage Builder - one window to build the AppImage of any recomp project.

Every recomp project keeps its own packaging rules in tools/release/make_appimage.sh
(what goes in, what must never go in: ROMs, BIOS, discs, saves, logs). This program does
not replace those rules; it runs them for you:

  1. pick the project folder (projects in ~/Projects with that script are listed),
  2. optionally build the game first (e.g. "python3 tools/lunar_generate.py build"),
  3. older AppImages in the folder are moved to old-appimages/<date>/ (never deleted),
  4. the project's make_appimage.sh runs, its output shown live,
  5. the new AppImage (+ .sha256) is copied to a send folder for Warpinator.

Window:   python3 recomp_appimage_builder.py
Terminal: python3 recomp_appimage_builder.py --cli ~/Projects/LunarEternalBlueRecomp [--build] [--send DIR]

Settings (last project, build command per project, send folder):
  ~/.config/recomp-appimage-builder/settings.json
"""
import glob
import hashlib
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time

APP_NAME = "Recomp AppImage Builder"
SCRIPT = os.path.join("tools", "release", "make_appimage.sh")
PROJECTS = os.path.expanduser("~/Projects")
CONFIG_DIR = os.path.expanduser("~/.config/recomp-appimage-builder")
CONFIG = os.path.join(CONFIG_DIR, "settings.json")
DEFAULT_SEND = os.path.join(PROJECTS, "PlasmaTVtest", "to-plasma")


# ---------------------------------------------------------------- shared logic
def load_settings():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(s):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=2)
    os.replace(tmp, CONFIG)


def find_projects(root=PROJECTS):
    out = []
    try:
        names = sorted(os.listdir(root), key=str.lower)
    except OSError:
        return out
    for n in names:
        p = os.path.join(root, n)
        if os.path.isdir(p) and os.path.isfile(os.path.join(p, SCRIPT)):
            out.append(p)
    return out


def guess_build_command(folder):
    """A sensible default; the user can change it (saved per project)."""
    gens = sorted(glob.glob(os.path.join(folder, "tools", "*_generate.py")))
    if gens:
        return "python3 tools/%s build" % os.path.basename(gens[0])
    if os.path.isfile(os.path.join(folder, "build", "native", "build.ninja")):
        return "cmake --build build/native"
    return ""   # the project's script builds the game itself


def script_notes(folder):
    """The comment block at the top of make_appimage.sh (what it builds and needs)."""
    lines = []
    try:
        with open(os.path.join(folder, SCRIPT)) as f:
            for i, line in enumerate(f):
                if i == 0 and line.startswith("#!"):
                    continue
                if not line.startswith("#"):
                    break
                lines.append(line[1:].strip())
    except OSError:
        return "No %s in this folder - this project has no AppImage recipe yet." % SCRIPT
    return "\n".join(lines).strip()


def top_appimages(folder):
    return sorted(glob.glob(os.path.join(folder, "*.AppImage")))


def move_old_appimages(folder, log):
    olds = top_appimages(folder)
    if not olds:
        return
    dest = os.path.join(folder, "old-appimages", time.strftime("%Y-%m-%d_%H%M%S"))
    os.makedirs(dest, exist_ok=True)
    for a in olds:
        for p in (a, a + ".sha256"):
            if os.path.exists(p):
                shutil.move(p, os.path.join(dest, os.path.basename(p)))
                log("Moved aside: %s -> old-appimages/%s/\n" % (os.path.basename(p), os.path.basename(dest)))


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class Job:
    """Runs the steps in a thread; log(text) and done(ok, appimage_or_None, message) are callbacks."""

    def __init__(self, folder, build_cmd, do_build, move_old, send_dir, log, done):
        self.folder, self.build_cmd, self.do_build = folder, build_cmd.strip(), do_build
        self.move_old, self.send_dir, self.log, self.done = move_old, send_dir, log, done
        self.proc = None
        self.stopped = False

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except OSError:
                pass

    def _step(self, title, cmd):
        self.log("\n=== %s\n$ %s\n" % (title, cmd))
        self.proc = subprocess.Popen(["bash", "-lc", cmd], cwd=self.folder, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, bufsize=1,
                                     start_new_session=True, errors="replace")
        for line in self.proc.stdout:
            self.log(line)
        rc = self.proc.wait()
        self.log("(%s finished with exit code %d)\n" % (title, rc))
        return rc == 0 and not self.stopped

    def _run(self):
        try:
            if not os.path.isfile(os.path.join(self.folder, SCRIPT)):
                return self.done(False, None, "This folder has no %s." % SCRIPT)
            started = time.time()
            if self.do_build and self.build_cmd:
                if not self._step("Build the game", self.build_cmd):
                    return self.done(False, None, "Stopped." if self.stopped else "The build failed - see the log.")
            if self.move_old:
                move_old_appimages(self.folder, self.log)
            if not self._step("Make the AppImage", "bash " + shlex.quote(SCRIPT)):
                return self.done(False, None, "Stopped." if self.stopped else "make_appimage.sh failed - see the log.")
            new = [a for a in top_appimages(self.folder) if os.path.getmtime(a) >= started - 1]
            if not new:
                return self.done(False, None, "The script finished but no new .AppImage appeared in the folder.")
            app = max(new, key=os.path.getmtime)
            sha_file = app + ".sha256"
            if not os.path.exists(sha_file):
                with open(sha_file, "w") as f:
                    f.write("%s  %s\n" % (sha256_of(app), os.path.basename(app)))
            size = os.path.getsize(app) / (1024 * 1024)
            msg = "Built %s (%.1f MB)" % (os.path.basename(app), size)
            if self.send_dir:
                os.makedirs(self.send_dir, exist_ok=True)
                for p in (app, sha_file):
                    shutil.copy2(p, os.path.join(self.send_dir, os.path.basename(p)))
                self.log("Copied to the send folder: %s\n" % self.send_dir)
                msg += " - copied to %s" % self.send_dir
            self.log("\n%s\n" % msg)
            self.done(True, app, msg)
        except Exception as e:  # keep the window alive, show what happened
            self.log("\nError: %r\n" % (e,))
            self.done(False, None, "Error: %s" % e)


def open_path(path):
    subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------- terminal mode
def cli(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="recomp_appimage_builder.py --cli")
    ap.add_argument("folder")
    ap.add_argument("--build", action="store_true", help="build the game first (saved or guessed command)")
    ap.add_argument("--build-cmd", default=None)
    ap.add_argument("--send", default=None, help="copy the AppImage here (default: no copy)")
    ap.add_argument("--keep-old", action="store_true", help="don't move older AppImages aside")
    a = ap.parse_args(argv)
    folder = os.path.abspath(os.path.expanduser(a.folder))
    s = load_settings()
    cmd = a.build_cmd or s.get("projects", {}).get(folder, {}).get("build_cmd") or guess_build_command(folder)
    result = {}
    ev = threading.Event()

    def done(ok, app, msg):
        result.update(ok=ok, msg=msg)
        ev.set()
    job = Job(folder, cmd, a.build, not a.keep_old, os.path.expanduser(a.send) if a.send else "",
              lambda t: (sys.stdout.write(t), sys.stdout.flush()), done)
    job.start()
    try:
        ev.wait()
    except KeyboardInterrupt:
        job.stop(); ev.wait()
    print(result.get("msg", ""))
    return 0 if result.get("ok") else 1


# ---------------------------------------------------------------- window (GTK 3)
def gui():
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk, GLib, Pango
    except (ImportError, ValueError):
        msg = ("GTK for Python is missing. Install it with:\n  sudo apt install python3-gi gir1.2-gtk-3.0\n"
               "or use the terminal mode:\n  python3 recomp_appimage_builder.py --cli <project folder>")
        print(msg, file=sys.stderr)
        if shutil.which("zenity"):
            subprocess.call(["zenity", "--error", "--title", APP_NAME, "--text", msg])
        return 1

    settings = load_settings()
    settings.setdefault("projects", {})

    win = Gtk.Window(title=APP_NAME)
    win.set_default_size(900, 680)
    win.set_border_width(10)
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    win.add(root)

    grid = Gtk.Grid(column_spacing=8, row_spacing=6)
    root.pack_start(grid, False, False, 0)

    def label(t):
        l = Gtk.Label(label=t, xalign=0)
        return l

    # project
    grid.attach(label("Project:"), 0, 0, 1, 1)
    combo = Gtk.ComboBoxText()
    combo.set_hexpand(True)
    grid.attach(combo, 1, 0, 1, 1)
    other = Gtk.Button(label="Other folder...")
    grid.attach(other, 2, 0, 1, 1)
    folders = []

    # build
    build_chk = Gtk.CheckButton(label="Build the game first:")
    grid.attach(build_chk, 0, 1, 1, 1)
    build_entry = Gtk.Entry()
    build_entry.set_placeholder_text("(empty = the AppImage script builds the game itself)")
    grid.attach(build_entry, 1, 1, 2, 1)

    # send folder
    send_chk = Gtk.CheckButton(label="Copy it to:")
    grid.attach(send_chk, 0, 2, 1, 1)
    send_entry = Gtk.Entry()
    send_entry.set_text(settings.get("send_dir", DEFAULT_SEND))
    grid.attach(send_entry, 1, 2, 1, 1)
    send_pick = Gtk.Button(label="Choose...")
    grid.attach(send_pick, 2, 2, 1, 1)
    send_chk.set_active(settings.get("send_on", True))

    move_chk = Gtk.CheckButton(label="Move older AppImages in the project folder to old-appimages/ first (needed: the scripts refuse to overwrite)")
    move_chk.set_active(settings.get("move_old", True))
    grid.attach(move_chk, 0, 3, 3, 1)

    # what the project's script says
    notes = Gtk.Label(xalign=0, yalign=0)
    notes.set_line_wrap(True)
    notes.set_selectable(True)
    notes_frame = Gtk.Frame(label=" What this project's make_appimage.sh does ")
    notes_box = Gtk.ScrolledWindow()
    notes_box.set_min_content_height(110)
    notes_box.add(notes)
    notes_frame.add(notes_box)
    root.pack_start(notes_frame, False, True, 0)

    # buttons
    bar = Gtk.Box(spacing=6)
    root.pack_start(bar, False, False, 0)
    go = Gtk.Button(label="Build AppImage")
    go.get_style_context().add_class("suggested-action")
    stop = Gtk.Button(label="Stop")
    stop.set_sensitive(False)
    open_proj = Gtk.Button(label="Open project folder")
    open_send = Gtk.Button(label="Open send folder")
    warp = Gtk.Button(label="Open Warpinator")
    warp.set_sensitive(shutil.which("warpinator") is not None)
    for b in (go, stop, open_proj, open_send, warp):
        bar.pack_start(b, False, False, 0)

    status = Gtk.Label(label="Pick a project, then Build AppImage.", xalign=0)
    status.set_ellipsize(Pango.EllipsizeMode.END)
    root.pack_start(status, False, False, 0)

    # log
    view = Gtk.TextView()
    view.set_editable(False)
    view.set_monospace(True)
    view.set_wrap_mode(Gtk.WrapMode.CHAR)
    buf = view.get_buffer()
    end_mark = buf.create_mark("end", buf.get_end_iter(), False)
    sw = Gtk.ScrolledWindow()
    sw.set_vexpand(True)
    sw.add(view)
    root.pack_start(sw, True, True, 0)

    state = {"job": None, "folder": None}

    def current():
        i = combo.get_active()
        return folders[i] if 0 <= i < len(folders) else None

    def remember():
        f = state["folder"]
        if f:
            settings["projects"].setdefault(f, {})
            settings["projects"][f]["build_cmd"] = build_entry.get_text()
            settings["projects"][f]["build_on"] = build_chk.get_active()
            settings["last"] = f
        settings["send_dir"] = send_entry.get_text()
        settings["send_on"] = send_chk.get_active()
        settings["move_old"] = move_chk.get_active()
        try:
            save_settings(settings)
        except OSError:
            pass

    def show_project(*_):
        remember()                                    # the previous project's choices
        f = current()
        state["folder"] = f
        if not f:
            return
        p = settings["projects"].get(f, {})
        cmd = p.get("build_cmd")
        build_entry.set_text(guess_build_command(f) if cmd is None else cmd)
        build_chk.set_active(p.get("build_on", bool(build_entry.get_text())))
        notes.set_text(script_notes(f))
        olds = top_appimages(f)
        status.set_text("%s%s" % (f, "  -  %d older AppImage(s) in the folder" % len(olds) if olds else ""))

    def fill(select=None):
        folders[:] = find_projects()
        for extra in settings.get("extra_folders", []):
            if os.path.isdir(extra) and extra not in folders:
                folders.append(extra)
        if select and select not in folders:
            folders.append(select)
        combo.handler_block(cid)
        combo.remove_all()
        for f in folders:
            combo.append_text(os.path.basename(f) if os.path.dirname(f) == PROJECTS else f)
        combo.handler_unblock(cid)
        want = select or settings.get("last")
        combo.set_active(folders.index(want) if want in folders else (0 if folders else -1))

    cid = combo.connect("changed", show_project)

    def pick_folder(title, start):
        d = Gtk.FileChooserDialog(title=title, parent=win, action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_buttons("_Cancel", Gtk.ResponseType.CANCEL, "_Select", Gtk.ResponseType.OK)
        if start and os.path.isdir(start):
            d.set_current_folder(start)
        r = d.run()
        path = d.get_filename() if r == Gtk.ResponseType.OK else None
        d.destroy()
        return path

    def on_other(_):
        p = pick_folder("Recomp project folder", PROJECTS)
        if p:
            ex = settings.setdefault("extra_folders", [])
            if p not in ex and os.path.dirname(p) != PROJECTS:
                ex.append(p)
            fill(select=p)
    other.connect("clicked", on_other)

    def on_send_pick(_):
        p = pick_folder("Send folder (Warpinator)", send_entry.get_text())
        if p:
            send_entry.set_text(p)
    send_pick.connect("clicked", on_send_pick)

    def log(text):
        def add():
            buf.insert(buf.get_end_iter(), text)
            buf.move_mark(end_mark, buf.get_end_iter())
            view.scroll_to_mark(end_mark, 0.0, False, 0, 1)
            return False
        GLib.idle_add(add)

    def busy(on):
        go.set_sensitive(not on)
        stop.set_sensitive(on)
        for w in (combo, other, build_chk, build_entry, send_chk, send_entry, send_pick, move_chk):
            w.set_sensitive(not on)

    def done(ok, app, msg):
        def fin():
            busy(False)
            state["job"] = None
            status.set_text(("OK: " if ok else "FAILED: ") + msg)
            return False
        GLib.idle_add(fin)

    def on_go(_):
        f = current()
        if not f:
            status.set_text("No project selected.")
            return
        remember()
        buf.set_text("")
        status.set_text("Working on %s ..." % os.path.basename(f))
        busy(True)
        job = Job(f, build_entry.get_text(), build_chk.get_active(), move_chk.get_active(),
                  os.path.expanduser(send_entry.get_text()) if send_chk.get_active() else "", log, done)
        state["job"] = job
        job.start()
    go.connect("clicked", on_go)

    stop.connect("clicked", lambda _: state["job"] and state["job"].stop())
    open_proj.connect("clicked", lambda _: current() and open_path(current()))

    def on_open_send(_):
        p = os.path.expanduser(send_entry.get_text())
        os.makedirs(p, exist_ok=True)
        open_path(p)
    open_send.connect("clicked", on_open_send)
    warp.connect("clicked", lambda _: subprocess.Popen(["warpinator"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))

    def on_delete(*_):
        if state["job"]:
            state["job"].stop()
        remember()
        return False
    win.connect("delete-event", on_delete)
    win.connect("destroy", lambda *_: Gtk.main_quit())

    fill()
    if not folders:
        status.set_text("No project with %s found in %s - use Other folder..." % (SCRIPT, PROJECTS))
    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        sys.exit(cli(sys.argv[2:]))
    sys.exit(gui())

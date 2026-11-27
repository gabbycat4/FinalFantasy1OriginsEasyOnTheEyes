#!/usr/bin/env python3
"""FF1 Origins recomp measurements over the PSXRecomp debug server (127.0.0.1:4370).

Start the game with the server on:   PSX_DEBUG_SERVER=1 ./build-release/FF1Origins_Recompiled

  findcam  Walk on the world map with the D-pad (right, stop, down, stop, left,
           stop, up, stop). Samples RAM 4x a second plus the pad state of every
           frame, then lists the RAM values that move with left/right (camera X)
           and up/down (camera Y). Also reports how often the game flips its
           picture (60 or 30 new pictures a second). RAM is never saved to disk.

  motion   Records the world-map camera on EVERY frame (per-frame RAM snapshots
           of 0x80191900..+128: X at +0x14, Y at +0x18, found by findcam on
           Nov 27) plus the pad, guest-frame wall times and present spans.
           Walk normally; afterwards it reads every frame back (as long as the
           recording; keep the game open) and writes a CSV + report.

Nothing here changes game state; it only reads (motion arms the server's
per-frame snapshot slots 0/1, a debug-server setting).
"""
import argparse, json, os, socket, sys, time
from collections import Counter

RAM_BASE = 0x80000000
RAM_LEN = 0x200000
UP, RIGHT, DOWN, LEFT = 0x10, 0x20, 0x40, 0x80
NAMES = {UP: "U", RIGHT: "R", DOWN: "D", LEFT: "L"}


class Debug:
    """The server answers ONE request per TCP connection, then closes it
    (runtime/src/debug_server.c io_thread_main), so connect per command."""
    def __init__(self, port):
        self.port = port
        self.id = 0
        self.cmd("history")   # fails early with a clear message if the game is not running

    def cmd(self, name, **kw):
        self.id += 1
        req = dict(id=self.id, cmd=name, **kw)
        try:
            s = socket.create_connection(("127.0.0.1", self.port), timeout=60)
        except OSError as e:
            raise SystemExit(f"cannot reach the debug server on port {self.port} ({e}); "
                             "is the game running with PSX_DEBUG_SERVER=1?")
        with s, s.makefile("rb") as f:
            s.sendall((json.dumps(req, separators=(",", ":")) + "\n").encode())
            line = f.readline()
        if not line:
            raise SystemExit(f"{name}: the debug server closed the connection without an answer")
        r = json.loads(line)
        if not r.get("ok"):
            raise RuntimeError(f"{name}: {r.get('error') or r.get('err')}")
        return r

    def close(self):
        pass


def newest_frame(d):
    return int(d.cmd("history")["newest"])


def pads(d, lo, hi):
    out = {}
    while lo <= hi:
        e = min(hi, lo + 199)
        for t in d.cmd("frame_timeseries", start=lo, end=e)["ts"]:
            if t:
                out[int(t["f"])] = int(t["pad"], 16)
        lo = e + 1
    return out


def pressed(pad, active_low):
    return (~pad & 0xFFFF) if active_low else pad


def findcam(args):
    d = Debug(args.port)
    f_a = newest_frame(d); time.sleep(0.5); f_b = newest_frame(d)
    if f_b <= f_a:
        raise SystemExit("The game's frame record is not advancing: this is a RELEASE build. Measure with\n"
                         "the debug build instead:  PSX_DEBUG_SERVER=1 ./build-dev/FF1Origins_Recompiled")
    print("Connected. Stand still on the WORLD MAP, then use the D-pad (not the stick):")
    print("  hold RIGHT ~4 s, stop ~2 s, DOWN ~4 s, stop ~2 s, LEFT ~4 s, stop ~2 s, UP ~4 s, stop.")
    print(f"Recording for {args.seconds} s (Ctrl+C ends early)...")
    samples = []   # (frame, bytes)
    padmap = {}
    last = newest_frame(d)
    t_end = time.time() + args.seconds
    try:
        while time.time() < t_end:
            f0 = newest_frame(d)
            ram = bytes.fromhex(d.cmd("read_ram", addr=f"0x{RAM_BASE:08X}", len=RAM_LEN)["hex"])
            f1 = newest_frame(d)
            samples.append((f1, ram))
            if f1 > last:
                padmap.update(pads(d, last + 1, f1))
                last = f1
            sys.stdout.write(f"\r  samples {len(samples):3d}  frame {f1}  read {f1 - f0} frames   ")
            sys.stdout.flush()
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    print()
    first_f, last_f = samples[0][0], samples[-1][0]
    try:
        gp1 = d.cmd("gp1_dump", frame_lo=first_f, frame_hi=last_f, count=200000)["entries"]
    except Exception as e:  # noqa: BLE001
        gp1 = []
        print("gp1_dump failed:", e)
    d.close()

    report = []
    say = lambda s="": (print(s), report.append(s))
    vals = list(padmap.values())
    active_low = Counter(vals).most_common(1)[0][0] & 0xF0 == 0xF0 if vals else True
    say(f"frames {first_f}..{last_f} ({last_f - first_f + 1}), {len(samples)} RAM samples, "
        f"pad frames {len(padmap)}, pad active_low={active_low}")

    def held(f):
        p = padmap.get(f)
        return None if p is None else pressed(p, active_low) & 0xF0

    labels = []
    for i in range(len(samples) - 1):
        fa, fb = samples[i][0], samples[i + 1][0]
        if fb <= fa:
            labels.append(None); continue
        hs = [held(f) for f in range(fa + 1, fb + 1)]
        before = [held(f) for f in range(max(fa - 40, first_f), fa + 1)]
        if any(h is None for h in hs):
            labels.append(None)
        elif all(h == 0 for h in hs) and all((h or 0) == 0 for h in before):
            labels.append("S")
        elif len(set(hs)) == 1 and hs[0] in NAMES:
            labels.append(NAMES[hs[0]])
        else:
            labels.append(None)
    say("segments: " + " ".join(f"{k}={v}" for k, v in sorted(Counter(l or "-" for l in labels).items())))

    def val(ram, o, w):
        return ram[o] if w == 1 else ram[o] | (ram[o + 1] << 8)

    def delta(a, b, w):
        m = 1 << (8 * w)
        x = (b - a) % m
        return x - m if x >= m // 2 else x

    def search(pos, neg, other):
        """Values that move one way on `pos`, the other way on `neg`, and not on `other`/still."""
        seed = next((i for i, l in enumerate(labels) if l in (pos, neg)), None)
        if seed is None:
            return []
        a, b = samples[seed][1], samples[seed + 1][1]
        cands = [o for o in range(RAM_LEN - 1) if a[o] != b[o] or a[o + 1] != b[o + 1]]
        out = []
        for w in (2, 1):
            for o in cands:
                good = bad = 0
                steps = []
                for i, l in enumerate(labels):
                    if l is None:
                        continue
                    dv = delta(val(samples[i][1], o, w), val(samples[i + 1][1], o, w), w)
                    nf = samples[i + 1][0] - samples[i][0]
                    if l == pos:
                        ok = dv > 0
                        if ok: steps.append(dv / nf)
                    elif l == neg:
                        ok = dv < 0
                        if ok: steps.append(-dv / nf)
                    else:   # other axis or still
                        ok = dv == 0
                    good += ok; bad += not ok
                n = good + bad
                if n and good / n >= 0.75:
                    steps.sort()
                    out.append((good / n, n, o, w, steps[len(steps) // 2] if steps else 0.0))
        # each value moves the opposite way too: report both signs
        out.sort(key=lambda t: (-t[0], -t[1], t[3] == 1))
        return out[:args.top * 4]

    for axis, pos, neg in (("X (right = +)", "R", "L"), ("Y (down = +)", "D", "U")):
        res = search(pos, neg, None)
        res_flip = search(neg, pos, None)
        say(f"\nCamera {axis} candidates: score, labelled segments, address, bytes, median step/frame")
        ranked = sorted(res + res_flip, key=lambda t: (-t[0], -t[1], t[2] & 1, t[3] == 1))
        kept, used = [], set()
        for t in ranked:   # one entry per address: drop overlapping byte/halfword views
            span = set(range(t[2], t[2] + t[3]))
            if span & used:
                continue
            kept.append(t); used |= span
        for sc, n, o, w, st in kept[:args.top]:
            first_v = val(samples[0][1], o, w); last_v = val(samples[-1][1], o, w)
            sign = "+" if (o, w) in {(c, e) for _, _, c, e, _ in res} else "-"
            say(f"  {sc:4.2f} {n:3d}  0x{RAM_BASE + o:08X}  {w}  {sign}{st:5.2f}/frame   {first_v} -> {last_v}")

    # Picture flips: GP1(05h) display start writes per frame
    starts = {}
    for e in gp1:
        v = int(e["val"], 16)
        if v >> 24 == 0x05:
            starts[int(e["frame"])] = v & 0x7FFFF
    say(f"\nGP1(05h) display-start writes: {len(starts)} frames with a write")
    changes, prev = [], None
    for f in sorted(starts):
        if starts[f] != prev:
            changes.append(f); prev = starts[f]
    gaps = Counter(b - a for a, b in zip(changes, changes[1:]))
    say("frames between picture flips: " + ", ".join(f"{g}:{c}" for g, c in sorted(gaps.items())[:12]))
    say("  (mostly 1 = a new picture every frame, 60/s; mostly 2 = 30/s)")
    other = Counter()
    for f in range(first_f, last_f + 1):
        p = padmap.get(f)
        if p is not None:
            other[pressed(p, active_low) & ~0xF0 & 0xFFFF] += 1
    say("other buttons held (mask:frames): " + ", ".join(f"{m:#06x}:{c}" for m, c in other.most_common(6)))

    os.makedirs(args.out_dir, exist_ok=True)
    name = time.strftime("findcam-%Y%m%d-%H%M%S")
    with open(os.path.join(args.out_dir, name + ".txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    with open(os.path.join(args.out_dir, name + ".json"), "w") as fh:
        json.dump({"sample_frames": [s[0] for s in samples], "labels": labels,
                   "flip_frames": changes}, fh)
    print(f"\nSaved {args.out_dir}/{name}.txt and .json")


CAM_BLOCK = 0x80191900
CAM_X, CAM_Y = 0x80191914, 0x80191918
TILE_BLOCK = 0x80083E50


def pct(v, q):
    if not v:
        return float("nan")
    v = sorted(v)
    return v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))]


def motion(args):
    d = Debug(args.port)
    f_a = newest_frame(d); time.sleep(0.5); f_b = newest_frame(d)
    if f_b <= f_a:
        raise SystemExit("The frame record is not advancing: use the debug build (build-dev).")
    d.cmd("set_snapshot", slot=0, addr=f"0x{CAM_BLOCK:08X}")
    d.cmd("set_snapshot", slot=1, addr=f"0x{TILE_BLOCK:08X}")
    start = newest_frame(d) + 2
    print(f"Recording {args.seconds} s from frame {start}. Walk on the world map now "
          "(long straight walks, turns, short taps, stops). Ctrl+C ends early.")
    try:
        t_end = time.time() + args.seconds
        while time.time() < t_end:
            time.sleep(0.5)
            sys.stdout.write(f"\r  frame {newest_frame(d)}   "); sys.stdout.flush()
    except KeyboardInterrupt:
        pass
    end = newest_frame(d)
    print(f"\nRecorded frames {start}..{end}. Reading them back (keep the game open)...")
    padmap = pads(d, start, end)
    rows = []
    for f in range(start, end + 1):
        try:
            hx = d.cmd("read_frame_ram", frame=f, addr=f"0x{CAM_X:08X}", len=8)["hex"]
        except RuntimeError:
            rows.append((f, None, None)); continue
        b = bytes.fromhex(hx)
        rows.append((f, b[0] | b[1] << 8, b[4] | b[5] << 8))
        if f % 120 == 0:
            sys.stdout.write(f"\r  read {f - start + 1}/{end - start + 1}   "); sys.stdout.flush()
    print()
    walls = {}
    fw = d.cmd("frame_wall_ring", n=200000)
    arr = fw["f"]; stride = fw.get("stride", 6)
    for i in range(0, len(arr), stride):
        if start <= arr[i] <= end:
            walls[arr[i]] = arr[i + 1]
    spans = [e for e in d.cmd("host_span_ring", n=65536)["events"]
             if e[1] == "frame_present" and start <= e[4] <= end]
    d.cmd("set_snapshot", slot=0, addr="0x0"); d.cmd("set_snapshot", slot=1, addr="0x0")

    active_low = True
    report = []
    say = lambda s="": (print(s), report.append(s))
    say(f"frames {start}..{end} ({end - start + 1}); camera read for "
        f"{sum(1 for r in rows if r[1] is not None)}; wall stamps {len(walls)}; present spans {len(spans)}")

    def wrap(dv):
        dv %= 4096
        return dv - 4096 if dv >= 2048 else dv

    csv = ["frame,wall_us,pad_dirs,x,y,dx,dy"]
    steps, holds_in_walk, jumps = Counter(), 0, []
    prev = None
    walk_frames = 0
    for f, x, y in rows:
        p = padmap.get(f)
        dirs = "" if p is None else "".join(n for b, n in NAMES.items() if pressed(p, active_low) & b)
        dx = dy = ""
        if x is not None and prev is not None and prev[1] is not None:
            dx, dy = wrap(x - prev[1]), wrap(y - prev[2])
            if dx or dy:
                walk_frames += 1
                steps[(abs(dx), abs(dy))] += 1
                if abs(dx) > 8 or abs(dy) > 8:
                    jumps.append((f, dx, dy))
        csv.append(f"{f},{walls.get(f, '')},{dirs},{'' if x is None else x},{'' if y is None else y},{dx},{dy}")
        prev = (f, x, y)
    # A "hold" = camera did not move on a frame between two moving frames (stop-go inside a walk)
    mv = [(r[0], r[1], r[2]) for r in rows if r[1] is not None]
    moving = [False]
    for a, b in zip(mv, mv[1:]):
        moving.append(a[1] != b[1] or a[2] != b[2])
    gaps = Counter()
    i = 0
    while i < len(moving):
        if not moving[i]:
            j = i
            while j < len(moving) and not moving[j]:
                j += 1
            if 0 < i and j < len(moving):
                gaps[j - i] += 1
            i = j
        else:
            i += 1
    say(f"\nCamera steps per frame while moving (|dx|,|dy| : frames), {walk_frames} moving frames:")
    say("  " + ", ".join(f"{k}:{v}" for k, v in steps.most_common(10)))
    say("Still stretches between two moving frames (length in frames : count) -- 1-3 inside a walk = stop-go/hitch:")
    say("  " + ", ".join(f"{k}:{v}" for k, v in sorted(gaps.items())[:15]))
    say(f"Jumps > 8 px in one frame (cuts: teleports, ship/airship, map changes): {len(jumps)} "
        + " ".join(f"f{f}({dx},{dy})" for f, dx, dy in jumps[:8]))

    wf = sorted(walls)
    iv = [(walls[b] - walls[a]) / 1000.0 for a, b in zip(wf, wf[1:]) if b == a + 1]
    say(f"\nGame step (guest frame) wall interval ms: median {pct(iv, .5):.2f}  p95 {pct(iv, .95):.2f}  "
        f"p99 {pct(iv, .99):.2f}  max {max(iv) if iv else float('nan'):.2f};  > 20 ms: {sum(v > 20 for v in iv)}"
        f",  > 25 ms: {sum(v > 25 for v in iv)}")
    durs = [e[3] / 1000.0 for e in spans]
    t0s = sorted(e[2] for e in spans)
    piv = [(b - a) / 1000.0 for a, b in zip(t0s, t0s[1:])]
    per_frame = Counter(Counter(e[4] for e in spans).values())
    say(f"Present call duration ms: median {pct(durs, .5):.2f}  p95 {pct(durs, .95):.2f}  max {max(durs) if durs else float('nan'):.2f}")
    say(f"Present start-to-start ms: median {pct(piv, .5):.2f}  p95 {pct(piv, .95):.2f}  p99 {pct(piv, .99):.2f}  "
        f"max {max(piv) if piv else float('nan'):.2f};  > 20 ms: {sum(v > 20 for v in piv)}")
    say("Presents per guest frame (count : frames): " + ", ".join(f"{k}:{v}" for k, v in sorted(per_frame.items())))
    say("(spans shorter than 50 us are not recorded by the runtime)")

    os.makedirs(args.out_dir, exist_ok=True)
    name = time.strftime("motion-%Y%m%d-%H%M%S")
    with open(os.path.join(args.out_dir, name + ".csv"), "w") as fh:
        fh.write("\n".join(csv) + "\n")
    with open(os.path.join(args.out_dir, name + ".txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    with open(os.path.join(args.out_dir, name + "-present.json"), "w") as fh:
        json.dump(spans, fh)
    print(f"\nSaved {args.out_dir}/{name}.txt, .csv and -present.json")


def timing(args):
    """Game-step wall timing from the always-on frame stamp ring: works in RELEASE builds
    (there every stamp says frame 0, so stamps are taken in ring order)."""
    d = Debug(args.port)
    t0 = d.cmd("frame_wall_ring", n=1)["total"]
    print(f"Recording {args.seconds} s of game-step timing (release or dev build). Walk on the world map.")
    try:
        time.sleep(args.seconds)
    except KeyboardInterrupt:
        pass
    r = d.cmd("frame_wall_ring", **{"from": t0, "n": 200000})
    arr, stride = r["f"], r.get("stride", 6)
    ts = [arr[i + 1] for i in range(0, len(arr), stride)]
    iv = [(b - a) / 1000.0 for a, b in zip(ts, ts[1:])]
    report = []
    say = lambda s="": (print(s), report.append(s))
    say(f"{len(ts)} game-step stamps over {(ts[-1] - ts[0]) / 1e6:.1f} s = {len(iv) / ((ts[-1] - ts[0]) / 1e6):.3f} steps/s")
    say(f"interval ms: median {pct(iv, .5):.2f}  p5 {pct(iv, .05):.2f}  p95 {pct(iv, .95):.2f}  p99 {pct(iv, .99):.2f}  "
        f"max {max(iv):.2f}")
    say(f"  off by > 2 ms: {sum(abs(v - 16.683) > 2 for v in iv)} ({100.0 * sum(abs(v - 16.683) > 2 for v in iv) / len(iv):.1f}%)"
        f";  > 20 ms: {sum(v > 20 for v in iv)};  > 25 ms: {sum(v > 25 for v in iv)};  > 33 ms: {sum(v > 33.4 for v in iv)}")
    b = Counter(round(v) for v in iv)
    say("histogram (ms : count): " + ", ".join(f"{k}:{c}" for k, c in sorted(b.items())))
    os.makedirs(args.out_dir, exist_ok=True)
    name = time.strftime("timing-%Y%m%d-%H%M%S")
    with open(os.path.join(args.out_dir, name + ".txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    with open(os.path.join(args.out_dir, name + ".json"), "w") as fh:
        json.dump(ts, fh)
    print(f"Saved {args.out_dir}/{name}.txt and .json")


def presentlog(args):
    """Report on PSX_PRESENT_LOG (display-clock present thread) and PSX_FRAME_WORK_LOG."""
    report = []
    say = lambda s="": (print(s), report.append(s))
    rows = []
    with open(args.present) as fh:
        next(fh)
        for line in fh:
            p = line.strip().split(",")
            if len(p) == 6:
                rows.append((float(p[0]), int(p[1]), int(p[2]), int(p[3]), float(p[4]), float(p[5])))
    rows = rows[args.skip:]
    if len(rows) < 10:
        say(f"PRESENTS: only {len(rows)} pictures in {args.present}: the display clock did not run "
            "(look for 'present thread: start failed' in the game's output).")
    ts = [r[0] for r in rows] if len(rows) >= 10 else []
    for _ in [0] if ts else []:
        present_report(rows, ts, say)
    if args.work:
        work_report(args, say)
    out = os.path.splitext(args.present)[0] + "-report.txt"
    with open(out, "w") as fh:
        fh.write("\n".join(report) + "\n")
    print(f"\nSaved {out}")


def present_report(rows, ts, say):
    iv = [(b - a) / 1000.0 for a, b in zip(ts, ts[1:])]
    dur = (ts[-1] - ts[0]) / 1e6
    refresh = pct(iv, .5)
    say(f"PRESENTS: {len(rows)} pictures over {dur:.1f} s = {len(rows) / dur:.1f} per second (refresh {refresh:.3f} ms)")
    say(f"  picture-to-picture ms: median {refresh:.3f}  p1 {pct(iv, .01):.2f}  p99 {pct(iv, .99):.2f}  max {max(iv):.2f}")
    late = sum(v > 1.5 * refresh for v in iv)
    say(f"  late pictures (> 1.5 refreshes): {late} ({100.0 * late / len(iv):.2f}%);  > 2.5 refreshes: "
        f"{sum(v > 2.5 * refresh for v in iv)}")
    per = Counter(r[1] for r in rows)
    seqs = sorted(per)[1:-1]
    hist = Counter(per[s] for s in seqs)
    missing = sum(1 for a, b in zip(seqs, seqs[1:]) for _ in range(b - a - 1))
    say("  refreshes per game picture (refreshes : pictures): " + ", ".join(f"{k}:{v}" for k, v in sorted(hist.items())))
    say(f"  game pictures never shown (dropped): {missing + sum(r[3] for r in rows)}")
    say(f"  present call ms: median {pct([r[4] for r in rows], .5):.2f}  p99 {pct([r[4] for r in rows], .99):.2f}")
    lates = [r[5] for r in rows if r[2]]
    say(f"  new picture shown after its due refresh: {sum(v > refresh for v in lates)} of {len(lates)}")


def work_report(args, say):
    if True:
        w = []
        with open(args.work) as fh:
            next(fh)
            for line in fh:
                p = line.strip().split(",")
                if len(p) == 3:
                    w.append((float(p[0]), float(p[1]), float(p[2])))
        w = w[args.skip // 4:]
        work = [x[1] for x in w]
        say(f"\nGAME STEP host work (emulation thread, excluding the pacer wait), {len(work)} steps:")
        say(f"  ms: median {pct(work, .5):.2f}  p95 {pct(work, .95):.2f}  p99 {pct(work, .99):.2f}  max {max(work):.2f}")
        say(f"  steps over 4.17 ms: {sum(v > 4.17 for v in work)};  over 8.3 ms: {sum(v > 8.34 for v in work)};"
            f"  over 16.7 ms: {sum(v > 16.68 for v in work)}")
        st = [x[0] for x in w]
        siv = [(b - a) / 1000.0 for a, b in zip(st, st[1:])]
        say(f"  game step start-to-start ms: median {pct(siv, .5):.2f}  p1 {pct(siv, .01):.2f}  p99 {pct(siv, .99):.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=4370)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("findcam")
    p.add_argument("--seconds", type=int, default=45)
    p.add_argument("--top", type=int, default=12)
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("motion")
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("timing")
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("presentlog")
    p.add_argument("present")
    p.add_argument("--work", default="")
    p.add_argument("--skip", type=int, default=240, help="pictures to skip at start (boot)")
    a = ap.parse_args()
    {"findcam": findcam, "motion": motion, "timing": timing, "presentlog": presentlog}[a.cmd](a)


if __name__ == "__main__":
    main()

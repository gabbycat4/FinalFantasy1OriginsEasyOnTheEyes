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


def _s11(v):
    v &= 0x7FF
    return v - 0x800 if v & 0x400 else v


def gp0_decode(op, w):
    """Kind, vertex list [(x,y)], tpage, clut for one GP0 command (first <=12 words)."""
    xy = lambda word: (_s11(word), _s11(word >> 16))
    tp = clut = None
    if 0x20 <= op <= 0x3F:
        tex, quad, gour = op & 4, op & 8, op & 0x10
        nv = 4 if quad else 3
        stride = 1 + (1 if tex else 0) + (1 if gour else 0)
        verts, i = [], 1
        for k in range(nv):
            if gour and k > 0:
                i += 1          # colour word before vertices 2..n
            if i < len(w):
                verts.append(xy(w[i]))
            if tex and i + 1 < len(w):
                if k == 0: clut = w[i + 1] >> 16
                if k == 1: tp = (w[i + 1] >> 16) & 0xFFFF
            i += 1 + (1 if tex else 0)
        return ("poly" + ("T" if tex else "") + ("4" if quad else "3"), verts, tp, clut)
    if 0x60 <= op <= 0x7F:
        tex = op & 4
        size = (op >> 3) & 3
        x, y = xy(w[1]) if len(w) > 1 else (0, 0)
        if tex and len(w) > 2:
            clut = w[2] >> 16
        if size == 0:
            wi = 3 if tex else 2
            sw, sh = (w[wi] & 0xFFFF, w[wi] >> 16) if len(w) > wi else (0, 0)
        else:
            sw = sh = {1: 1, 2: 8, 3: 16}[size]
        return ("rect" + ("T" if tex else ""), [(x, y), (x + sw, y + sh)], None, clut)
    if 0x40 <= op <= 0x5F:
        return ("line", [xy(w[1])] if len(w) > 1 else [], None, None)
    if op == 0x02:
        return ("fill", [xy(w[1]), (_s11(w[1]) + (w[2] & 0xFFFF), _s11(w[1] >> 16) + (w[2] >> 16))] if len(w) > 2 else [], None, None)
    if op == 0xE1: return ("E1 texpage %04X" % (w[0] & 0x3FFF), [], None, None)
    if op == 0xE2: return ("E2 texwin", [], None, None)
    if op == 0xE3: return ("E3 areaTL %d,%d" % (w[0] & 0x3FF, (w[0] >> 10) & 0x3FF), [], None, None)
    if op == 0xE4: return ("E4 areaBR %d,%d" % (w[0] & 0x3FF, (w[0] >> 10) & 0x3FF), [], None, None)
    if op == 0xE5: return ("E5 offset %d,%d" % (_s11(w[0]), _s11(w[0] >> 11)), [], None, None)
    if op == 0xE6: return ("E6 mask", [], None, None)
    if op in (0x80, 0xA0, 0xC0): return ({0x80: "copy", 0xA0: "upload", 0xC0: "readback"}[op], [], None, None)
    return ("op%02X" % op, [], None, None)


def gpudump(args):
    d = Debug(args.port)
    f_a = newest_frame(d); time.sleep(0.5); f_b = newest_frame(d)
    if f_b <= f_a:
        raise SystemExit("The frame record is not advancing: use the debug build (build-dev).")
    print(f"Walk on the world map now (hold one direction). Capturing in {args.delay} s...")
    time.sleep(args.delay)
    first = newest_frame(d) - args.frames - 2
    frames = list(range(first, first + args.frames))
    os.makedirs(args.out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    pads_ = pads(d, frames[0], frames[-1])
    dumps = {}
    for f in frames:
        dumps[f] = d.cmd("gpu_frame_dump", frame=f, count=65536)["entries"]
        png = os.path.abspath(os.path.join(args.out_dir, f"gpudump-{stamp}-f{f}.png"))
        try:
            d.cmd("display_ring_get", frame=f, path=png)
        except RuntimeError as e:
            print(f"  (no picture for frame {f}: {e})")
    try:
        cam = {f: bytes.fromhex(d.cmd("read_ram", addr=f"0x{CAM_X:08X}", len=8)["hex"]) for f in frames[-1:]}
    except Exception:  # noqa: BLE001
        cam = {}
    with open(os.path.join(args.out_dir, f"gpudump-{stamp}.json"), "w") as fh:
        json.dump({"frames": frames, "pads": {str(k): v for k, v in pads_.items()}, "dumps": dumps}, fh)

    report = []
    say = lambda s="": (print(s), report.append(s))
    def groups(entries):
        out = []
        for e in entries:
            op = int(e["op"], 16)
            w = [int(x, 16) for x in e["w"]]
            kind, verts, tp, clut = gp0_decode(op, w)
            if op == 0 or op == 0xE1:      # bookkeeping between every tile: do not split groups
                continue
            key = (e["func"], e["ra"], kind.split(" ")[0] if kind.startswith("E") else kind)
            if out and out[-1]["key"] == key:
                g = out[-1]
            else:
                g = {"key": key, "n": 0, "verts": [], "tp": set(), "clut": set(), "first": None, "labels": set()}
                out.append(g)
            g["n"] += 1
            if kind.startswith("E"):
                g["labels"].add(kind)
            if verts:
                g["verts"] += verts
                if g["first"] is None:
                    g["first"] = verts[0]
            if tp is not None: g["tp"].add(tp)
            if clut is not None: g["clut"].add(clut)
        return out
    G = {f: groups(dumps[f]) for f in frames}
    for f in frames:
        p = padmap_dirs(pads_.get(f))
        say(f"\n=== frame {f}  pad {p}  commands {len(dumps[f])}  groups {len(G[f])}")
        prev = G.get(f - 1)
        for i, g in enumerate(G[f]):
            func, ra, kind = g["key"]
            bb = ""
            if g["verts"]:
                xs = [v[0] for v in g["verts"]]; ys = [v[1] for v in g["verts"]]
                bb = f"x {min(xs)}..{max(xs)} y {min(ys)}..{max(ys)}"
            mv = ""
            if prev and i < len(prev) and prev[i]["key"] == g["key"] and prev[i]["first"] and g["first"]:
                mv = f"moved {g['first'][0] - prev[i]['first'][0]:+d},{g['first'][1] - prev[i]['first'][1]:+d}"
            extra = " ".join(sorted(g["labels"]))[:60]
            tps = ",".join(f"{v:04X}" for v in sorted(g["tp"]))[:30]
            say(f"  {i:3d} {kind:7s} x{g['n']:<4d} func {func} ra {ra}  {bb:28s} {mv:14s} tp {tps} {extra}")
    with open(os.path.join(args.out_dir, f"gpudump-{stamp}.txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    print(f"\nSaved {args.out_dir}/gpudump-{stamp}.txt/.json and one PNG per frame")


def airdump(args):
    """Airship (A3): the GPU commands AND the camera of the same frames, to line them up."""
    d = Debug(args.port)
    f_a = newest_frame(d); time.sleep(0.5); f_b = newest_frame(d)
    if f_b <= f_a:
        raise SystemExit("The frame record is not advancing: use the debug build (build-dev).")
    d.cmd("set_snapshot", slot=0, addr=f"0x{CAM_BLOCK:08X}")
    print(f"Camera recording armed. Fly now (short taps, stops, all four directions). Capturing in {args.delay} s...")
    time.sleep(args.delay)
    last = newest_frame(d)
    frames = list(range(last - args.frames - 2, last - 2))
    print(f"Reading frames {frames[0]}..{frames[-1]} back (keep the game open)...")
    pads_ = pads(d, frames[0], frames[-1])
    cams, dumps = {}, {}
    for i, f in enumerate(frames):
        try:
            b = bytes.fromhex(d.cmd("read_frame_ram", frame=f, addr=f"0x{CAM_X:08X}", len=8)["hex"])
            cams[f] = [b[0] | b[1] << 8, b[4] | b[5] << 8]
        except RuntimeError:
            cams[f] = None
        dumps[f] = d.cmd("gpu_frame_dump", frame=f, count=65536)["entries"]
        if i % 50 == 0:
            sys.stdout.write(f"\r  {i + 1}/{len(frames)}   "); sys.stdout.flush()
    d.cmd("set_snapshot", slot=0, addr="0x0")
    os.makedirs(args.out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(args.out_dir, f"airdump-{stamp}.json")
    with open(path, "w") as fh:
        json.dump({"frames": frames, "pads": {str(k): v for k, v in pads_.items()},
                   "cams": {str(k): v for k, v in cams.items()}, "dumps": dumps}, fh)
    print(f"\nSaved {path} ({sum(1 for v in cams.values() if v)} camera readings)")


def padmap_dirs(p):
    if p is None:
        return "?"
    return "".join(n for b, n in NAMES.items() if pressed(p, True) & b) or "-"


def uploads(args):
    """Picture uploads per frame: DMA channel 2 (GPU) register writes + GP0 A0 (CPU->VRAM) headers."""
    d = Debug(args.port)
    f_a = newest_frame(d); time.sleep(0.5); f_b = newest_frame(d)
    if f_b <= f_a:
        raise SystemExit("The frame record is not advancing: use the debug build (build-dev).")
    print(f"Walk on the world map now (hold one direction). Capturing in {args.delay} s...")
    time.sleep(args.delay)
    hi = newest_frame(d) - 1
    lo = hi - args.frames + 1
    regs = {0x1F8010A0: "D2_MADR", 0x1F8010A4: "D2_BCR", 0x1F8010A8: "D2_CHCR", 0x1F801810: "GP0"}
    ev = []
    for a, name in regs.items():
        r = d.cmd("mmio_dump", addr=f"0x{a:08X}", frame_lo=lo, frame_hi=hi, count=200000)
        for e in r["entries"]:
            ev.append((int(e["seq"]), name, int(e["val"], 16), int(e["frame"]), e["func"], e["pc"], e["ra"]))
    ev.sort()
    report = []
    say = lambda s="": (print(s), report.append(s))
    say(f"frames {lo}..{hi}: {len(ev)} register writes (DMA2 + GP0 port)")
    madr = bcr = None
    gp0_tail = []
    for seq, name, val, fr, func, pc, ra in ev:
        if name == "D2_MADR": madr = val
        elif name == "D2_BCR": bcr = val
        elif name == "D2_CHCR":
            if val & 0x01000000:
                mode = (val >> 9) & 3
                words = (bcr & 0xFFFF) * (bcr >> 16) if mode == 1 and bcr is not None else None
                say(f"  f{fr} DMA2 start mode {['burst','block','linked-list','?'][mode]} dir {'to GPU' if val & 1 else 'from GPU'}"
                    f" MADR {madr:#010x} BCR {bcr if bcr is None else hex(bcr)} words {words}  pc {pc} ra {ra}")
        elif name == "GP0":
            gp0_tail.append(val)
            gp0_tail = gp0_tail[-3:]
            if len(gp0_tail) == 3 and gp0_tail[0] >> 24 == 0xA0:
                x, y = gp0_tail[1] & 0x3FF, (gp0_tail[1] >> 16) & 0x1FF
                w, h = gp0_tail[2] & 0xFFFF, gp0_tail[2] >> 16
                say(f"  f{fr} GP0 A0 upload to VRAM x {x} y {y} size {w}x{h}  pc {pc} ra {ra}")
                gp0_tail = []
    os.makedirs(args.out_dir, exist_ok=True)
    name = time.strftime("uploads-%Y%m%d-%H%M%S")
    with open(os.path.join(args.out_dir, name + ".txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    print(f"\nSaved {args.out_dir}/{name}.txt")


def _png_write(path, w, h, rgb):
    import zlib, struct as st
    raw = b"".join(b"\x00" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    def chunk(tag, data):
        c = st.pack(">I", len(data)) + tag + data
        return c + st.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", st.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def vram(args):
    """Whole VRAM (CPU copy and GL copy) as PNGs + GPU state + first A0 uploads + the shown picture."""
    d = Debug(args.port)
    os.makedirs(args.out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    report = []
    say = lambda s="": (print(s), report.append(s))
    say("gpu_state: " + json.dumps(d.cmd("gpu_state")))
    try:
        say("display_timing: " + json.dumps(d.cmd("display_timing"))[:400])
    except Exception:  # noqa: BLE001
        pass
    try:
        a0 = d.cmd("a0_history")
        say("a0_history: " + json.dumps(a0)[:6000])
    except Exception as e:  # noqa: BLE001
        say(f"a0_history failed: {e}")
    for src in ("vram_peek", "gl_fbo_peek"):
        rgb = bytearray(1024 * 512 * 3)
        ok = True
        for ty in range(0, 512, 128):
            for tx in range(0, 1024, 128):
                try:
                    r = d.cmd(src, x=tx, y=ty, w=128, h=128)
                except Exception as e:  # noqa: BLE001
                    say(f"{src} failed: {e}"); ok = False; break
                hx = r["hex"]
                for i in range(128 * 128):
                    v = int(hx[i * 4:i * 4 + 4], 16)
                    x, y = tx + i % 128, ty + i // 128
                    o = (y * 1024 + x) * 3
                    rgb[o] = (v & 31) << 3; rgb[o + 1] = ((v >> 5) & 31) << 3; rgb[o + 2] = ((v >> 10) & 31) << 3
            if not ok:
                break
        if ok:
            path = os.path.join(args.out_dir, f"vram-{stamp}-{src}.png")
            _png_write(path, 1024, 512, bytes(rgb))
            say(f"wrote {path}")
    try:
        st_ = d.cmd("present_image_ring_stats")
        say("present_image_ring_stats: " + json.dumps(st_)[:300])
        seq = st_.get("newest_sequence")
        if seq is not None:
            path = os.path.abspath(os.path.join(args.out_dir, f"vram-{stamp}-shown.png"))
            say("present_image_ring_get: " + json.dumps(d.cmd("present_image_ring_get", sequence=seq, path=path)))
    except Exception as e:  # noqa: BLE001
        say(f"present image failed: {e}")
    with open(os.path.join(args.out_dir, f"vram-{stamp}.txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    print(f"Saved {args.out_dir}/vram-{stamp}.*")


def writers(args):
    """Which game functions write the strip buffers the picture is uploaded from."""
    d = Debug(args.port)
    f_a = newest_frame(d); time.sleep(0.5); f_b = newest_frame(d)
    if f_b <= f_a:
        raise SystemExit("The frame record is not advancing: use the debug build (build-dev).")
    bufs = [int(x, 16) for x in args.buffers.split(",")]
    size = args.size
    d.cmd("wtrace_clear")
    d.cmd("wtrace_range", lo=f"0x{bufs[0] & 0x1FFFFFFF:08X}", hi=f"0x{(bufs[0] + size) & 0x1FFFFFFF:08X}")
    for b in bufs[1:]:
        d.cmd("wtrace_add", lo=f"0x{b & 0x1FFFFFFF:08X}", hi=f"0x{(b + size) & 0x1FFFFFFF:08X}")
    f0 = newest_frame(d)
    if args.frames > 1:
        print(f"Tracing writes to {', '.join(hex(b) for b in bufs)} (+{size:#x}) for {args.wait:.0f} s: play now...")
    else:
        print(f"Tracing writes to {', '.join(hex(b) for b in bufs)} (+{size:#x}). Stand still on the world map...")
    time.sleep(args.wait)
    fr = newest_frame(d) - 2
    flo = max(f0, fr - args.frames + 1) if args.frames > 1 else fr   # --frames: every frame since the start
    by = Counter()
    addrs = {}
    rows = Counter()
    total = 0
    full = 0
    slices = args.slices
    for b in bufs:
        for k in range(slices):
            lo = (b + size * k // slices) & 0x1FFFFFFF
            hi = (b + size * (k + 1) // slices) & 0x1FFFFFFF
            r = d.cmd("wtrace_dump", addr_lo=f"0x{lo:08X}", addr_hi=f"0x{hi:08X}", frame_lo=flo, frame_hi=fr, count=2048)
            es = r["entries"]
            if len(es) >= 2048:
                full += 1
            for e in es:
                key = (e["pc"], e["ra"], e["func"], int(e["w"]))
                by[key] += 1
                addrs.setdefault(key, set()).add(int(e["addr"], 16))
                total += 1
    d.cmd("wtrace_range", lo="0x0", hi="0x0")
    report = []
    say = lambda s="": (print(s), report.append(s))
    say(f"frames {flo}..{fr}: {total} writes to the traced ranges ({full} slices hit the 2048 cap: counts are lower bounds)")
    for b in bufs:   # per range: how many writes, lowest / highest address
        ins = [a for k in addrs for a in addrs[k] if (b & 0x1FFFFFFF) <= (a & 0x1FFFFFFF) < ((b + size) & 0x1FFFFFFF)]
        say(f"  range {b:#x} (+{size:#x}): {len(ins)} distinct addresses written" +
            (f", {min(ins):#x}..{max(ins):#x}" if ins else ""))
    say("writer pc / ra / func / width : writes, distinct addresses")
    for key, n in by.most_common(40):
        say(f"  pc {key[0]} ra {key[1]} func {key[2]} w{key[3]} : {n} writes, {len(addrs[key])} addresses")
    if not total:
        say("No writes: the game uses other buffers during play (the a0_history ones were from boot).")
    os.makedirs(args.out_dir, exist_ok=True)
    name = time.strftime("writers-%Y%m%d-%H%M%S")
    with open(os.path.join(args.out_dir, name + ".txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    print(f"Saved {args.out_dir}/{name}.txt")


def findbuf(args):
    """Find where in RAM the shown picture's pixels live (strip or full-frame buffers), and the busiest functions."""
    d = Debug(args.port)
    gs = d.cmd("gpu_state")
    dx, dy = gs["display_x"], gs["display_y"]
    da = gs.get("draw_area", [0, 0, 255, 239])
    report = []
    say = lambda s="": (print(s), report.append(s))
    say(f"display at VRAM {dx},{dy}; draw area {da}")
    ram = bytes.fromhex(d.cmd("read_ram", addr=f"0x{RAM_BASE:08X}", len=RAM_LEN)["hex"])
    for name, (bx, by) in (("display buffer", (dx, dy)), ("draw buffer", (da[0], da[1]))):
        say(f"\n{name} at VRAM {bx},{by}:")
        for x0 in range(0, 256, 24):
            row = []
            for y in (100, 101):
                r = d.cmd("gl_fbo_peek", x=bx + x0, y=by + y, w=24, h=1)
                row.append(bytes.fromhex("".join(r["hex"][i + 2:i + 4] + r["hex"][i:i + 2] for i in range(0, len(r["hex"]), 4))))
            hits = []
            pos = ram.find(row[0])
            while pos >= 0 and len(hits) < 6:
                nxt = [s for s in (48, 512, 256 * 2, 24 * 2) if ram[pos + s:pos + s + 48] == row[1]]
                hits.append(f"0x{RAM_BASE + pos:08X}" + (f"(next row +{nxt[0]})" if nxt else ""))
                pos = ram.find(row[0], pos + 1)
            uniform = len(set(row[0][i:i + 2] for i in range(0, 48, 2))) <= 2
            say(f"  x {x0:3d}: {'(uniform colour, ambiguous) ' if uniform else ''}{', '.join(hits) if hits else 'not found'}")
    hi = newest_frame(d)
    try:
        g = d.cmd("gcp_ring", frame_lo=hi - 120, frame_hi=hi, key="fn", top=args.top)
        say("\nbusiest guest functions (last 120 frames): " + json.dumps(g)[:4000])
    except Exception as e:  # noqa: BLE001
        say(f"gcp_ring failed: {e}")
    os.makedirs(args.out_dir, exist_ok=True)
    name = time.strftime("findbuf-%Y%m%d-%H%M%S")
    with open(os.path.join(args.out_dir, name + ".txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    print(f"Saved {args.out_dir}/{name}.txt")


def ramdump(args):
    """Save main RAM (2 MB) to a git-ignored build folder for offline code reading. Contains game code: never publish."""
    d = Debug(args.port)
    ram = bytes.fromhex(d.cmd("read_ram", addr=f"0x{RAM_BASE:08X}", len=RAM_LEN)["hex"])
    gs = d.cmd("gpu_state")
    os.makedirs(args.out_dir, exist_ok=True)
    path = os.path.join(args.out_dir, time.strftime("ram-%Y%m%d-%H%M%S.bin"))
    with open(path, "wb") as fh:
        fh.write(ram)
    print(f"Saved {path} ({len(ram)} bytes; display {gs['display_x']},{gs['display_y']}). Git-ignored; never publish.")


def gpusummary(args):
    """Per-frame GP0 summary over many frames: command kinds, uploads (A0) and VRAM copies (80)."""
    d = Debug(args.port)
    f_a = newest_frame(d); time.sleep(0.5); f_b = newest_frame(d)
    if f_b <= f_a:
        raise SystemExit("The frame record is not advancing: use the debug build (build-dev).")
    print(f"Walk on the world map now (hold one direction). Capturing in {args.delay} s...")
    time.sleep(args.delay)
    hi = newest_frame(d) - 2
    frames = list(range(hi - args.frames + 1, hi + 1))
    pads_ = pads(d, frames[0], frames[-1])
    report = []
    say = lambda s="": (print(s), report.append(s))
    allkinds = Counter()
    uploads = Counter()
    copies = Counter()
    for f in frames:
        es = d.cmd("gpu_frame_dump", frame=f, count=65536)["entries"]
        kinds = Counter()
        up = []
        cp = []
        for e in es:
            op = int(e["op"], 16)
            w = [int(x, 16) for x in e["w"]]
            if op == 0xA0 and len(w) >= 3:
                up.append(f"{w[1] & 0x3FF},{(w[1] >> 16) & 0x1FF} {w[2] & 0xFFFF}x{w[2] >> 16}")
                uploads[(w[2] & 0xFFFF, w[2] >> 16)] += 1
            elif op == 0x80 and len(w) >= 4:
                cp.append(f"{w[1] & 0x3FF},{(w[1] >> 16) & 0x1FF}->{w[2] & 0x3FF},{(w[2] >> 16) & 0x1FF} {w[3] & 0xFFFF}x{w[3] >> 16}")
                copies[(w[3] & 0xFFFF, w[3] >> 16)] += 1
            k = gp0_decode(op, w)[0].split(" ")[0]
            kinds[k] += 1
            allkinds[k] += 1
        say(f"f{f} pad {padmap_dirs(pads_.get(f))} cmds {len(es)}: " + ", ".join(f"{k}:{v}" for k, v in kinds.most_common(8))
            + (f" | uploads {len(up)}: {'; '.join(up[:4])}" if up else "") + (f" | copies {len(cp)}: {'; '.join(cp[:4])}" if cp else ""))
    say("\nall frames: " + ", ".join(f"{k}:{v}" for k, v in allkinds.most_common(20)))
    say("upload sizes (w x h : count): " + ", ".join(f"{a}x{b}:{c}" for (a, b), c in uploads.most_common(10)))
    say("copy sizes (w x h : count): " + ", ".join(f"{a}x{b}:{c}" for (a, b), c in copies.most_common(10)))
    os.makedirs(args.out_dir, exist_ok=True)
    name = time.strftime("gpusummary-%Y%m%d-%H%M%S")
    with open(os.path.join(args.out_dir, name + ".txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    print(f"Saved {args.out_dir}/{name}.txt")


def dashprobe(args):
    """Step 8: how does the town run work? Samples RAM 4x/s plus the pad of every frame while you walk and run,
    finds the values that move 1x when walking and faster when running, then traces which game code writes them
    and saves a RAM image (git-ignored, never publish) for reading that code."""
    d = Debug(args.port)
    f_a = newest_frame(d); time.sleep(0.5); f_b = newest_frame(d)
    if f_b <= f_a:
        raise SystemExit("The frame record is not advancing: use the debug build (build-dev).")
    where = "a TOWN" if args.scene == "town" else "the WORLD MAP"
    print(f"In {where}, with the D-pad: hold RIGHT ~3 s, stop ~1 s, hold RIGHT + CIRCLE ~3 s, stop ~1 s,")
    print("hold LEFT ~3 s, stop ~1 s, hold LEFT + CIRCLE ~3 s, stop. (Walls are fine; open ground is better.)")
    print(f"Recording for {args.seconds} s...")
    samples, padmap, last = [], {}, newest_frame(d)
    t_end = time.time() + args.seconds
    while time.time() < t_end:
        ram = bytes.fromhex(d.cmd("read_ram", addr=f"0x{RAM_BASE:08X}", len=RAM_LEN)["hex"])
        f1 = newest_frame(d)
        samples.append((f1, ram))
        if f1 > last:
            padmap.update(pads(d, last + 1, f1)); last = f1
        sys.stdout.write(f"\r  samples {len(samples):3d}  frame {f1}   "); sys.stdout.flush()
        time.sleep(0.25)
    print()
    vals = list(padmap.values())
    active_low = Counter(vals).most_common(1)[0][0] & 0xF0 == 0xF0 if vals else True
    held_other = Counter()
    for v in vals:
        m = pressed(v, active_low) & ~0xF0 & 0xFFFF
        if m: held_other[m] += 1
    run_mask = held_other.most_common(1)[0][0] if held_other else 0x2000
    report = []
    say = lambda s="": (print(s), report.append(s))
    say(f"scene {args.scene}: {len(samples)} samples, frames {samples[0][0]}..{samples[-1][0]}, "
        f"run button mask {run_mask:#06x} (other buttons seen: " +
        ", ".join(f"{m:#06x}:{c}" for m, c in held_other.most_common(4)) + ")")
    labels = []
    for i in range(len(samples) - 1):
        fa, fb = samples[i][0], samples[i + 1][0]
        ps = [padmap.get(f) for f in range(fa + 1, fb + 1)]
        if fb <= fa or any(p is None for p in ps):
            labels.append(None); continue
        hs = {(pressed(p, active_low) & 0xF0, bool(pressed(p, active_low) & run_mask)) for p in ps}
        if len(hs) != 1:
            labels.append(None); continue
        dpad, run = hs.pop()
        if dpad == 0: labels.append("S")
        elif dpad in (RIGHT, LEFT): labels.append(("R" if dpad == RIGHT else "L") + ("+run" if run else ""))
        else: labels.append(None)
    say("segments: " + " ".join(f"{k}={v}" for k, v in sorted(Counter(l or "-" for l in labels).items())))

    def delta(a, b):
        x = (b - a) % 65536
        return x - 65536 if x >= 32768 else x
    cands = None
    for kind in ("walk", "run"):            # must change in one walking AND one running interval
        for i, l in enumerate(labels):
            if l and l != "S" and (("+run" in l) == (kind == "run")):
                a, b = samples[i][1], samples[i + 1][1]
                c = {o & ~1 for o in range(RAM_LEN) if a[o] != b[o]}
                cands = c if cands is None else cands & c
                break
    cands = cands or set()
    say(f"{len(cands)} candidate halfwords")
    res = []
    for o in sorted(cands):
        rate = {"walk": [], "run": []}; bad = good = 0
        for i, l in enumerate(labels):
            if l is None: continue
            a = samples[i][1]; b = samples[i + 1][1]
            dv = delta(a[o] | (a[o + 1] << 8), b[o] | (b[o + 1] << 8))
            nf = samples[i + 1][0] - samples[i][0]
            if l == "S":
                ok = dv == 0
            else:
                sgn = 1 if l[0] == "R" else -1
                ok = dv * sgn > 0 or dv * sgn < 0
                if ok: rate["run" if "+run" in l else "walk"].append(abs(dv) / nf)
            good += ok; bad += not ok
        if good + bad and good / (good + bad) >= 0.7 and rate["walk"] and rate["run"]:
            w = sorted(rate["walk"])[len(rate["walk"]) // 2]; r = sorted(rate["run"])[len(rate["run"]) // 2]
            res.append((r / w if w else 0, good / (good + bad), o, w, r))
    res.sort(key=lambda t: (-t[1], -t[0]))
    say("\nvalues that move with left/right: ratio run/walk, score, address, walk px/frame, run px/frame")
    for ratio, sc, o, w, r in res[:args.top]:
        say(f"  x{ratio:4.2f} {sc:4.2f}  0x{RAM_BASE + o:08X}  walk {w:5.2f}  run {r:5.2f}")
    faster = [t for t in res if t[0] >= 1.5][:3]
    if faster:
        lo = min(t[2] for t in faster) & 0x1FFFFF; hi = max(t[2] for t in faster) + 2
        d.cmd("wtrace_clear"); d.cmd("wtrace_range", lo=f"0x{lo:08X}", hi=f"0x{hi:08X}")
        print("\nNow hold RIGHT + CIRCLE (or LEFT + CIRCLE) for about 3 s...")
        time.sleep(args.trace_wait)
        es = d.cmd("wtrace_dump", addr_lo=f"0x{lo:08X}", addr_hi=f"0x{hi:08X}", count=4000)["entries"]
        d.cmd("wtrace_range", lo="0x0", hi="0x0")
        by = Counter((e["addr"], e["pc"], e["ra"], e["func"]) for e in es)
        say(f"\nwriters of 0x{RAM_BASE + lo:08X}..0x{RAM_BASE + hi:08X} ({len(es)} writes): addr pc ra func count")
        for (a, pc, ra, fn), n in by.most_common(20):
            say(f"  {a} pc {pc} ra {ra} func {fn} : {n}")
    ram = bytes.fromhex(d.cmd("read_ram", addr=f"0x{RAM_BASE:08X}", len=RAM_LEN)["hex"])
    os.makedirs("build-dev", exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with open(os.path.join("build-dev", f"ram-dash-{args.scene}-{stamp}.bin"), "wb") as fh:
        fh.write(ram)
    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, f"dashprobe-{args.scene}-{stamp}.txt"), "w") as fh:
        fh.write("\n".join(report) + "\n")
    print(f"Saved {args.out_dir}/dashprobe-{args.scene}-{stamp}.txt and build-dev/ram-dash-{args.scene}-{stamp}.bin")


def wideshots(args):
    """W2a: native-wide pictures. N wide_shot PNGs (what the window shows, wide) in a row, each with its frame
    number, plus one wide_full PNG (the whole wide surface, both double-buffer bands). Used to see whether the
    sides change from picture to picture (flicker)."""
    d = Debug(args.port)
    os.makedirs(args.out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    print(f"Stand still (or walk, as you like). Capturing in {args.delay} s...")
    time.sleep(args.delay)
    rows = []
    for i in range(args.shots):
        f = newest_frame(d)
        png = os.path.abspath(os.path.join(args.out_dir, f"wide-{stamp}-{i:02d}.png"))
        try:
            r = d.cmd("wide_shot", path=png)
            rows.append(f"{i} frame {f} {r.get('width')}x{r.get('height')} {png}")
        except RuntimeError as e:
            rows.append(f"{i} frame {f} ERROR {e}")
        time.sleep(args.gap)
    full = os.path.abspath(os.path.join(args.out_dir, f"widefull-{stamp}.png"))
    try:
        r = d.cmd("wide_full", path=full)
        rows.append(f"full {r}")
    except RuntimeError as e:
        rows.append(f"full ERROR {e}")
    with open(os.path.join(args.out_dir, f"wide-{stamp}.txt"), "w") as fh:
        fh.write("\n".join(rows) + "\n")
    print("\n".join(rows))
    print(f"Saved {args.out_dir}/wide-{stamp}-*.png")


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
    p = sub.add_parser("gpudump")
    p.add_argument("--frames", type=int, default=4)
    p.add_argument("--delay", type=int, default=5)
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("airdump")
    p.add_argument("--frames", type=int, default=300)
    p.add_argument("--delay", type=int, default=15)
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("uploads")
    p.add_argument("--frames", type=int, default=4)
    p.add_argument("--delay", type=int, default=5)
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("vram")
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("writers")
    p.add_argument("--buffers", default="0x801BC000,0x801F4400")
    p.add_argument("--size", type=lambda s: int(s, 0), default=24 * 240 * 2)
    p.add_argument("--slices", type=int, default=48)
    p.add_argument("--wait", type=float, default=1.0)
    p.add_argument("--frames", type=int, default=1, help="report every frame of the wait (e.g. 99999), not only the last")
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("findbuf")
    p.add_argument("--top", type=int, default=25)
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("ramdump")
    p.add_argument("--out-dir", default="build-dev")
    p = sub.add_parser("gpusummary")
    p.add_argument("--frames", type=int, default=60)
    p.add_argument("--delay", type=int, default=5)
    p.add_argument("--out-dir", default="measurements")
    p = sub.add_parser("wideshots")
    p.add_argument("--shots", type=int, default=12)
    p.add_argument("--gap", type=float, default=0.0, help="seconds between shots")
    p.add_argument("--delay", type=int, default=3)
    p.add_argument("--out-dir", default="measurements/w2a")
    p = sub.add_parser("dashprobe")
    p.add_argument("--scene", choices=["town", "world"], default="town")
    p.add_argument("--seconds", type=int, default=20)
    p.add_argument("--top", type=int, default=15)
    p.add_argument("--trace-wait", type=float, default=4.0)
    p.add_argument("--out-dir", default="measurements")
    a = ap.parse_args()
    {"findcam": findcam, "motion": motion, "timing": timing, "presentlog": presentlog, "gpudump": gpudump, "airdump": airdump, "uploads": uploads, "vram": vram, "writers": writers, "findbuf": findbuf, "ramdump": ramdump, "gpusummary": gpusummary, "dashprobe": dashprobe, "wideshots": wideshots}[a.cmd](a)


if __name__ == "__main__":
    main()

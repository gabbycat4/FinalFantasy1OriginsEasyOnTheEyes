#!/usr/bin/env python3
"""Take the 2 MB of PlayStation memory out of a save state (.pst), for measuring.
usage: ff1_state_ram.py STATE.pst [OUT.bin]
       ff1_state_ram.py --diff BATTLE.pst OTHER.pst [OTHER.pst ...]
--diff lists the 4 KB blocks above the main program that only BATTLE has.
OUT.bin is game code: keep it in build-dev/ram-*.bin, never publish it."""
import struct, sys, zlib


def ram(path):
    d = open(path, "rb").read()
    at = 36                                        # boot_state.c write_header_le: nine 32-bit words
    while at + 16 <= len(d):
        tag, flags, size = struct.unpack_from("<IIQ", d, at)
        at += 16
        body = d[at:at + size]
        at += size
        if flags & 1:
            want = struct.unpack_from("<I", body)[0]
            if want == 0x200000:
                return zlib.decompress(body[4:])
        elif size == 0x200000:
            return body
    sys.exit("no 2 MB memory block in " + path)


def main(a):
    if a and a[0] == "--diff" and len(a) >= 3:
        b, rest = ram(a[1]), [ram(p) for p in a[2:]]
        run = None
        for o in range(0x84000, 0x200001, 0x1000):
            new = o < 0x200000 and any(b[o:o + 4096]) and all(
                sum(x == y for x, y in zip(b[o:o + 4096:4], r[o:o + 4096:4])) < 300 for r in rest)
            if new and run is None:
                run = o
            if not new and run is not None:
                print("0x%08X .. 0x%08X  only in the first state" % (0x80000000 + run, 0x80000000 + o))
                run = None
    elif a:
        m = ram(a[0])
        print("%s: memory found, %d bytes" % (a[0], len(m)))
        if len(a) > 1:
            open(a[1], "wb").write(m)
    else:
        sys.exit(__doc__)


main(sys.argv[1:])

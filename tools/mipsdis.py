#!/usr/bin/env python3
"""Tiny MIPS R3000 (PS1) disassembler for a PS-X EXE.
usage: mipsdis.py EXE START_ADDR [COUNT]   (addresses in hex, e.g. 0x80024700)
       mipsdis.py EXE --xref TARGET         (find jal TARGET / j TARGET)"""
import struct, sys

R = ["zero", "at", "v0", "v1", "a0", "a1", "a2", "a3", "t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7",
     "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "t8", "t9", "k0", "k1", "gp", "sp", "fp", "ra"]
SP = {0: "sll", 2: "srl", 3: "sra", 4: "sllv", 6: "srlv", 7: "srav", 8: "jr", 9: "jalr", 12: "syscall", 13: "break",
      16: "mfhi", 17: "mthi", 18: "mflo", 19: "mtlo", 24: "mult", 25: "multu", 26: "div", 27: "divu", 32: "add",
      33: "addu", 34: "sub", 35: "subu", 36: "and", 37: "or", 38: "xor", 39: "nor", 42: "slt", 43: "sltu"}
IM = {8: "addi", 9: "addiu", 10: "slti", 11: "sltiu", 12: "andi", 13: "ori", 14: "xori"}
MEM = {32: "lb", 33: "lh", 34: "lwl", 35: "lw", 36: "lbu", 37: "lhu", 38: "lwr", 40: "sb", 41: "sh", 42: "swl",
       43: "sw", 46: "swr", 50: "lwc2", 58: "swc2"}


def load(path):
    d = open(path, "rb").read()
    if d[:8] != b"PS-X EXE":          # raw 2 MB RAM image from ff1_measure.py ramdump
        return 0x80000000, d
    pc0, gp, t_addr, t_size = struct.unpack_from("<IIII", d, 0x10)
    return t_addr, d[0x800:0x800 + t_size]


def dis(w, pc):
    op, rs, rt, rd, sa, fn = w >> 26, (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31, (w >> 6) & 31, w & 63
    imm = w & 0xFFFF
    simm = imm - 0x10000 if imm & 0x8000 else imm
    if w == 0:
        return "nop"
    if op == 0:
        n = SP.get(fn, f"special{fn}")
        if fn in (0, 2, 3): return f"{n} {R[rd]}, {R[rt]}, {sa}"
        if fn in (4, 6, 7): return f"{n} {R[rd]}, {R[rt]}, {R[rs]}"
        if fn == 8: return f"jr {R[rs]}"
        if fn == 9: return f"jalr {R[rd]}, {R[rs]}"
        if fn in (16, 18): return f"{n} {R[rd]}"
        if fn in (17, 19): return f"{n} {R[rs]}"
        if fn in (24, 25, 26, 27): return f"{n} {R[rs]}, {R[rt]}"
        if fn in (12, 13): return n
        return f"{n} {R[rd]}, {R[rs]}, {R[rt]}"
    if op == 1:
        n = {0: "bltz", 1: "bgez", 16: "bltzal", 17: "bgezal"}.get(rt, "regimm")
        return f"{n} {R[rs]}, 0x{(pc + 4 + simm * 4) & 0xFFFFFFFF:08X}"
    if op in (2, 3):
        return f"{'j' if op == 2 else 'jal'} 0x{((pc + 4) & 0xF0000000) | ((w & 0x3FFFFFF) << 2):08X}"
    if op in (4, 5):
        return f"{'beq' if op == 4 else 'bne'} {R[rs]}, {R[rt]}, 0x{(pc + 4 + simm * 4) & 0xFFFFFFFF:08X}"
    if op in (6, 7):
        return f"{'blez' if op == 6 else 'bgtz'} {R[rs]}, 0x{(pc + 4 + simm * 4) & 0xFFFFFFFF:08X}"
    if op in IM:
        v = simm if op in (8, 9, 10, 11) else imm
        return f"{IM[op]} {R[rt]}, {R[rs]}, {v if op in (8, 9, 10, 11) else hex(v)}"
    if op == 15:
        return f"lui {R[rt]}, 0x{imm:04X}"
    if op in MEM:
        return f"{MEM[op]} {R[rt] if op not in (50, 58) else 'c2r' + str(rt)}, {simm}({R[rs]})"
    if op == 16:
        return {0: f"mfc0 {R[rt]}, c0r{rd}", 4: f"mtc0 {R[rt]}, c0r{rd}", 16: "rfe"}.get(rs, f"cop0 {w:08X}")
    if op == 18:
        return {0: f"mfc2 {R[rt]}, c2d{rd}", 2: f"cfc2 {R[rt]}, c2c{rd}", 4: f"mtc2 {R[rt]}, c2d{rd}",
                6: f"ctc2 {R[rt]}, c2c{rd}"}.get(rs, f"cop2 0x{w & 0x1FFFFFF:07X}")
    return f".word 0x{w:08X}"


def main():
    base, text = load(sys.argv[1])
    if sys.argv[2] == "--xref":
        tgt = int(sys.argv[3], 16)
        for off in range(0, len(text) - 3, 4):
            w = struct.unpack_from("<I", text, off)[0]
            if (w >> 26) in (2, 3) and (((base + off + 4) & 0xF0000000) | ((w & 0x3FFFFFF) << 2)) == tgt:
                print(f"0x{base + off:08X}: {dis(w, base + off)}")
        return
    start = int(sys.argv[2], 16)
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 64
    for i in range(count):
        pc = start + 4 * i
        off = pc - base
        if not 0 <= off < len(text) - 3:
            break
        w = struct.unpack_from("<I", text, off)[0]
        print(f"0x{pc:08X}: {w:08X}  {dis(w, pc)}")


if __name__ == "__main__":
    main()

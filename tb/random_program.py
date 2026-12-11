"""Constrained-random RV32I program generator.

Writes program.hex. Every program it produces is a legal RV32I sequence that
terminates, and the constraints are chosen to hit the microarchitecture rather
than to be uniformly random:

  - sources are biased towards registers written in the last few instructions,
    which is what exercises the forwarding paths;
  - loads are deliberately followed by a use of their result, which is the one
    hazard forwarding cannot cover;
  - branches are forward-only and land inside the program, so nothing loops
    forever and nothing runs off the end;
  - every program ends in a spin loop, so the comparison has a defined stop.

Usage:  python3 tb/random_program.py --seed 7 [--length 60]
"""

import argparse
import random

from riscv_asm import (
    ADDI, SLTI, SLTIU, SLLI, SRLI, SRAI,
    ADD, SUB, AND_, OR_, XOR_, SLT, SLTU, SRA,
    LUI, SW, LW, BEQ, BNE, JAL,
)

NREGS = 32
TAIL = 3          # instructions reserved at the end: spin loop and slack

def generate(seed, length=60):
    rng = random.Random(seed)
    prog = []
    # registers written so far, most recent last — the pool we bias towards
    recent = []

    def src():
        """Pick a source register, biased towards recently written ones so the
        forwarding and stall paths actually get exercised."""
        if recent and rng.random() < 0.75:
            # the last three writes are the interesting distances
            return rng.choice(recent[-3:])
        return rng.randrange(NREGS)

    def dst():
        # x0 is allowed on purpose: writes to it must be discarded
        d = rng.randrange(NREGS) if rng.random() < 0.1 else rng.randrange(1, NREGS)
        if d != 0:
            recent.append(d)
        return d

    # start with a few ADDIs so the registers are not all zero
    for r in range(1, 6):
        prog.append(ADDI(r, 0, rng.randrange(-2048, 2048)))
        recent.append(r)

    while len(prog) < length - TAIL:
        remaining = length - TAIL - len(prog)
        choice = rng.random()

        if choice < 0.34:                                   # R-type
            op = rng.choice([ADD, SUB, AND_, OR_, XOR_, SLT, SLTU, SRA])
            prog.append(op(dst(), src(), src()))

        elif choice < 0.58:                                 # I-type
            op = rng.choice([ADDI, SLTI, SLTIU])
            prog.append(op(dst(), src(), rng.randrange(-2048, 2048)))

        elif choice < 0.68:                                 # shift-immediate
            op = rng.choice([SLLI, SRLI, SRAI])
            prog.append(op(dst(), src(), rng.randrange(0, 32)))

        elif choice < 0.74:                                 # LUI
            prog.append(LUI(dst(), rng.getrandbits(20)))

        elif choice < 0.86 and remaining >= 3:              # store then load-use
            base = src()
            off = rng.randrange(0, 256) * 4
            prog.append(SW(src(), off, base))
            rd = dst()
            prog.append(LW(rd, off, base))
            # use the loaded value immediately: the load-use hazard
            prog.append(ADDI(dst(), rd, rng.randrange(-2048, 2048)))

        elif remaining >= 4:                                # forward branch
            op = rng.choice([BEQ, BNE])
            skip = rng.choice([2, 3])                       # instructions to jump over
            prog.append(op(src(), src(), 4 * skip))
            for _ in range(skip):
                prog.append(ADDI(dst(), src(), rng.randrange(-2048, 2048)))

        else:
            prog.append(ADDI(dst(), src(), rng.randrange(-2048, 2048)))

    # a forward jump near the end, then the spin loop
    prog.append(JAL(dst(), 8))
    prog.append(ADDI(dst(), 0, 123))      # jumped over
    prog.append(JAL(0, 0))                # spin
    return prog

def write_hex(prog, path="program.hex"):
    with open(path, "w") as f:
        for word in prog:
            f.write(f"{word:08x}\n")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--length", type=int, default=60)
    ap.add_argument("--out", default="program.hex")
    args = ap.parse_args()
    prog = generate(args.seed, args.length)
    write_hex(prog, args.out)
    print(f"seed {args.seed}: {len(prog)} instructions -> {args.out}")
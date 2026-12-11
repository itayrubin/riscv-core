"""A tiny RV32I assembler and a reference simulator for it.

Run this file to write program.hex, which core.v loads with $readmemh.
The testbench imports PROGRAM and run_reference() from here.
"""

MASK = 0xFFFFFFFF

OP_R, OP_I, OP_LOAD, OP_STORE = 0b0110011, 0b0010011, 0b0000011, 0b0100011
OP_BRANCH, OP_LUI, OP_AUIPC, OP_JAL, OP_JALR = 0b1100011, 0b0110111, 0b0010111, 0b1101111, 0b1100111

def _r(f7, rs2, rs1, f3, rd, op):
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op

def _i(imm, rs1, f3, rd, op):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op

def _s(imm, rs2, rs1, f3, op):
    imm &= 0xFFF
    return ((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | ((imm & 0x1F) << 7) | op

def _b(imm, rs2, rs1, f3, op):
    imm &= 0x1FFF
    return (((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25) | (rs2 << 20) | \
           (rs1 << 15) | (f3 << 12) | (((imm >> 1) & 0xF) << 8) | (((imm >> 11) & 1) << 7) | op

def _j(imm, rd, op):
    imm &= 0x1FFFFF
    return (((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21) | (((imm >> 11) & 1) << 20) | \
           (((imm >> 12) & 0xFF) << 12) | (rd << 7) | op

# --- mnemonics ---
ADDI = lambda rd, rs1, i:  _i(i, rs1, 0b000, rd, OP_I)
SLTI = lambda rd, rs1, i:  _i(i, rs1, 0b010, rd, OP_I)
SLTIU= lambda rd, rs1, i:  _i(i, rs1, 0b011, rd, OP_I)
SLLI = lambda rd, rs1, sh: _i(sh, rs1, 0b001, rd, OP_I)
SRLI = lambda rd, rs1, sh: _i(sh, rs1, 0b101, rd, OP_I)
# SRAI puts 0100000 in imm[11:5]: those bits are an opcode field, not a value
SRAI = lambda rd, rs1, sh: _i((0b0100000 << 5) | sh, rs1, 0b101, rd, OP_I)
ADD  = lambda rd, rs1, rs2: _r(0, rs2, rs1, 0b000, rd, OP_R)
SUB  = lambda rd, rs1, rs2: _r(0b0100000, rs2, rs1, 0b000, rd, OP_R)
AND_ = lambda rd, rs1, rs2: _r(0, rs2, rs1, 0b111, rd, OP_R)
OR_  = lambda rd, rs1, rs2: _r(0, rs2, rs1, 0b110, rd, OP_R)
XOR_ = lambda rd, rs1, rs2: _r(0, rs2, rs1, 0b100, rd, OP_R)
SLT  = lambda rd, rs1, rs2: _r(0, rs2, rs1, 0b010, rd, OP_R)
SLTU = lambda rd, rs1, rs2: _r(0, rs2, rs1, 0b011, rd, OP_R)
SRA  = lambda rd, rs1, rs2: _r(0b0100000, rs2, rs1, 0b101, rd, OP_R)
LUI  = lambda rd, up20: ((up20 & 0xFFFFF) << 12) | (rd << 7) | OP_LUI
SW   = lambda rs2, off, rs1: _s(off, rs2, rs1, 0b010, OP_STORE)
LW   = lambda rd, off, rs1:  _i(off, rs1, 0b010, rd, OP_LOAD)
BEQ  = lambda rs1, rs2, off: _b(off, rs2, rs1, 0b000, OP_BRANCH)
BNE  = lambda rs1, rs2, off: _b(off, rs2, rs1, 0b001, OP_BRANCH)
JAL  = lambda rd, off: _j(off, rd, OP_JAL)

# --- the program ---
PROGRAM = [
    ADDI(1,  0, 5),        #  0  x1  = 5
    ADDI(2,  0, 7),        #  4  x2  = 7
    ADD (3,  1, 2),        #  8  x3  = 12
    SUB (4,  2, 1),        # 12  x4  = 2
    AND_(5,  1, 2),        # 16  x5  = 5
    OR_ (6,  1, 2),        # 20  x6  = 7
    XOR_(7,  1, 2),        # 24  x7  = 2
    SLLI(8,  1, 2),        # 28  x8  = 20
    SRLI(9,  2, 1),        # 32  x9  = 3
    SLT (10, 1, 2),        # 36  x10 = 1
    LUI (11, 0x12345),     # 40  x11 = 0x12345000
    SW  (3,  0, 0),        # 44  mem[0] = 12
    LW  (12, 0, 0),        # 48  x12 = 12
    BEQ (1,  1, 8),        # 52  taken, skips the next instruction
    ADDI(13, 0, 99),       # 56  never runs
    ADDI(14, 0, 42),       # 60  x14 = 42
    JAL (15, 8),           # 64  x15 = 68, jumps over the next
    ADDI(16, 0, 77),       # 68  never runs
    ADDI(17, 0, 1),        # 72  x17 = 1
    # the signed / unsigned pair, on the value where they disagree
    ADDI(18, 0, -1),       # 76  x18 = 0xFFFFFFFF
    SLT (19, 18, 1),       # 80  x19 = 1   signed:   -1 < 5
    SLTU(20, 18, 1),       # 84  x20 = 0   unsigned: 4294967295 is not < 5
    SRAI(21, 18, 4),       # 88  x21 = 0xFFFFFFFF  arithmetic: sign copied down
    SRLI(22, 18, 4),       # 92  x22 = 0x0FFFFFFF  logical: zeros shifted in
    # a load whose result is used by the very next instruction: the one hazard
    # forwarding cannot cover, because the data does not exist until after MEM
    SW  (1,  16, 0),       # 96  mem[16] = 5
    LW  (23, 16, 0),       # 100 x23 = 5
    ADDI(24, 23, 1),       # 104 x24 = 6   <- load-use
    JAL (0,  0),           # 108 spin here forever
]

HALT_PC = 108

MEM_WORDS = 256

def mem_index(byte_addr):
    """The RTL indexes memory with the low address bits only, so the model
    wraps the same way. There is no address decoding in this design."""
    return ((byte_addr & MASK) >> 2) & (MEM_WORDS - 1)

def sx(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v

def alu(f3, f7_5, a, b, allow_sub):
    """allow_sub is false for I-type: there funct7[5] is just the sign of the
    immediate. For funct3 = 101 the bit selects SRA in both formats."""
    sh = b & 31
    if f3 == 0b000: return ((a - b) if (f7_5 and allow_sub) else (a + b)) & MASK
    if f3 == 0b001: return (a << sh) & MASK
    if f3 == 0b010: return 1 if sx(a, 32) < sx(b, 32) else 0
    if f3 == 0b011: return 1 if a < b else 0
    if f3 == 0b100: return (a ^ b) & MASK
    if f3 == 0b101: return ((sx(a, 32) >> sh) & MASK) if f7_5 else (a >> sh)
    if f3 == 0b110: return (a | b) & MASK
    if f3 == 0b111: return (a & b) & MASK
    return (a + b) & MASK

def run_reference(program, steps):
    """A plain Python model of the same machine: regs, memory, pc."""
    regs = [0] * 32
    mem = {}
    pc = 0
    trace = []
    for _ in range(steps):
        instr = program[pc >> 2] if (pc >> 2) < len(program) else 0
        op = instr & 0x7F
        rd = (instr >> 7) & 0x1F
        f3 = (instr >> 12) & 0x7
        rs1 = (instr >> 15) & 0x1F
        rs2 = (instr >> 20) & 0x1F
        f7_5 = (instr >> 30) & 1
        a, b = regs[rs1], regs[rs2]
        i_imm = sx((instr >> 20) & 0xFFF, 12)
        s_imm = sx((((instr >> 25) & 0x7F) << 5) | ((instr >> 7) & 0x1F), 12)
        b_imm = sx((((instr >> 31) & 1) << 12) | (((instr >> 7) & 1) << 11) |
                   (((instr >> 25) & 0x3F) << 5) | (((instr >> 8) & 0xF) << 1), 13)
        u_imm = instr & 0xFFFFF000
        j_imm = sx((((instr >> 31) & 1) << 20) | (((instr >> 12) & 0xFF) << 12) |
                   (((instr >> 20) & 1) << 11) | (((instr >> 21) & 0x3FF) << 1), 21)
        wr, val, npc = False, 0, (pc + 4) & MASK
        if op == OP_R:
            wr, val = True, alu(f3, f7_5, a, b, True)
        elif op == OP_I:
            wr, val = True, alu(f3, f7_5, a, i_imm & MASK, False)
        elif op == OP_LOAD:
            wr, val = True, mem.get(mem_index(a + i_imm), 0)
        elif op == OP_STORE:
            mem[mem_index(a + s_imm)] = b
        elif op == OP_BRANCH:
            taken = {0: a == b, 1: a != b, 4: sx(a, 32) < sx(b, 32),
                     5: sx(a, 32) >= sx(b, 32), 6: a < b, 7: a >= b}.get(f3, False)
            if taken:
                npc = (pc + b_imm) & MASK
        elif op == OP_LUI:
            wr, val = True, u_imm
        elif op == OP_AUIPC:
            wr, val = True, (pc + u_imm) & MASK
        elif op == OP_JAL:
            wr, val, npc = True, (pc + 4) & MASK, (pc + j_imm) & MASK
        elif op == OP_JALR:
            wr, val, npc = True, (pc + 4) & MASK, (a + i_imm) & MASK & ~1
        trace.append({'pc': pc, 'instr': instr, 'reg_write': wr and rd != 0,
                      'rd': rd, 'result': val & MASK})
        if wr and rd != 0:
            regs[rd] = val & MASK
        pc = npc
    return regs, mem, trace

if __name__ == "__main__":
    with open("program.hex", "w") as f:
        for word in PROGRAM:
            f.write(f"{word:08x}\n")
    print(f"wrote program.hex, {len(PROGRAM)} instructions")
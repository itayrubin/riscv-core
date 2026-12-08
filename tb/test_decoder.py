import random
import cocotb
from cocotb.triggers import Timer

SETTLE = 1
MASK = 0xFFFFFFFF

OP_R      = 0b0110011
OP_I      = 0b0010011
OP_LOAD   = 0b0000011
OP_JALR   = 0b1100111
OP_STORE  = 0b0100011
OP_BRANCH = 0b1100011
OP_LUI    = 0b0110111
OP_AUIPC  = 0b0010111
OP_JAL    = 0b1101111

# --- encoders: build a 32-bit instruction word from its fields ---

def enc_r(funct7, rs2, rs1, funct3, rd, opcode):
    return (funct7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode

def enc_i(imm, rs1, funct3, rd, opcode):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode

def enc_s(imm, rs2, rs1, funct3, opcode):
    imm &= 0xFFF
    return ((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | ((imm & 0x1F) << 7) | opcode

def enc_b(imm, rs2, rs1, funct3, opcode):
    imm &= 0x1FFF
    return (((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25) | (rs2 << 20) \
         | (rs1 << 15) | (funct3 << 12) | (((imm >> 1) & 0xF) << 8) | (((imm >> 11) & 1) << 7) | opcode

def enc_u(imm20, rd, opcode):
    return ((imm20 & 0xFFFFF) << 12) | (rd << 7) | opcode

def enc_j(imm, rd, opcode):
    imm &= 0x1FFFFF
    return (((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21) | (((imm >> 11) & 1) << 20) \
         | (((imm >> 12) & 0xFF) << 12) | (rd << 7) | opcode

async def decode(dut, instr):
    dut.instr.value = instr
    await Timer(SETTLE, unit="ns")
    return {
        'opcode': int(dut.opcode.value), 'rd': int(dut.rd.value),
        'funct3': int(dut.funct3.value), 'rs1': int(dut.rs1.value),
        'rs2': int(dut.rs2.value), 'funct7': int(dut.funct7.value),
        'imm': int(dut.imm.value),
    }

# --- tests ---

@cocotb.test()
async def test_fixed_fields(dut):
    """The five register and function fields are plain bit slices, whatever the opcode."""
    for _ in range(300):
        instr = random.getrandbits(32)
        got = await decode(dut, instr)
        assert got['opcode'] == instr & 0x7F
        assert got['rd']     == (instr >> 7) & 0x1F
        assert got['funct3'] == (instr >> 12) & 0x7
        assert got['rs1']    == (instr >> 15) & 0x1F
        assert got['rs2']    == (instr >> 20) & 0x1F
        assert got['funct7'] == (instr >> 25) & 0x7F

@cocotb.test()
async def test_addi_by_hand(dut):
    """ADDI x5, x6, -1 — worked out on paper as an anchor."""
    got = await decode(dut, 0xFFF30293)
    assert got['opcode'] == OP_I
    assert got['rd'] == 5
    assert got['rs1'] == 6
    assert got['funct3'] == 0
    assert got['imm'] == 0xFFFFFFFF, f"expected -1, got {got['imm']:#x}"

@cocotb.test()
async def test_i_type(dut):
    for opcode in (OP_I, OP_LOAD, OP_JALR):
        for imm in [-2048, -1, 0, 1, 2047] + [random.randrange(-2048, 2048) for _ in range(50)]:
            instr = enc_i(imm, random.randrange(32), random.randrange(8), random.randrange(32), opcode)
            got = await decode(dut, instr)
            assert got['imm'] == imm & MASK, f"I imm={imm}: got {got['imm']:#x}"

@cocotb.test()
async def test_s_type(dut):
    for imm in [-2048, -1, 0, 1, 2047] + [random.randrange(-2048, 2048) for _ in range(50)]:
        instr = enc_s(imm, random.randrange(32), random.randrange(32), random.randrange(8), OP_STORE)
        got = await decode(dut, instr)
        assert got['imm'] == imm & MASK, f"S imm={imm}: got {got['imm']:#x}"

@cocotb.test()
async def test_b_type(dut):
    for imm in [-4096, -2, 0, 2, 4094] + [random.randrange(-2048, 2048) * 2 for _ in range(50)]:
        instr = enc_b(imm, random.randrange(32), random.randrange(32), random.randrange(8), OP_BRANCH)
        got = await decode(dut, instr)
        assert got['imm'] == imm & MASK, f"B imm={imm}: got {got['imm']:#x}"

@cocotb.test()
async def test_u_type(dut):
    for opcode in (OP_LUI, OP_AUIPC):
        for imm20 in [0, 1, 0xFFFFF, 0x80000] + [random.getrandbits(20) for _ in range(50)]:
            instr = enc_u(imm20, random.randrange(32), opcode)
            got = await decode(dut, instr)
            assert got['imm'] == (imm20 << 12) & MASK, f"U imm20={imm20:#x}: got {got['imm']:#x}"

@cocotb.test()
async def test_j_type(dut):
    for imm in [-(1 << 20), -2, 0, 2, (1 << 20) - 2] + [random.randrange(-(1 << 19), 1 << 19) * 2 for _ in range(50)]:
        instr = enc_j(imm, random.randrange(32), OP_JAL)
        got = await decode(dut, instr)
        assert got['imm'] == imm & MASK, f"J imm={imm}: got {got['imm']:#x}"

@cocotb.test()
async def test_r_type_has_no_immediate(dut):
    for _ in range(50):
        instr = enc_r(random.getrandbits(7), random.randrange(32), random.randrange(32),
                      random.randrange(8), random.randrange(32), OP_R)
        got = await decode(dut, instr)
        assert got['imm'] == 0, f"R-type should give imm 0, got {got['imm']:#x}"
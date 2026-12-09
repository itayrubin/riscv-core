import cocotb
from cocotb.triggers import Timer

SETTLE = 1

OP_R      = 0b0110011
OP_I      = 0b0010011
OP_LOAD   = 0b0000011
OP_JALR   = 0b1100111
OP_STORE  = 0b0100011
OP_BRANCH = 0b1100011
OP_LUI    = 0b0110111
OP_AUIPC  = 0b0010111
OP_JAL    = 0b1101111

KNOWN = {OP_R, OP_I, OP_LOAD, OP_JALR, OP_STORE, OP_BRANCH, OP_LUI, OP_AUIPC, OP_JAL}

(ALU_ADD, ALU_SUB, ALU_AND, ALU_OR, ALU_XOR,
 ALU_SLL, ALU_SRL, ALU_SLT, ALU_SLTU, ALU_SRA) = range(10)

RES_ALU, RES_MEM, RES_PC4, RES_IMM = 0, 1, 2, 3

def arith(opcode, funct3, funct7_5):
    if funct3 == 0b000:
        return ALU_SUB if (opcode == OP_R and funct7_5) else ALU_ADD
    if funct3 == 0b001: return ALU_SLL
    if funct3 == 0b010: return ALU_SLT
    if funct3 == 0b011: return ALU_SLTU
    if funct3 == 0b100: return ALU_XOR
    if funct3 == 0b101: return ALU_SRA if funct7_5 else ALU_SRL
    if funct3 == 0b110: return ALU_OR
    if funct3 == 0b111: return ALU_AND
    return ALU_ADD

def model(opcode, funct3, funct7_5):
    c = dict(reg_write=0, alu_src_a=0, alu_src_b=0, mem_read=0, mem_write=0,
             branch=0, jump=0, result_src=RES_ALU, alu_op=ALU_ADD)
    a = arith(opcode, funct3, funct7_5)
    if   opcode == OP_R: c.update(reg_write=1, alu_op=a)
    elif opcode == OP_I: c.update(reg_write=1, alu_src_b=1, alu_op=a)
    elif opcode == OP_LOAD: c.update(reg_write=1, alu_src_b=1, mem_read=1, result_src=RES_MEM)
    elif opcode == OP_STORE: c.update(alu_src_b=1, mem_write=1)
    elif opcode == OP_BRANCH: c.update(branch=1, alu_op=ALU_SUB)
    elif opcode == OP_LUI: c.update(reg_write=1, result_src=RES_IMM)
    elif opcode == OP_AUIPC: c.update(reg_write=1, alu_src_a=1, alu_src_b=1)
    elif opcode == OP_JAL: c.update(reg_write=1, jump=1, result_src=RES_PC4)
    elif opcode == OP_JALR: c.update(reg_write=1, alu_src_b=1, jump=1, result_src=RES_PC4)
    return c

async def apply(dut, opcode, funct3, funct7_5):
    dut.opcode.value = opcode
    dut.funct3.value = funct3
    dut.funct7_5.value = funct7_5
    await Timer(SETTLE, unit="ns")
    return dict(
        reg_write=int(dut.reg_write.value), alu_src_a=int(dut.alu_src_a.value),
        alu_src_b=int(dut.alu_src_b.value), mem_read=int(dut.mem_read.value),
        mem_write=int(dut.mem_write.value), branch=int(dut.branch.value),
        jump=int(dut.jump.value), result_src=int(dut.result_src.value),
        alu_op=int(dut.alu_op.value),
    )

@cocotb.test()
async def test_exhaustive(dut):
    """Every input the unit can ever see: 128 opcodes x 8 funct3 x 2 funct7_5."""
    for opcode in range(128):
        for funct3 in range(8):
            for f7 in (0, 1):
                got = await apply(dut, opcode, funct3, f7)
                want = model(opcode, funct3, f7)
                assert got == want, (
                    f"opcode={opcode:07b} funct3={funct3:03b} funct7_5={f7}\n"
                    f"  got  {got}\n  want {want}")

@cocotb.test()
async def test_unknown_opcode_is_inert(dut):
    """An opcode we do not implement must not write a register or memory."""
    for opcode in range(128):
        if opcode in KNOWN:
            continue
        for funct3 in range(8):
            got = await apply(dut, opcode, funct3, 1)
            assert got['reg_write'] == 0, f"opcode {opcode:07b} would write a register"
            assert got['mem_write'] == 0, f"opcode {opcode:07b} would write memory"
            assert got['jump'] == 0 and got['branch'] == 0

@cocotb.test()
async def test_funct7_means_different_things(dut):
    """The same bit selects SUB only in R-type, but selects SRA in both."""
    assert (await apply(dut, OP_I, 0b000, 1))['alu_op'] == ALU_ADD, \
        "ADDI with a negative immediate decoded as SUB"
    assert (await apply(dut, OP_R, 0b000, 1))['alu_op'] == ALU_SUB
    assert (await apply(dut, OP_R, 0b000, 0))['alu_op'] == ALU_ADD

    assert (await apply(dut, OP_R, 0b101, 1))['alu_op'] == ALU_SRA, "SRA"
    assert (await apply(dut, OP_R, 0b101, 0))['alu_op'] == ALU_SRL, "SRL"
    assert (await apply(dut, OP_I, 0b101, 1))['alu_op'] == ALU_SRA, "SRAI"
    assert (await apply(dut, OP_I, 0b101, 0))['alu_op'] == ALU_SRL, "SRLI"

@cocotb.test()
async def test_sltu_is_decoded(dut):
    """funct3 = 011 used to fall through to ADD; it is a real operation now."""
    assert (await apply(dut, OP_R, 0b011, 0))['alu_op'] == ALU_SLTU, "SLTU"
    assert (await apply(dut, OP_I, 0b011, 0))['alu_op'] == ALU_SLTU, "SLTIU"

@cocotb.test()
async def test_store_does_not_write_a_register(dut):
    got = await apply(dut, OP_STORE, 0b010, 0)
    assert got['reg_write'] == 0
    assert got['mem_write'] == 1
    assert got['alu_src_b'] == 1, "store needs rs1 + imm for the address"

@cocotb.test()
async def test_branch_subtracts(dut):
    got = await apply(dut, OP_BRANCH, 0b000, 0)
    assert got['branch'] == 1
    assert got['alu_op'] == ALU_SUB, "a branch compares by subtracting"
    assert got['reg_write'] == 0, "a branch must not write a register"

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

ALU_ADD, ALU_SUB, ALU_AND, ALU_OR, ALU_XOR, ALU_SLL, ALU_SRL, ALU_SLT = range(8)
RES_ALU, RES_MEM, RES_PC4, RES_IMM = 0, 1, 2, 3

F3_TO_ALU = {0b000: ALU_ADD, 0b001: ALU_SLL, 0b010: ALU_SLT, 0b100: ALU_XOR,
             0b101: ALU_SRL, 0b110: ALU_OR, 0b111: ALU_AND}

def model(opcode, funct3, funct7_5):
    c = dict(reg_write=0, alu_src_a=0, alu_src_b=0, mem_read=0, mem_write=0,
             branch=0, jump=0, result_src=RES_ALU, alu_op=ALU_ADD)
    arith = F3_TO_ALU.get(funct3, ALU_ADD)
    if opcode == OP_R and funct3 == 0b000 and funct7_5:
        arith = ALU_SUB
    if   opcode == OP_R:      c.update(reg_write=1, alu_op=arith)
    elif opcode == OP_I:      c.update(reg_write=1, alu_src_b=1, alu_op=arith)
    elif opcode == OP_LOAD:   c.update(reg_write=1, alu_src_b=1, mem_read=1, result_src=RES_MEM)
    elif opcode == OP_STORE:  c.update(alu_src_b=1, mem_write=1)
    elif opcode == OP_BRANCH: c.update(branch=1, alu_op=ALU_SUB)
    elif opcode == OP_LUI:    c.update(reg_write=1, result_src=RES_IMM)
    elif opcode == OP_AUIPC:  c.update(reg_write=1, alu_src_a=1, alu_src_b=1)
    elif opcode == OP_JAL:    c.update(reg_write=1, jump=1, result_src=RES_PC4)
    elif opcode == OP_JALR:   c.update(reg_write=1, alu_src_b=1, jump=1, result_src=RES_PC4)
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
async def test_addi_with_negative_immediate_is_still_add(dut):
    """funct7_5 is part of the immediate in I-type, not a SUB flag."""
    got = await apply(dut, OP_I, 0b000, 1)
    assert got['alu_op'] == ALU_ADD, "ADDI with a negative immediate decoded as SUB"
    got = await apply(dut, OP_R, 0b000, 1)
    assert got['alu_op'] == ALU_SUB, "R-type with funct7[5] should be SUB"
    got = await apply(dut, OP_R, 0b000, 0)
    assert got['alu_op'] == ALU_ADD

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
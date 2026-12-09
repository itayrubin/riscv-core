import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from riscv_asm import PROGRAM, run_reference, HALT_PC

CYCLES = 25
SETTLE = 1

@cocotb.test()
async def test_reference_matches_hand_worked_values(dut):
    """Check the Python model on its own, before trusting it to judge the RTL."""
    regs, mem, _ = run_reference(PROGRAM, CYCLES)
    expect = {
        1: 5, 2: 7, 3: 12, 4: 2, 5: 5, 6: 7, 7: 2, 8: 20, 9: 3, 10: 1,
        11: 0x12345000, 12: 12, 13: 0, 14: 42, 15: 68, 16: 0, 17: 1,
        18: 0xFFFFFFFF,   # -1
        19: 1,            # SLT  : signed, -1 < 5
        20: 0,            # SLTU : unsigned, 0xFFFFFFFF is not < 5
        21: 0xFFFFFFFF,   # SRAI : arithmetic shift keeps the sign
        22: 0x0FFFFFFF,   # SRLI : logical shift brings in zeros
    }
    for r, v in expect.items():
        assert regs[r] == v, f"model: x{r} = {regs[r]:#x}, expected {v:#x}"
    assert mem[0] == 12, "model: the store never reached memory"
    assert regs[13] == 0, "model: the branch should have skipped x13"
    assert regs[16] == 0, "model: the jump should have skipped x16"

@cocotb.test()
async def test_lockstep(dut):
    """Run the RTL and the model side by side, comparing after every instruction."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    dut.rst.value = 1
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    dut.rst.value = 0
    await Timer(SETTLE, unit="ns")

    _, _, trace = run_reference(PROGRAM, CYCLES)

    for step, want in enumerate(trace):
        got = {
            'pc': int(dut.dbg_pc.value),
            'instr': int(dut.dbg_instr.value),
            'reg_write': int(dut.dbg_reg_write.value),
            'rd': int(dut.dbg_rd.value),
            'result': int(dut.dbg_result.value),
        }
        ctx = (f"\nstep {step}: pc={want['pc']} instr={want['instr']:#010x}"
               f"\n  RTL   {got}"
               f"\n  model {{'pc': {want['pc']}, 'instr': {want['instr']}, "
               f"'reg_write': {int(want['reg_write'])}, 'rd': {want['rd']}, "
               f"'result': {want['result']}}}")

        assert got['pc'] == want['pc'], "program counter diverged" + ctx
        assert got['instr'] == want['instr'], "wrong instruction fetched" + ctx
        assert got['reg_write'] == int(want['reg_write']), "write enable diverged" + ctx
        if want['reg_write']:
            assert got['rd'] == want['rd'], "wrote the wrong register" + ctx
            assert got['result'] == want['result'], "wrote the wrong value" + ctx

        await RisingEdge(dut.clk)
        await Timer(SETTLE, unit="ns")

@cocotb.test()
async def test_core_halts_in_the_spin_loop(dut):
    """The last instruction jumps to itself; the pc must stop moving."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst.value = 1
    await RisingEdge(dut.clk)
    dut.rst.value = 0
    await Timer(SETTLE, unit="ns")

    for _ in range(45):
        await RisingEdge(dut.clk)
    await Timer(SETTLE, unit="ns")
    first = int(dut.dbg_pc.value)

    for _ in range(5):
        await RisingEdge(dut.clk)
        await Timer(SETTLE, unit="ns")
        assert int(dut.dbg_pc.value) == first, (
            f"pc moved off the spin loop: {first} -> {int(dut.dbg_pc.value)}")
    assert first == HALT_PC, f"expected to spin at pc={HALT_PC}, stuck at {first}"
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from riscv_asm import PROGRAM, run_reference, HALT_PC
from rv_model import CppModel

CYCLES = 32
SETTLE = 1

@cocotb.test()
async def test_python_model_matches_hand_worked_values(dut):
    """Level 1: check a model against values reasoned out on paper, no RTL."""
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
        assert regs[r] == v, f"python model: x{r} = {regs[r]:#x}, expected {v:#x}"
    assert mem[0] == 12, "python model: the store never reached memory"

@cocotb.test()
async def test_cpp_model_agrees_with_python_model(dut):
    """Level 2: two independent implementations of the same spec, compared.

    They are written in different languages with different structure, so a
    transcription slip in either one shows up here rather than being blamed on
    the RTL later.
    """
    _, py_mem, py_trace = run_reference(PROGRAM, CYCLES)
    with CppModel("program.hex") as cpp:
        cpp_trace = cpp.trace(CYCLES)
        for step, (p, c) in enumerate(zip(py_trace, cpp_trace)):
            want = {'pc': p['pc'], 'instr': p['instr'],
                    'reg_write': bool(p['reg_write']), 'rd': p['rd'],
                    'result': p['result']}
            assert c == want, f"models disagree at step {step}\n  cpp {c}\n  py  {want}"
        for r in range(32):
            assert cpp.reg(r) == run_reference(PROGRAM, CYCLES)[0][r], \
                f"final register x{r} differs between the models"
        assert cpp.mem(0) == py_mem[0]

@cocotb.test()
async def test_lockstep_against_cpp_model(dut):
    """Level 3: the RTL against the C++ model, compared after every instruction."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    dut.rst.value = 1
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    dut.rst.value = 0
    await Timer(SETTLE, unit="ns")

    with CppModel("program.hex") as cpp:
        for step in range(CYCLES):
            got = {
                'pc': int(dut.dbg_pc.value),
                'instr': int(dut.dbg_instr.value),
                'reg_write': bool(int(dut.dbg_reg_write.value)),
                'rd': int(dut.dbg_rd.value),
                'result': int(dut.dbg_result.value),
            }
            want = cpp.step()

            ctx = (f"\nstep {step}: pc={want['pc']} instr={want['instr']:#010x}"
                   f"\n  RTL   {got}"
                   f"\n  model {want}")

            assert got['pc'] == want['pc'], "program counter diverged" + ctx
            assert got['instr'] == want['instr'], "wrong instruction fetched" + ctx
            assert got['reg_write'] == want['reg_write'], "write enable diverged" + ctx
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
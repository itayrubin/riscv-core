"""Lockstep for the pipelined core.

The single-cycle comparison watched the pc, one instruction per clock. That
does not hold here: an instruction retires five cycles after it is fetched,
cycles go by with nothing retiring, and wrong-path instructions can retire that
should never have run.

So the comparison watches the WRITEBACK stage instead. Every cycle where an
instruction retires, it must be the next instruction the reference model
executes — same pc, same instruction word, same register write. That is the
right invariant for any pipeline, however deep.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from riscv_asm import PROGRAM, HALT_PC
from rv_model import CppModel

INSTRUCTIONS = 30     # how many retirements to check
MAX_CYCLES = 400      # give up rather than hang if nothing retires
SETTLE = 1

async def reset(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst.value = 1
    for _ in range(3):
        await RisingEdge(dut.clk)
    dut.rst.value = 0
    await Timer(SETTLE, unit="ns")

@cocotb.test()
async def test_lockstep_on_retirement(dut):
    await reset(dut)

    with CppModel("program.hex") as cpp:
        retired = 0
        for cycle in range(MAX_CYCLES):
            if int(dut.dbg_valid.value):
                got = {
                    'pc': int(dut.dbg_pc.value),
                    'instr': int(dut.dbg_instr.value),
                    'reg_write': bool(int(dut.dbg_reg_write.value)),
                    'rd': int(dut.dbg_rd.value),
                    'result': int(dut.dbg_result.value),
                }
                want = cpp.step()
                ctx = (f"\nretirement {retired} (cycle {cycle})"
                       f"\n  RTL   {got}"
                       f"\n  model {want}")

                assert got['pc'] == want['pc'], \
                    "a different instruction retired than the model expected" + ctx
                assert got['instr'] == want['instr'], "wrong instruction word" + ctx
                assert got['reg_write'] == want['reg_write'], "write enable differs" + ctx
                if want['reg_write']:
                    assert got['rd'] == want['rd'], "wrote the wrong register" + ctx
                    assert got['result'] == want['result'], "wrote the wrong value" + ctx

                retired += 1
                if retired == INSTRUCTIONS:
                    break

            await RisingEdge(dut.clk)
            await Timer(SETTLE, unit="ns")

        assert retired == INSTRUCTIONS, \
            f"only {retired} instructions retired in {MAX_CYCLES} cycles"

@cocotb.test()
async def test_pipeline_eventually_reaches_the_spin_loop(dut):
    await reset(dut)
    seen = []
    for _ in range(200):
        if int(dut.dbg_valid.value):
            seen.append(int(dut.dbg_pc.value))
        await RisingEdge(dut.clk)
        await Timer(SETTLE, unit="ns")
    assert HALT_PC in seen, f"the core never retired the instruction at pc={HALT_PC}"
    assert seen[-1] == HALT_PC, f"expected to end up spinning at {HALT_PC}, last pc was {seen[-1]}"
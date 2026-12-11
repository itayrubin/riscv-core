"""Lockstep on a constrained-random program.

The program is whatever `tb/random_program.py` last wrote into program.hex, so
this test makes no assumptions about its contents. It works against either
core: the pipelined one exposes dbg_valid and retires out of step with the
clock, the single-cycle one retires one instruction per cycle.

Driven by scripts/random_regress.sh, which runs it over many seeds.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from rv_model import CppModel

INSTRUCTIONS = 70
MAX_CYCLES = 600
SETTLE = 1

@cocotb.test()
async def test_random_program_lockstep(dut):
    pipelined = hasattr(dut, "dbg_valid")

    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst.value = 1
    for _ in range(3):
        await RisingEdge(dut.clk)
    dut.rst.value = 0
    await Timer(SETTLE, unit="ns")

    with CppModel("program.hex") as cpp:
        retired = 0
        for cycle in range(MAX_CYCLES):
            valid = int(dut.dbg_valid.value) if pipelined else 1
            if valid:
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

                assert got['pc'] == want['pc'], "a different instruction retired" + ctx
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
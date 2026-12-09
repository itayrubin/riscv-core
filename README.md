# RV32I CPU core

A 32-bit RISC-V processor written in Verilog, checked against an independent
reference model rather than against itself.

Each block is verified with [cocotb](https://www.cocotb.org/) testbenches, and
the assembled core runs real programs in lockstep against a Python model of the
same instruction set — compared after every instruction, on the program
counter, the instruction fetched, and every register write. When they disagree,
the failure names the step, the pc, the instruction and what each side thought
should happen.

**Status:** single-cycle core running and verified in lockstep. Pipelining next.

---

## Why build it this way

Plenty of student CPU projects stop at "it runs a program". This one is as much
about the verification environment as the processor: a reference model, edge
cases chosen deliberately rather than randomly, negative tests that check the
design *doesn't* do what it wasn't asked to, and an exhaustive sweep where the
input space is small enough to allow one.

That's the workflow design verification teams actually use, and it's where my
software background does real work rather than being beside the point.

---

## What's built

| Block | File | Verification |
|---|---|---|
| ALU | `rtl/alu.v` | 788 cases against a Python model |
| Register file | `rtl/regfile.v` | 5 targeted tests, incl. read-during-write |
| Decoder | `rtl/decoder.v` | ~700 cases across all six RV32I formats |
| Control unit | `rtl/control.v` | exhaustive: all 2048 possible inputs |
| Single-cycle core | `rtl/core.v` | lockstep against a Python model |

### ALU

The eight RV32I operations, pure combinational, 3-bit operation select. Tested
over 288 edge cases and 500 random ones. The edge values are `0x80000000`,
`0x7FFFFFFF` and `0xFFFFFFFF` — the most negative integer, the most positive,
and minus one, which is where sign and overflow bugs live. Random stimulus
alone would not find them: the odds of generating `0x80000000` by chance are 1
in 4 billion, and that is exactly the value that breaks a signed comparison
written without `$signed`.

### Register file

32 registers, two combinational read ports, one synchronous write port, with
`x0` hardwired to zero per the spec. Five tests, each aimed at one failure
mode: wrong address decoding, a missing `x0` guard, ignoring write enable, the
read ports miswired to one source, and read-during-write.

That last one pins down a deliberate choice. Reading and writing the same
register in one cycle returns the **old** value, because the reads are
continuous assignments off the register array while the write only lands at the
clock edge. Defined behaviour, not an accident — and it is what will force
explicit forwarding once the core is pipelined.

### Decoder

Splits a 32-bit instruction into opcode, `rd`, `funct3`, `rs1`, `rs2`, `funct7`
and a sign-extended immediate, across all six RV32I formats. The testbench
builds instructions from their fields in Python and checks that decoding
returns the same fields — encode and decode must be inverses, so an error in
either direction is caught.

### Control unit

Turns opcode and `funct3` into the control signals that drive everything else.
Its input space is 128 opcodes x 8 `funct3` values x 2 `funct7[5]` values, which
is small enough to test **exhaustively** rather than by sampling — 2048 cases,
every input the unit can ever see.

One test is worth calling out. In an R-type instruction `instr[30]` separates
`ADD` from `SUB`; in an I-type it is part of the immediate, and is simply set
whenever the immediate is negative. An implementation that checks the bit
without checking the opcode turns every `ADDI` with a negative immediate into a
`SUB`.

### Single-cycle core

Program counter, instruction memory, the four blocks above, data memory, branch
and jump logic, and the write-back mux — one instruction per clock.

Verification runs at three levels, and the order matters:

1. **A model against hand-worked values.** 22 register values reasoned out on
   paper, checked against the Python model, touching no RTL. Without this, a
   model and an RTL written by the same person can be wrong together.
2. **Two models against each other.** `model/rv32i.cpp` is an independent
   implementation of the same spec — different language, different data
   structures, 32-bit wraparound arithmetic instead of Python's arbitrary
   precision. A transcription slip in either one surfaces here.
3. **The RTL against the C++ model, in lockstep.** The model is compiled to a
   shared library and called from the cocotb testbench through `ctypes`, one
   step per clock, comparing pc, instruction fetched, write enable, destination
   register and value. A mismatch names the step, the pc, the instruction, and
   what each side expected.

This is the same shape as a production setup, where the reference model is
usually bound in through DPI-C rather than ctypes.

`tb/riscv_asm.py` is a small RV32I assembler and the Python model. The test
program covers arithmetic, logic, both shift types, both comparison types,
`LUI`, a store and a load, a taken branch and a jump, ending in a spin loop.

---

## Running it

Needs Verilator 5.036 or newer, Python 3, and cocotb.

```bash
pip install cocotb
python3 tb/riscv_asm.py    # writes program.hex

make                  # ALU
make DUT=regfile
make DUT=decoder
make DUT=control
make DUT=core         # the whole processor, in lockstep
```

The Makefile is parameterised by `DUT`, and each block builds into its own
`sim_build` directory so artifacts never leak between them.

---

## Known limitations

## Known limitations

Deliberate, and documented rather than hidden:

- **Loads and stores are word-aligned only** — no `LB`, `LH` or their unsigned
  forms, which need byte lanes in the data memory.
- **Branch comparisons use a separate comparator** rather than the ALU. This
  started as a workaround for the missing `SLTU`; now that the ALU has it, the
  logic could be shared, at the cost of another mux in front of the ALU.
- **No exceptions or CSRs** — an unimplemented opcode is silently inert rather
  than trapping.

Every RTL file sets `` `default_nettype none ``, so a mistyped signal name is a
compile error rather than a silent new wire.

---

## Next

## Next

- Byte and halfword memory access.
- A C++ reference model in place of the Python one, run against the standard
  `riscv-tests` suite.
- A 5-stage pipeline with hazard detection and forwarding.
- Synthesis through OpenLane on the sky130 PDK for area and timing numbers.

---

## Layout

```
rtl/        Verilog sources
tb/         cocotb testbenches, plus the assembler and reference model
Makefile    parameterised by DUT
NOTES.md    design decisions and a log of every bug hit along the way
program.hex the assembled test program
```

[`NOTES.md`](NOTES.md) is where the reasoning lives: why the shift amount is
masked to five bits, why `x0` is guarded in two places, what separates a latch
from a register, why RISC-V scatters immediate bits across the instruction word
— and a running account of what broke and how it was tracked down.

---

## Tools

Verilator · cocotb · GTKWave · Verilog · Python
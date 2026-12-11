# RV32I CPU core

A 32-bit RISC-V processor written in Verilog, in two versions — a single-cycle
core and a five-stage pipelined one — each checked against an independent
reference model rather than against itself.

**Status:** both cores run programs and pass lockstep verification against a
C++ model of the instruction set, over a hand-written program and 300
constrained-random ones.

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
| ALU | `rtl/alu.v` | 1,600 cases against a Python model |
| Register file | `rtl/regfile.v` | 5 targeted tests, incl. read-during-write |
| Decoder | `rtl/decoder.v` | ~700 cases across all six RV32I formats |
| Control unit | `rtl/control.v` | exhaustive: all 2,048 possible inputs |
| Single-cycle core | `rtl/core.v` | lockstep against the C++ model |
| Pipelined core | `rtl/core_pipelined.v` | lockstep on instruction retirement |

### ALU

The ten RV32I operations, pure combinational, 4-bit operation select. Tested
over edge cases and 1,000 random ones. The edge values are `0x80000000`,
`0x7FFFFFFF` and `0xFFFFFFFF` — the most negative integer, the most positive,
and minus one, which is where sign and overflow bugs live. Random stimulus
alone would not find them: the odds of generating `0x80000000` by chance are 1
in 4 billion, and that is exactly the value that separates `SLT` from `SLTU`
and `SRL` from `SRA`.

### Register file

32 registers, two read ports, one write port, with `x0` hardwired to zero.

Read-during-write behaviour is a parameter. The single-cycle core needs reads
to return the **old** value — there the read feeds the ALU that produces the
write, so forwarding inside the register file would be a combinational loop.
The pipelined core needs the opposite: an instruction in ID may be reading a
register another is writing in WB that same cycle, and no EX-stage forwarding
path reaches back that far.

### Decoder

Splits a 32-bit instruction into its fields across all six RV32I formats. The
testbench builds instructions from their fields in Python and checks that
decoding returns the same fields — encode and decode must be inverses, so an
error in either direction is caught.

### Control unit

Its input space is 128 opcodes x 8 `funct3` values x 2 `funct7[5]` values, small
enough to test **exhaustively** rather than by sampling — 2,048 cases, every
input the unit can ever see.

One subtlety worth calling out: `funct7[5]` means different things depending on
`funct3`. At `funct3 = 000` it selects `SUB`, but only in an R-type — in an
I-type it is simply the sign of the immediate, so `ADDI x1, x2, -1` must stay an
`ADD`. At `funct3 = 101` it selects `SRA` in **both** formats, because for
shift-immediates `imm[11:5]` is an opcode field rather than part of a value.

### Single-cycle core

Program counter, instruction memory, the four blocks above, data memory, branch
and jump logic, and the write-back mux — one instruction per clock.

### Pipelined core

The same datapath split into IF / ID / EX / MEM / WB, with all three hazard
classes handled:

- **Forwarding** — a value computed but not yet written back is routed from MEM
  or WB straight into the ALU inputs. MEM takes priority over WB, since it
  holds the more recent instruction. The forwarded values feed the branch
  comparison, the `JALR` target and the store data as well, not only the ALU.
- **Load-use stall** — a load's data does not exist until the end of MEM, so no
  forwarding path can supply the instruction right behind it. That one
  instruction is held in ID for a single cycle; by the time it reaches EX the
  load is in WB and ordinary forwarding takes over.
- **Branch flush** — a branch resolves in EX, by which point two instructions
  behind it are already in ID and IF. Both pipeline registers are cleared to
  bubbles on a redirect.

It was built in three passes, and the testbench failed differently each time:

| Pass | Failure | Cause |
|---|---|---|
| no hazard handling | retirement 2: `ADD x3, x1, x2` gave 0, not 12 | both operands stale |
| forwarding only | retirement 14: pc 56 retired instead of 60 | wrong-path instruction after a taken branch |
| stall and flush added | — | — |

Building all three at once would have made a failure hard to attribute. This
way each pass also proved the testbench actually catches that class of bug.

---

---
## Waveforms

![Load-use stall and forwarding](docs/waveform.png)

`ex_mem_read_w` pulses twice in this window but `stall` only once. The first
load writes `x12`, which the next instruction does not read, so the pipeline
keeps going. The second load writes `x23` while the next instruction reads
`x23`, so `stall` goes high for one cycle and `forward_a` becomes `10`, taking
the operand from writeback instead of the register file.

To reproduce:

```bash
make DUT=core_pipelined WAVES=1
gtkwave dump.vcd wave.gtkw
```
---

## Verification

Three levels, and the order matters:

1. **A model against hand-worked values.** Register values reasoned out on
   paper, checked against the Python model, touching no RTL. Without this, a
   model and an RTL written by the same person can be wrong together.
2. **Two models against each other.** `model/rv32i.cpp` is an independent
   implementation of the same spec — different language, different data
   structures, 32-bit wraparound arithmetic instead of Python's arbitrary
   precision. A transcription slip in either surfaces here.
3. **The RTL against the C++ model, in lockstep.** The model is compiled to a
   shared library and called from the cocotb testbench through `ctypes`,
   comparing the program counter, the instruction fetched, and every register
   write.

The pipelined core needed level 3 rewritten. One instruction per clock no
longer holds: an instruction retires five cycles after it is fetched, cycles go
by with nothing retiring, and wrong-path instructions can retire that should
never have run. So the comparison watches the **writeback stage** — every cycle
where an instruction retires, it must be the next one the model executes. That
invariant holds for any pipeline, however deep.

A production setup looks the same, with the reference model bound in through
DPI-C rather than ctypes.

### Constrained-random testing

A fixed test program only covers what someone thought to write down.
`tb/random_program.py` generates legal RV32I programs from a seed, and
`scripts/random_regress.sh` runs them through a core in lockstep with the C++
model. 300 programs — roughly 20,000 instructions — pass against both cores.

The generator is not uniformly random, and that is the point. Uniform random
registers almost never collide, so the forwarding paths would barely be
touched. Instead:

- **75% of source operands come from the last three registers written**, which
  produces dependencies at distances 1, 2 and 3 — exactly the distances where
  forwarding from MEM, from WB, and from the register file differ.
- **Every generated load is immediately followed by a use of its result**, the
  one hazard forwarding cannot cover.
- **Branches are forward-only and land inside the program**, so nothing loops
  forever and nothing runs off the end.

Every program is reproducible from its seed, so a failure is a one-line
command away from being reproduced exactly.

---

## Running it

Needs Verilator 5.036 or newer, Python 3, cocotb, and a C++ compiler.

```bash
pip install cocotb
python3 tb/riscv_asm.py    # assembles the test program into program.hex

make                       # ALU
make DUT=regfile
make DUT=decoder
make DUT=control
make DUT=core              # single-cycle processor
make DUT=core_pipelined    # five-stage pipeline

./scripts/random_regress.sh 200 core_pipelined   # constrained-random regression
./scripts/random_regress.sh 100 core
```

The C++ model builds itself on first use. Each block builds into its own
`sim_build` directory so artifacts never leak between them.

---

## Known limitations

Deliberate, and documented rather than hidden:

- **Loads and stores are word-aligned only** — no `LB`, `LH` or their unsigned
  forms, which need byte lanes in the data memory.
- **The load-use stall is conservative.** It does not check whether the
  instruction in ID actually reads `rs1` or `rs2`, so it can stall a cycle it
  did not need to. Over-stalling is always safe; under-stalling is not.
- **Branches are resolved in EX with no prediction** — every taken branch costs
  two flushed cycles.
- **Branch comparisons use a separate comparator** rather than the ALU. This
  started as a workaround for a missing `SLTU`; now that the ALU has it, the
  logic could be shared at the cost of another mux.
- **No exceptions or CSRs** — an unimplemented opcode is silently inert rather
  than trapping. This is also why the standard `riscv-tests` suite will not run
  here as-is: those tests signal pass and fail through `ecall` and set up
  `mtvec`. Adding minimal CSR support is the route to running them.
- **Memory addresses wrap** rather than being decoded: the core indexes its 1 KB
  data memory with the low address bits and lets the rest fall off. Both
  reference models wrap identically, so the comparison stays honest.

Every RTL file sets `` `default_nettype none ``, so a mistyped signal name is a
compile error rather than a silent new wire.

---

## Synthesis

Both cores synthesise cleanly with yosys. `scripts/synth.sh` runs the flow and
keeps the reports in `synth/`.

|  | single-cycle | pipelined | difference |
|---|---|---|---|
| flip-flops | 9,278 | 9,904 | +626 |
| logic cells | 14,070 | 14,686 | +616 |
| total cells | 23,348 | 24,590 | +1,242 |

**No inferred latches in either core** — yosys reports zero problems. That is
the payoff for assigning every control signal a default before the `case`.

Three things the reports made visible that simulation did not:

- **The data memory became 8,192 flip-flops, not a RAM block.** The read is
  combinational, and real memory macros — on an FPGA or in silicon — need a
  registered read. Giving the memory a registered output would map it to a
  block RAM and remove most of the mux tree around it. It is the single
  largest thing in the design.
- **Roughly 256 of the pipeline's 626 extra flip-flops exist only for
  verification.** The pc and the instruction word are carried through all four
  pipeline registers to feed the debug taps. A production design would keep
  the pc, which exceptions need, but not the full instruction word.
- **Pipelining cost about 5% more cells** for a theoretical 5x throughput, and
  the write-first register file needed for it cost 84 cells.

These are generic gates, not a technology library: the numbers compare the two
cores against each other, and say nothing about area in µm² or achievable
clock frequency. That needs a place-and-route flow such as OpenLane.

---

## Next

- Byte and halfword memory access.
- Run the standard `riscv-tests` suite against the C++ model and the RTL.
- Static branch prediction, to cut the two-cycle penalty on taken branches.
- Synthesis through OpenLane on the sky130 PDK for area and timing numbers.

---

## Layout

```
rtl/        Verilog sources
tb/         cocotb testbenches, the assembler, the random generator, the Python model
model/      the C++ reference model
scripts/    the constrained-random regression driver
Makefile    parameterised by DUT
NOTES.md    design decisions and a log of every bug hit along the way
program.hex the assembled test program
```

[`NOTES.md`](NOTES.md) is where the reasoning lives: why the shift amount is
masked to five bits, why `x0` is guarded in two places, what separates a latch
from a register, why RISC-V scatters immediate bits across the instruction word,
why the register file needed a parameter — and a running account of what broke
and how it was tracked down.

---

## Tools

Verilator · cocotb · GTKWave · Verilog · C++ · Python
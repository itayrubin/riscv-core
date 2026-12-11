#!/usr/bin/env bash
# Synthesise a core with yosys and keep the report. Not a tape-out flow — a
# generic-gate mapping that gives real gate and flip-flop counts, and will
# complain about anything that cannot actually be built.
set -eu
TOP=${1:-core_pipelined}
mkdir -p synth
yosys -p "
  read_verilog rtl/alu.v rtl/regfile.v rtl/decoder.v rtl/control.v rtl/${TOP}.v
  hierarchy -top ${TOP}
  check
  synth -top ${TOP}
  stat
" 2>&1 | tee "synth/${TOP}.txt"
echo
echo "report written to synth/${TOP}.txt"
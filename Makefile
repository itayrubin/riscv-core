SIM ?= verilator
TOPLEVEL_LANG ?= verilog
DUT ?= alu

CORE_SRCS = $(PWD)/rtl/alu.v $(PWD)/rtl/regfile.v $(PWD)/rtl/decoder.v $(PWD)/rtl/control.v

ifeq ($(DUT),core)
VERILOG_SOURCES = $(CORE_SRCS) $(PWD)/rtl/core.v
EXTRA_ARGS += -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM
else ifeq ($(DUT),core_pipelined)
VERILOG_SOURCES = $(CORE_SRCS) $(PWD)/rtl/core_pipelined.v
EXTRA_ARGS += -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM
else
VERILOG_SOURCES = $(PWD)/rtl/$(DUT).v
endif

TOPLEVEL = $(DUT)
MODULE = test_$(DUT)
SIM_BUILD = $(PWD)/sim_build_$(DUT)
export PYTHONPATH := $(PWD)/tb

ifeq ($(WAVES),1)
EXTRA_ARGS += --trace --trace-structs -DTRACE
endif

include $(shell cocotb-config --makefiles)/Makefile.sim

# The core tests run the fixed program from tb/riscv_asm.py; test_random runs
# whatever tb/random_program.py last wrote. Both write program.hex, so running
# one after the other left the wrong program loaded. Regenerate the fixed
# program before every core run so the tests cannot affect each other.
ifneq ($(filter core core_pipelined,$(DUT)),)
ifneq ($(MODULE),test_random)
results.xml: fixed_program
endif
endif

.PHONY: fixed_program
fixed_program:
	python3 $(PWD)/tb/riscv_asm.py
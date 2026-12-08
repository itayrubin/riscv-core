SIM ?= verilator
TOPLEVEL_LANG ?= verilog
DUT ?= alu

ifeq ($(DUT),core)
VERILOG_SOURCES = $(PWD)/rtl/alu.v $(PWD)/rtl/regfile.v $(PWD)/rtl/decoder.v \
                  $(PWD)/rtl/control.v $(PWD)/rtl/core.v
EXTRA_ARGS += -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM
else
VERILOG_SOURCES = $(PWD)/rtl/$(DUT).v
endif

TOPLEVEL = $(DUT)
MODULE = test_$(DUT)
SIM_BUILD = $(PWD)/sim_build_$(DUT)
export PYTHONPATH := $(PWD)/tb

include $(shell cocotb-config --makefiles)/Makefile.sim
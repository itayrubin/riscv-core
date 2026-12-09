import random
import cocotb
from cocotb.triggers import Timer

MASK = 0xFFFFFFFF
SETTLE = 1

ADD, SUB, AND, OR, XOR, SLL, SRL, SLT, SLTU, SRA = range(10)
IMPLEMENTED = list(range(10))

def to_signed(v):
	return v - (1 << 32) if v & (1 << 31) else v
def model(a, b, op):
	sh = b & 31
	if op == ADD: return (a + b) & MASK
	if op == SUB: return (a - b) & MASK
	if op == AND: return a & b
	if op == OR: return a | b
	if op == XOR: return a ^ b
	if op == SLL: return ( a << (b & sh)) & MASK
	if op == SRL: return a >> sh
	if op == SLT: return 1 if to_signed(a) < to_signed(b) else 0
	if op == SLTU: return 1 if a < b else 0
	if op == SRA: return (to_signed(a) >> sh) & MASK
	return 0

async def check(dut, a, b, op):
	dut.a.value = a
	dut.b.value = b
	dut.op.value = op
	await Timer(SETTLE, unit = "ns")
	got = int(dut.result.value)
	want = model(a, b, op)
	assert got == want, f"op={op} a={a:#010x} b={b:#010x} got {got:#010x}, want {want:#010x}"

@cocotb.test()
async def test_edge_cases(dut):
	values = [0, 1, 2, 0xFFFFFFFF, 0x80000000, 0X7FFFFFFF]
	for op in IMPLEMENTED:
		for a in values:
			for b in values:
				await check(dut,a,b,op)

@cocotb.test()
async def test_random(dut):
	len = 1000
	bits = 32
	for _ in range(len):
		await check(dut, random.getrandbits(bits), random.getrandbits(bits),
                    random.choice(IMPLEMENTED))

@cocotb.test()
async def test_sra_keeps_the_sign(dut):
	await check(dut, 0x80000000, 4, SRA)
	await check(dut, 0x80000000, 4, SRL)
	dut.a.value = 0x80000000
	dut.b.value = 4
	dut.op.value = SRA
	await Timer(SETTLE, unit = "ns")
	assert int(dut.result.value) == 0xF8000000, "SRA should sign-extend"
	dut.op.value = SRL
	await Timer(SETTLE, unit = "ns")
	assert int(dut.result.value) == 0x08000000, "SRL should shift in zeroes"

@cocotb.test()
async def test_slt_vs_sltu(dut):
	dut.a.value = 0xFFFFFFFF
	dut.b.value = 1 
	dut.op.value = SLT
	await Timer(SETTLE, unit = "ns")
	assert int(dut.result.value) == 1, "signes -1 < 1"
	dut.op.value = SLTU
	await Timer(SETTLE, unit = "ns")
	assert int(dut.result.value) == 0, "unsigned: 0xFFFFFFF is not < 1"

@cocotb.test()
async def test_unused_opcodes_give_zero(dut):
	bits = 32
	a = 10
	b = 16
	for op in range(a, b):
		for _ in range(a):
			await check(dut, random.getrandbits(bits), random.getrandbits(bits), op)
			

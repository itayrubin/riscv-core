// A reference implementation of RV32I, independent of the Verilog.
//
// It executes one instruction per call to step() and reports exactly what the
// core's debug taps expose: the pc, the instruction word, and the register
// write that instruction performed. The testbench runs this alongside the RTL
// simulation and compares after every instruction.
//
// Build:  g++ -O2 -std=c++17 -shared -fPIC -o model/librv32i.so model/rv32i.cpp
// The Python wrapper builds it automatically when the source is newer.

#include <cstdint>
#include <cstdio>

static constexpr uint32_t MEM_WORDS = 256;

struct Step {
    uint32_t pc;
    uint32_t instr;
    uint32_t reg_write;   // 1 only when a register other than x0 is written
    uint32_t rd;
    uint32_t result;
};

struct Sim {
    uint32_t regs[32];
    uint32_t imem[MEM_WORDS];
    uint32_t dmem[MEM_WORDS];
    uint32_t pc;
};

// Sign-extend the low `bits` of v to a full 32-bit signed value.
static inline int32_t sx(uint32_t v, int bits) {
    const uint32_t m = 1u << (bits - 1);
    return static_cast<int32_t>((v ^ m) - m);
}

// Right-shifting a negative signed value is arithmetic in C++20 and on every
// mainstream compiler before it. This is the one place the model leans on that.
static inline uint32_t sra(uint32_t a, uint32_t sh) {
    return static_cast<uint32_t>(static_cast<int32_t>(a) >> sh);
}

// allow_sub is false for I-type: there funct7[5] is just the sign of the
// immediate, so ADDI with a negative immediate must stay an ADD. For
// funct3 = 101 the bit selects SRA in both formats, because for shift
// immediates imm[11:5] is an opcode field rather than part of a value.
static uint32_t alu(uint32_t f3, bool f7_5, uint32_t a, uint32_t b, bool allow_sub) {
    const uint32_t sh = b & 31u;
    switch (f3) {
        case 0x0: return (f7_5 && allow_sub) ? (a - b) : (a + b);
        case 0x1: return a << sh;
        case 0x2: return (static_cast<int32_t>(a) < static_cast<int32_t>(b)) ? 1u : 0u;
        case 0x3: return (a < b) ? 1u : 0u;
        case 0x4: return a ^ b;
        case 0x5: return f7_5 ? sra(a, sh) : (a >> sh);
        case 0x6: return a | b;
        case 0x7: return a & b;
        default:  return a + b;
    }
}

// Same truncation the RTL performs: word index, low bits only.
static inline uint32_t mem_index(uint32_t byte_addr) {
    return (byte_addr >> 2) & (MEM_WORDS - 1u);
}

static void step(Sim &s, Step &out) {
    const uint32_t pc = s.pc;
    const uint32_t instr = (pc >> 2) < MEM_WORDS ? s.imem[pc >> 2] : 0u;

    const uint32_t op  =  instr        & 0x7Fu;
    const uint32_t rd  = (instr >>  7) & 0x1Fu;
    const uint32_t f3  = (instr >> 12) & 0x07u;
    const uint32_t rs1 = (instr >> 15) & 0x1Fu;
    const uint32_t rs2 = (instr >> 20) & 0x1Fu;
    const bool   f7_5  = (instr >> 30) & 1u;

    const uint32_t a = s.regs[rs1];
    const uint32_t b = s.regs[rs2];

    const int32_t  i_imm = sx((instr >> 20) & 0xFFFu, 12);
    const int32_t  s_imm = sx((((instr >> 25) & 0x7Fu) << 5) | ((instr >> 7) & 0x1Fu), 12);
    const int32_t  b_imm = sx((((instr >> 31) & 1u) << 12) | (((instr >> 7) & 1u) << 11) |
                              (((instr >> 25) & 0x3Fu) << 5) | (((instr >> 8) & 0xFu) << 1), 13);
    const uint32_t u_imm = instr & 0xFFFFF000u;
    const int32_t  j_imm = sx((((instr >> 31) & 1u) << 20) | (((instr >> 12) & 0xFFu) << 12) |
                              (((instr >> 20) & 1u) << 11) | (((instr >> 21) & 0x3FFu) << 1), 21);

    bool wr = false;
    uint32_t val = 0;
    uint32_t npc = pc + 4u;

    switch (op) {
        case 0x33:                                      // R-type
            wr = true; val = alu(f3, f7_5, a, b, true);
            break;
        case 0x13:                                      // I-type arithmetic
            wr = true; val = alu(f3, f7_5, a, static_cast<uint32_t>(i_imm), false);
            break;
        case 0x03: {                                    // LW
            // The RTL indexes the memory with the low address bits and lets
            // anything above them fall off, so the model must wrap the same
            // way. Documented as a limitation: there is no address decoding.
            wr = true;
            val = s.dmem[mem_index(a + static_cast<uint32_t>(i_imm))];
            break;
        }
        case 0x23: {                                    // SW
            s.dmem[mem_index(a + static_cast<uint32_t>(s_imm))] = b;
            break;
        }
        case 0x63: {                                    // branches
            bool taken = false;
            switch (f3) {
                case 0x0: taken = (a == b); break;
                case 0x1: taken = (a != b); break;
                case 0x4: taken = (static_cast<int32_t>(a) <  static_cast<int32_t>(b)); break;
                case 0x5: taken = (static_cast<int32_t>(a) >= static_cast<int32_t>(b)); break;
                case 0x6: taken = (a <  b); break;
                case 0x7: taken = (a >= b); break;
                default:  break;
            }
            if (taken) npc = pc + static_cast<uint32_t>(b_imm);
            break;
        }
        case 0x37:                                      // LUI
            wr = true; val = u_imm;
            break;
        case 0x17:                                      // AUIPC
            wr = true; val = pc + u_imm;
            break;
        case 0x6F:                                      // JAL
            wr = true; val = pc + 4u; npc = pc + static_cast<uint32_t>(j_imm);
            break;
        case 0x67:                                      // JALR
            wr = true; val = pc + 4u;
            npc = (a + static_cast<uint32_t>(i_imm)) & ~1u;
            break;
        default:                                        // not implemented: inert
            break;
    }

    out.pc        = pc;
    out.instr     = instr;
    out.reg_write = (wr && rd != 0) ? 1u : 0u;
    out.rd        = rd;
    out.result    = val;

    if (wr && rd != 0) s.regs[rd] = val;
    s.pc = npc;
}

extern "C" {

void *rv_create(const char *hexfile) {
    Sim *s = new Sim();
    for (uint32_t i = 0; i < 32; ++i) s->regs[i] = 0;
    for (uint32_t i = 0; i < MEM_WORDS; ++i) { s->imem[i] = 0; s->dmem[i] = 0; }
    s->pc = 0;

    FILE *f = std::fopen(hexfile, "r");
    if (!f) { delete s; return nullptr; }
    uint32_t word = 0, i = 0;
    while (i < MEM_WORDS && std::fscanf(f, "%x", &word) == 1) s->imem[i++] = word;
    std::fclose(f);
    return s;
}

void rv_step(void *h, Step *out) { step(*static_cast<Sim *>(h), *out); }

uint32_t rv_reg(void *h, uint32_t i) { return static_cast<Sim *>(h)->regs[i & 31u]; }

uint32_t rv_mem(void *h, uint32_t byte_addr) {
    return static_cast<Sim *>(h)->dmem[mem_index(byte_addr)];
}

void rv_destroy(void *h) { delete static_cast<Sim *>(h); }

}
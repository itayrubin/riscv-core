
`default_nettype none

module core #(
    parameter PROGRAM = "program.hex",
    parameter IMEM_WORDS = 256,
    parameter DMEM_WORDS = 256
) (
    input wire clk,
    input wire rst,
    output wire [31:0] dbg_pc,
    output wire [31:0] dbg_instr,
    output wire dbg_reg_write,
    output wire [4:0] dbg_rd,
    output wire [31:0] dbg_result
);
    localparam IMEM_AW = $clog2(IMEM_WORDS);
    localparam DMEM_AW = $clog2(DMEM_WORDS);
    localparam OP_JALR = 7'b1100111;
    
    // ---------------- program counter ----------------

    reg [31:0] pc;
    wire [31:0] pc_plus4 = pc + 32'd4;
    reg [31:0] pc_next;

    // ---------------- instruction memory ----------------

    reg [31:0] imem [0:IMEM_WORDS-1];
    initial $readmemh(PROGRAM, imem);
    wire [31:0] instr = imem[pc[IMEM_AW+1 :2]];

    // ---------------- decode ----------------

    wire [6:0] opcode;
    wire [4:0] rd, rs1, rs2;
    wire [2:0] funct3;
    wire [6:0] funct7;
    wire [31:0] imm;

    decoder u_decoder (
        .instr(instr), .opcode(opcode), .rd(rd), .funct3(funct3), .rs1(rs1), .rs2(rs2), .funct7(funct7), .imm(imm)
    );

     // ---------------- control ----------------

    wire reg_write, alu_src_a, alu_src_b, mem_read, mem_write, branch, jump;
    wire [1:0] result_src;
    wire [3:0] alu_op;

    control u_control (
        .opcode(opcode), .funct3(funct3), .funct7_5(funct7[5]),
        .reg_write(reg_write), .alu_src_a(alu_src_a), .alu_src_b(alu_src_b),
        .mem_read(mem_read), .mem_write(mem_write), .branch(branch), .jump(jump),
        .result_src(result_src), .alu_op(alu_op)
    );

    // ---------------- register file ----------------

    wire [31:0] rdata1, rdata2;
    reg  [31:0] result;

    regfile u_regfile (
        .clk(clk), .we(reg_write), .rs1(rs1), .rs2(rs2), .rd(rd),
        .wdata(result), .rdata1(rdata1), .rdata2(rdata2)
    );

    // ---------------- ALU ----------------

    wire [31:0] alu_a = alu_src_a ? pc : rdata1;
    wire [31:0] alu_b = alu_src_b ? imm : rdata2;
    wire [31:0] alu_result;

    alu u_alu (.a(alu_a), .b(alu_b), .op(alu_op), .result(alu_result));
    
    
    // ---------------- data memory (word aligned) ----------------

    reg [31:0] dmem [0:DMEM_WORDS-1];
    wire [DMEM_AW-1 :0] dmem_addr = alu_result[DMEM_AW+1:2];
    wire [31:0] mem_rdata = mem_read ? dmem[dmem_addr] : 32'd0;

    always @(posedge clk) begin
        if (mem_write)
            dmem[dmem_addr] <= rdata2;
    end


    // ---------------- branch decision ----------------
    
    reg branch_taken;
    always @(*) begin
        case (funct3)
            3'b000:  branch_taken = (rdata1 == rdata2);                   // BEQ
            3'b001:  branch_taken = (rdata1 != rdata2);                   // BNE
            3'b100:  branch_taken = ($signed(rdata1) <  $signed(rdata2)); // BLT
            3'b101:  branch_taken = ($signed(rdata1) >= $signed(rdata2)); // BGE
            3'b110:  branch_taken = (rdata1 <  rdata2);                   // BLTU
            3'b111:  branch_taken = (rdata1 >= rdata2);                   // BGEU
            default: branch_taken = 1'b0;
        endcase
    end

    // ---------------- write-back mux ----------------
    always @(*) begin
        case (result_src)
            2'd0:    result = alu_result;
            2'd1:    result = mem_rdata;
            2'd2:    result = pc_plus4;
            2'd3:    result = imm;
            default: result = alu_result;
        endcase
    end

    // ---------------- next PC ----------------
    always @(*) begin
        if (jump && opcode == OP_JALR)
            pc_next = (rdata1 + imm) & ~32'd1;
        else if (jump)
            pc_next = pc + imm;
        else if (branch && branch_taken)
            pc_next = pc + imm;
        else
            pc_next = pc_plus4;
    end

    always @(posedge clk) begin
        if (rst)
            pc <= 32'd0;
        else
            pc <= pc_next;
    end

    // ---------------- verification taps ----------------
    assign dbg_pc = pc;
    assign dbg_instr = instr;
    assign dbg_reg_write = reg_write && (rd != 5'd0);
    assign dbg_rd = rd;
    assign dbg_result = result;

endmodule


`default_nettype none
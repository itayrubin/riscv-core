`default_nettype none

module control (
    input  wire [6:0] opcode,
    input  wire [2:0] funct3,
    input  wire funct7_5,
    output reg reg_write,
    output reg alu_src_a, //0=rs1 , 1 = pc   
    output reg alu_src_b, // 0= rs2, 1 = imm
    output reg mem_read,
    output reg mem_write,
    output reg branch,
    output reg jump,
    output reg  [1:0] result_src,
    output reg  [3:0] alu_op
);

    localparam OP_R = 7'b0110011;
    localparam OP_I = 7'b0010011;
    localparam OP_LOAD = 7'b0000011;
    localparam OP_JALR = 7'b1100111;
    localparam OP_STORE = 7'b0100011;
    localparam OP_BRANCH = 7'b1100011;
    localparam OP_LUI = 7'b0110111;
    localparam OP_AUIPC = 7'b0010111;
    localparam OP_JAL = 7'b1101111;

    localparam ALU_ADD = 4'b0000;
    localparam ALU_SUB = 4'b0001;
    localparam ALU_AND = 4'b0010;
    localparam ALU_OR  = 4'b0011;
    localparam ALU_XOR = 4'b0100;
    localparam ALU_SLL = 4'b0101;
    localparam ALU_SRL = 4'b0110;
    localparam ALU_SLT = 4'b0111;
    localparam ALU_SLTU = 4'b1000;
    localparam ALU_SRA  = 4'b1001;

    localparam RES_ALU = 2'd0;
    localparam RES_MEM = 2'd1;
    localparam RES_PC4 = 2'd2;
    localparam RES_IMM = 2'd3;

    reg [3:0] arith_op;

    // funct7[5] means different things depending on funct3:
    //   funct3 = 000 : SUB, but only in an R-type. In an I-type this bit is
    //                  just the sign of the immediate, so ADDI stays ADD.
    //   funct3 = 101 : SRA, in BOTH R-type and I-type. For shift-immediates
    //                  imm[11:5] is a real opcode f

    always @(*) begin
        case (funct3)
            3'b000: arith_op = (opcode == OP_R && funct7_5) ? ALU_SUB : ALU_ADD;
            3'b001: arith_op = ALU_SLL;
            3'b010: arith_op = ALU_SLT;
            3'b011:  arith_op = ALU_SLTU;
            3'b100: arith_op = ALU_XOR;
            3'b101:  arith_op = funct7_5 ? ALU_SRA : ALU_SRL;
            3'b110: arith_op = ALU_OR;
            3'b111: arith_op = ALU_AND;
            default: arith_op = ALU_ADD;
        endcase
    end

    // Defaults first, then each branch overrides only what it needs. Any
    // signal left unassigned on some path would infer a latch.

    always @(*) begin
        reg_write = 1'b0;
        alu_src_a = 1'b0;
        alu_src_b = 1'b0;
        mem_read = 1'b0;
        mem_write = 1'b0;
        branch = 1'b0;
        jump = 1'b0;
        result_src = RES_ALU;
        alu_op = ALU_ADD;

        case (opcode)
            OP_R: begin
                reg_write = 1'b1;
                alu_op = arith_op;
            end
            OP_I: begin
                reg_write = 1'b1;
                alu_src_b = 1'b1;
                alu_op = arith_op;
            end
            OP_LOAD: begin
                reg_write = 1'b1;
                alu_src_b = 1'b1;
                mem_read = 1'b1;
                result_src = RES_MEM;
            end
            OP_STORE: begin
                alu_src_b = 1'b1;
                mem_write = 1'b1;
            end
            OP_BRANCH: begin
                branch = 1'b1;
                alu_op = ALU_SUB;
            end
            OP_LUI: begin
                reg_write = 1'b1;
                result_src = RES_IMM;
            end
            OP_AUIPC: begin
                reg_write = 1'b1;
                alu_src_a = 1'b1;
                alu_src_b = 1'b1;
            end
            OP_JAL: begin
                reg_write = 1'b1;
                jump = 1'b1;
                result_src = RES_PC4;
            end
            OP_JALR: begin
                reg_write = 1'b1;
                alu_src_b = 1'b1;
                jump = 1'b1;
                result_src = RES_PC4;
            end
            default: ;
        endcase
    end

endmodule

`default_nettype none
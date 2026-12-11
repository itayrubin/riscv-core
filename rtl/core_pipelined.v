// Five-stage pipelined RV32I core.
//
// All three hazard classes are handled:
//
//   FORWARDING  a value computed but not yet written back is routed straight
//               from MEM or WB into the ALU inputs.
//   STALL       a load's data does not exist until the end of MEM, so no
//               forwarding path can reach the instruction right behind it.
//               That one instruction is held in ID for a cycle; by the time it
//               reaches EX the load is in WB and forwarding takes over.
//   FLUSH       a branch or jump resolves in EX, by which point the two
//               instructions behind it are already in ID and IF. Both pipeline
//               registers are cleared to bubbles when a redirect happens.

`default_nettype none

module core_pipelined #(
    parameter PROGRAM    = "program.hex",
    parameter IMEM_WORDS = 256,
    parameter DMEM_WORDS = 256
) (
    input  wire        clk,
    input  wire        rst,
    // taps on the writeback stage: what actually retired, and when
    output wire        dbg_valid,
    output wire [31:0] dbg_pc,
    output wire [31:0] dbg_instr,
    output wire        dbg_reg_write,
    output wire [4:0]  dbg_rd,
    output wire [31:0] dbg_result
);

    localparam IMEM_AW = $clog2(IMEM_WORDS);
    localparam DMEM_AW = $clog2(DMEM_WORDS);
    localparam OP_JALR = 7'b1100111;

    // ---- hazard detection: load-use ----
    // A load in EX whose destination is read by the instruction in ID. The
    // check is conservative: it does not ask whether the ID instruction
    // actually uses rs1 or rs2, so it can stall a cycle it did not need to.
    // Stalling more than necessary is always safe; stalling less is not.
    wire [4:0] id_rs1, id_rs2;
    wire       ex_valid_w, ex_mem_read_w;
    wire [4:0] ex_rd_w;

    wire stall = ex_valid_w && ex_mem_read_w && (ex_rd_w != 5'd0) &&
                 ((ex_rd_w == id_rs1) || (ex_rd_w == id_rs2));

    // =====================================================================
    // IF — instruction fetch
    // =====================================================================
    reg  [31:0] pc;
    wire [31:0] if_pc_plus4 = pc + 32'd4;

    reg [31:0] imem [0:IMEM_WORDS-1];
    initial $readmemh(PROGRAM, imem);
    wire [31:0] if_instr = imem[pc[IMEM_AW+1:2]];

    `ifdef TRACE
    initial begin
        $dumpfile("dump.vcd");
        $dumpvars(0, core_pipelined);
    end
    `endif

    // resolved in EX, three stages too late — that is the control hazard
    wire        ex_redirect;
    wire [31:0] ex_redirect_pc;

    wire [31:0] pc_next = ex_redirect ? ex_redirect_pc : if_pc_plus4;

    always @(posedge clk) begin
        if (rst)         pc <= 32'd0;
        else if (!stall) pc <= pc_next;
    end

    // ---------------- IF/ID ----------------
    reg        id_valid;
    reg [31:0] id_pc, id_instr;

    always @(posedge clk) begin
        if (rst || ex_redirect) begin
            // a redirect means the instruction fetched behind the branch is on
            // the wrong path: replace it with a bubble
            id_valid <= 1'b0;
            id_pc    <= 32'd0;
            id_instr <= 32'd0;
        end else if (stall) begin
            // hold: the instruction in ID is not allowed to move on yet
            id_valid <= id_valid;
            id_pc    <= id_pc;
            id_instr <= id_instr;
        end else begin
            id_valid <= 1'b1;
            id_pc    <= pc;
            id_instr <= if_instr;
        end
    end

    // =====================================================================
    // ID — decode, control, register read
    // =====================================================================
    wire [6:0]  id_opcode, id_funct7;
    wire [4:0]  id_rd;
    wire [2:0]  id_funct3;
    wire [31:0] id_imm;

    decoder u_decoder (
        .instr(id_instr), .opcode(id_opcode), .rd(id_rd), .funct3(id_funct3),
        .rs1(id_rs1), .rs2(id_rs2), .funct7(id_funct7), .imm(id_imm)
    );

    wire       id_reg_write, id_alu_src_a, id_alu_src_b;
    wire       id_mem_read, id_mem_write, id_branch, id_jump;
    wire [1:0] id_result_src;
    wire [3:0] id_alu_op;

    control u_control (
        .opcode(id_opcode), .funct3(id_funct3), .funct7_5(id_funct7[5]),
        .reg_write(id_reg_write), .alu_src_a(id_alu_src_a), .alu_src_b(id_alu_src_b),
        .mem_read(id_mem_read), .mem_write(id_mem_write),
        .branch(id_branch), .jump(id_jump),
        .result_src(id_result_src), .alu_op(id_alu_op)
    );

    // written from WB, read here: a write and a read in the same cycle returns
    // the OLD value, which is one more hazard to handle later
    wire        wb_valid, wb_reg_write;
    wire [4:0]  wb_rd;
    wire [31:0] wb_result;

    wire [31:0] id_rdata1, id_rdata2;

    regfile #(.WRITE_FIRST(1)) u_regfile (
        .clk(clk), .we(wb_reg_write && wb_valid),
        .rs1(id_rs1), .rs2(id_rs2), .rd(wb_rd), .wdata(wb_result),
        .rdata1(id_rdata1), .rdata2(id_rdata2)
    );

    // ---------------- ID/EX ----------------
    reg        ex_valid, ex_reg_write, ex_alu_src_a, ex_alu_src_b;
    reg        ex_mem_read, ex_mem_write, ex_branch, ex_jump;
    reg [1:0]  ex_result_src;
    reg [3:0]  ex_alu_op;
    reg [2:0]  ex_funct3;
    reg [4:0]  ex_rd, ex_rs1, ex_rs2;
    reg [6:0]  ex_opcode;
    reg [31:0] ex_pc, ex_instr, ex_imm, ex_rdata1, ex_rdata2;

    always @(posedge clk) begin
        if (rst || ex_redirect || stall) begin
            // bubble: a flushed or stalled slot must do nothing downstream
            ex_valid      <= 1'b0;
            ex_reg_write  <= 1'b0;
            ex_mem_write  <= 1'b0;
            ex_branch     <= 1'b0;
            ex_jump       <= 1'b0;
            ex_mem_read   <= 1'b0;
            ex_alu_src_a  <= 1'b0;
            ex_alu_src_b  <= 1'b0;
            ex_result_src <= 2'd0;
            ex_alu_op     <= 4'd0;
            ex_funct3     <= 3'd0;
            ex_rd         <= 5'd0;
            ex_rs1        <= 5'd0;
            ex_rs2        <= 5'd0;
            ex_opcode     <= 7'd0;
            ex_pc         <= 32'd0;
            ex_instr      <= 32'd0;
            ex_imm        <= 32'd0;
            ex_rdata1     <= 32'd0;
            ex_rdata2     <= 32'd0;
        end else begin
            ex_valid      <= id_valid;
            ex_reg_write  <= id_reg_write;
            ex_alu_src_a  <= id_alu_src_a;
            ex_alu_src_b  <= id_alu_src_b;
            ex_mem_read   <= id_mem_read;
            ex_mem_write  <= id_mem_write;
            ex_branch     <= id_branch;
            ex_jump       <= id_jump;
            ex_result_src <= id_result_src;
            ex_alu_op     <= id_alu_op;
            ex_funct3     <= id_funct3;
            ex_rd         <= id_rd;
            ex_rs1        <= id_rs1;
            ex_rs2        <= id_rs2;
            ex_opcode     <= id_opcode;
            ex_pc         <= id_pc;
            ex_instr      <= id_instr;
            ex_imm        <= id_imm;
            ex_rdata1     <= id_rdata1;
            ex_rdata2     <= id_rdata2;
        end
    end

    assign ex_valid_w    = ex_valid;
    assign ex_mem_read_w = ex_mem_read;
    assign ex_rd_w       = ex_rd;

    // =====================================================================
    // EX — ALU, branch decision, redirect target
    // =====================================================================
    // ---- forwarding unit ----
    // 00 = the register file is fine, 01 = take it from MEM, 10 = take it from WB.
    // MEM wins over WB: it holds the more recent instruction.
    reg [1:0] forward_a, forward_b;

    always @(*) begin
        forward_a = 2'b00;
        if (mem_valid && mem_reg_write && mem_rd != 5'd0 && mem_rd == ex_rs1)
            forward_a = 2'b01;
        else if (wb_valid && wb_reg_write && wb_rd != 5'd0 && wb_rd == ex_rs1)
            forward_a = 2'b10;
    end

    always @(*) begin
        forward_b = 2'b00;
        if (mem_valid && mem_reg_write && mem_rd != 5'd0 && mem_rd == ex_rs2)
            forward_b = 2'b01;
        else if (wb_valid && wb_reg_write && wb_rd != 5'd0 && wb_rd == ex_rs2)
            forward_b = 2'b10;
    end

    // What the MEM stage would eventually write back. A load is the one case
    // this cannot answer — the data arrives at the end of MEM — so loads are
    // left to the stall logic instead.
    reg [31:0] mem_fwd_value;
    always @(*) begin
        case (mem_result_src)
            2'd0:    mem_fwd_value = mem_alu_result;
            2'd2:    mem_fwd_value = mem_pc_plus4;
            2'd3:    mem_fwd_value = mem_imm;
            default: mem_fwd_value = mem_alu_result;
        endcase
    end

    wire [31:0] ex_fwd_a = (forward_a == 2'b01) ? mem_fwd_value
                         : (forward_a == 2'b10) ? wb_result
                         : ex_rdata1;

    wire [31:0] ex_fwd_b = (forward_b == 2'b01) ? mem_fwd_value
                         : (forward_b == 2'b10) ? wb_result
                         : ex_rdata2;

    wire [31:0] ex_alu_a = ex_alu_src_a ? ex_pc  : ex_fwd_a;
    wire [31:0] ex_alu_b = ex_alu_src_b ? ex_imm : ex_fwd_b;
    wire [31:0] ex_alu_result;

    alu u_alu (.a(ex_alu_a), .b(ex_alu_b), .op(ex_alu_op), .result(ex_alu_result));

    reg ex_branch_taken;
    always @(*) begin
        case (ex_funct3)
            3'b000:  ex_branch_taken = (ex_fwd_a == ex_fwd_b);
            3'b001:  ex_branch_taken = (ex_fwd_a != ex_fwd_b);
            3'b100:  ex_branch_taken = ($signed(ex_fwd_a) <  $signed(ex_fwd_b));
            3'b101:  ex_branch_taken = ($signed(ex_fwd_a) >= $signed(ex_fwd_b));
            3'b110:  ex_branch_taken = (ex_fwd_a <  ex_fwd_b);
            3'b111:  ex_branch_taken = (ex_fwd_a >= ex_fwd_b);
            default: ex_branch_taken = 1'b0;
        endcase
    end

    assign ex_redirect = ex_valid &&
                         ((ex_jump) || (ex_branch && ex_branch_taken));

    assign ex_redirect_pc = (ex_jump && ex_opcode == OP_JALR)
                          ? ((ex_fwd_a + ex_imm) & ~32'd1)
                          : (ex_pc + ex_imm);

    wire [31:0] ex_pc_plus4 = ex_pc + 32'd4;

    // ---------------- EX/MEM ----------------
    reg        mem_valid, mem_reg_write, mem_mem_read, mem_mem_write;
    reg [1:0]  mem_result_src;
    reg [4:0]  mem_rd;
    reg [31:0] mem_pc, mem_instr, mem_alu_result, mem_store_data, mem_imm, mem_pc_plus4;

    always @(posedge clk) begin
        if (rst) begin
            mem_valid      <= 1'b0;
            mem_reg_write  <= 1'b0;
            mem_mem_read   <= 1'b0;
            mem_mem_write  <= 1'b0;
            mem_result_src <= 2'd0;
            mem_rd         <= 5'd0;
            mem_pc         <= 32'd0;
            mem_instr      <= 32'd0;
            mem_alu_result <= 32'd0;
            mem_store_data <= 32'd0;
            mem_imm        <= 32'd0;
            mem_pc_plus4   <= 32'd0;
        end else begin
            mem_valid      <= ex_valid;
            mem_reg_write  <= ex_reg_write;
            mem_mem_read   <= ex_mem_read;
            mem_mem_write  <= ex_mem_write;
            mem_result_src <= ex_result_src;
            mem_rd         <= ex_rd;
            mem_pc         <= ex_pc;
            mem_instr      <= ex_instr;
            mem_alu_result <= ex_alu_result;
            mem_store_data <= ex_fwd_b;
            mem_imm        <= ex_imm;
            mem_pc_plus4   <= ex_pc_plus4;
        end
    end

    // =====================================================================
    // MEM — data memory
    // =====================================================================
    reg  [31:0] dmem [0:DMEM_WORDS-1];
    wire [DMEM_AW-1:0] mem_addr = mem_alu_result[DMEM_AW+1:2];
    wire [31:0] mem_rdata = mem_mem_read ? dmem[mem_addr] : 32'd0;

    always @(posedge clk) begin
        if (mem_mem_write && mem_valid)
            dmem[mem_addr] <= mem_store_data;
    end

    // ---------------- MEM/WB ----------------
    reg        wb_valid_r, wb_reg_write_r;
    reg [1:0]  wb_result_src;
    reg [4:0]  wb_rd_r;
    reg [31:0] wb_pc, wb_instr, wb_alu_result, wb_mem_rdata, wb_imm, wb_pc_plus4;

    always @(posedge clk) begin
        if (rst) begin
            wb_valid_r     <= 1'b0;
            wb_reg_write_r <= 1'b0;
            wb_result_src  <= 2'd0;
            wb_rd_r        <= 5'd0;
            wb_pc          <= 32'd0;
            wb_instr       <= 32'd0;
            wb_alu_result  <= 32'd0;
            wb_mem_rdata   <= 32'd0;
            wb_imm         <= 32'd0;
            wb_pc_plus4    <= 32'd0;
        end else begin
            wb_valid_r     <= mem_valid;
            wb_reg_write_r <= mem_reg_write;
            wb_result_src  <= mem_result_src;
            wb_rd_r        <= mem_rd;
            wb_pc          <= mem_pc;
            wb_instr       <= mem_instr;
            wb_alu_result  <= mem_alu_result;
            wb_mem_rdata   <= mem_rdata;
            wb_imm         <= mem_imm;
            wb_pc_plus4    <= mem_pc_plus4;
        end
    end

    // =====================================================================
    // WB — pick the value and write it back
    // =====================================================================
    reg [31:0] wb_result_r;
    always @(*) begin
        case (wb_result_src)
            2'd0:    wb_result_r = wb_alu_result;
            2'd1:    wb_result_r = wb_mem_rdata;
            2'd2:    wb_result_r = wb_pc_plus4;
            2'd3:    wb_result_r = wb_imm;
            default: wb_result_r = wb_alu_result;
        endcase
    end

    assign wb_valid     = wb_valid_r;
    assign wb_reg_write = wb_reg_write_r && (wb_rd_r != 5'd0);
    assign wb_rd        = wb_rd_r;
    assign wb_result    = wb_result_r;

    // =====================================================================
    // verification taps
    // =====================================================================
    assign dbg_valid     = wb_valid_r;
    assign dbg_pc        = wb_pc;
    assign dbg_instr     = wb_instr;
    assign dbg_reg_write = wb_reg_write;
    assign dbg_rd        = wb_rd_r;
    assign dbg_result    = wb_result_r;

endmodule

`default_nettype wire
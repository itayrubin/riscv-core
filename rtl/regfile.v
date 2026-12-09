`default_nettype none

module regfile #(
    // WRITE_FIRST = 0 : a read in the same cycle as a write returns the OLD
    //                   value. Correct for the single-cycle core, where the
    //                   read feeds the ALU that produces the write — forwarding
    //                   there would be a combinational loop.
    // WRITE_FIRST = 1 : a read sees the value being written this cycle. The
    //                   pipelined core needs this, because an instruction in ID
    //                   can be reading a register that another is writing in WB,
    //                   and no EX-stage forwarding path reaches that far back.
    parameter WRITE_FIRST = 0
) (
    input  wire        clk,
    input  wire        we,
    input  wire [4:0]  rs1,
    input  wire [4:0]  rs2,
    input  wire [4:0]  rd,
    input  wire [31:0] wdata,
    output wire [31:0] rdata1,
    output wire [31:0] rdata2
);

    reg [31:0] regs [0:31];

    wire bypass1 = (WRITE_FIRST != 0) && we && (rd != 5'd0) && (rd == rs1);
    wire bypass2 = (WRITE_FIRST != 0) && we && (rd != 5'd0) && (rd == rs2);

    // x0 is hardwired to zero: reads return 0, writes are discarded
    assign rdata1 = (rs1 == 5'd0) ? 32'd0 : (bypass1 ? wdata : regs[rs1]);
    assign rdata2 = (rs2 == 5'd0) ? 32'd0 : (bypass2 ? wdata : regs[rs2]);

    always @(posedge clk) begin
        if (we && rd != 5'd0)
            regs[rd] <= wdata;
    end

endmodule

`default_nettype wire
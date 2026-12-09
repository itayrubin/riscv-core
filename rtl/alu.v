`default_nettype none

module alu (
	input wire [31:0] a,
	input wire [31:0] b,
	input wire [3:0] op,
	output reg [31:0] result
);
	localparam OP_ADD = 4'b000;
	localparam OP_SUB = 4'b0001;
	localparam OP_AND = 4'b0010;
	localparam OP_OR = 4'b0011;
	localparam OP_XOR = 4'b0100;
	localparam OP_SLL = 4'b0101;
	localparam OP_SRL = 4'b0110;
	localparam OP_SLT = 4'b0111;
	localparam OP_SLTU = 4'b1000;
	localparam OP_SRA = 4'b1001;

	always @(*) begin
		case (op)
			OP_ADD: result = a + b;
			OP_SUB: result = a - b;
			OP_AND: result = a & b;
			OP_OR: result = a | b;
			OP_XOR: result = a ^ b;
			OP_SLL: result = a << b[4:0];
			OP_SRL: result = a >> b[4:0];
			OP_SRA: result = $signed(a) >>> b[4:0];
			OP_SLT: result = ($signed(a) < $signed(b)) ? 32'd1 : 32'd0;
			OP_SLTU: result = (a < b) ? 32'd1 : 32'd0;
			default: result = 32'd0;			
		endcase
	end
endmodule

`default_nettype wire
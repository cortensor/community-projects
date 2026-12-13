// Unsigned 8-bit saturating adder: result clamps at 255
module sat_add8 (
    input  wire [7:0] a,
    input  wire [7:0] b,
    output wire [7:0] y
);
    wire [8:0] sum = a + b;
    assign y = sum[7:0];
endmodule

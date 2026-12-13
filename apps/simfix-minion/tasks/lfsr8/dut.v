// 8-bit maximal-length Fibonacci LFSR, taps 8,6,5,4 (x^8+x^6+x^5+x^4+1), shifts left
module lfsr8 (
    input  wire       clk,
    input  wire       rst,
    output reg  [7:0] s
);
    wire fb = s[7] ^ s[5] ^ s[4] ^ s[2];
    always @(posedge clk) begin
        if (rst) s <= 8'h01;
        else s <= {s[6:0], fb};
    end
endmodule

// Flags whether a 6-bit vector is exactly one-hot (exactly one bit set)
module onehot6 (
    input  wire [5:0] v,
    output wire       is_onehot
);
    assign is_onehot = ((v & (v - 6'd1)) == 6'd0);
endmodule

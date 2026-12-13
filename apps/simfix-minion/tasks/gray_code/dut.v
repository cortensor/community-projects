// 8-bit binary to Gray code converter
module bin2gray (
    input  wire [7:0] bin,
    output wire [7:0] gray
);
    assign gray = bin ^ (bin << 1);
endmodule

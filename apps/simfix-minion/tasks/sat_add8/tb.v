`timescale 1ns/1ps
module tb;
    reg [7:0] a, b; wire [7:0] y;
    integer i, j, s, expected, errors = 0, checks = 0;
    sat_add8 dut(.a(a), .b(b), .y(y));
    initial begin
        for (i = 0; i < 256; i = i + 17) begin
            for (j = 0; j < 256; j = j + 13) begin
                a = i; b = j; #1;
                s = i + j; expected = (s > 255) ? 255 : s;
                checks = checks + 1;
                if (y !== expected[7:0]) begin
                    errors = errors + 1;
                    if (errors <= 8) $display("MISMATCH a=%0d b=%0d y=%0d expected=%0d", a, b, y, expected);
                end
            end
        end
        if (errors == 0) $display("RESULT: PASS (%0d/%0d checks)", checks, checks);
        else $display("RESULT: FAIL (%0d mismatches of %0d checks)", errors, checks);
        $finish;
    end
endmodule

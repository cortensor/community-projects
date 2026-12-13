`timescale 1ns/1ps
module tb;
    reg [7:0] bin; wire [7:0] gray;
    reg [7:0] expected;
    integer i, errors = 0, checks = 0;
    bin2gray dut(.bin(bin), .gray(gray));
    initial begin
        for (i = 0; i < 256; i = i + 1) begin
            bin = i[7:0]; #1;
            expected = bin ^ (bin >> 1);
            checks = checks + 1;
            if (gray !== expected) begin
                errors = errors + 1;
                if (errors <= 8) $display("MISMATCH bin=%b gray=%b expected=%b", bin, gray, expected);
            end
        end
        if (errors == 0) $display("RESULT: PASS (%0d/%0d checks)", checks, checks);
        else $display("RESULT: FAIL (%0d mismatches of %0d checks)", errors, checks);
        $finish;
    end
endmodule

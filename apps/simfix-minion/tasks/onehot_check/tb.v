`timescale 1ns/1ps
module tb;
    reg [5:0] v; wire is_onehot;
    integer i, k, ones, errors = 0, checks = 0;
    onehot6 dut(.v(v), .is_onehot(is_onehot));
    initial begin
        for (i = 0; i < 64; i = i + 1) begin
            v = i[5:0]; #1;
            ones = 0; for (k = 0; k < 6; k = k + 1) ones = ones + v[k];
            checks = checks + 1;
            if (is_onehot !== (ones == 1)) begin
                errors = errors + 1;
                if (errors <= 8) $display("MISMATCH v=%b is_onehot=%0b expected=%0b", v, is_onehot, (ones == 1));
            end
        end
        if (errors == 0) $display("RESULT: PASS (%0d/%0d checks)", checks, checks);
        else $display("RESULT: FAIL (%0d mismatches of %0d checks)", errors, checks);
        $finish;
    end
endmodule

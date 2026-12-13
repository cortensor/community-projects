`timescale 1ns/1ps
module tb;
    reg clk = 0, rst = 1, en = 0; wire [3:0] q; wire carry;
    integer cyc, model, errors = 0, checks = 0;
    bcd_digit dut(.clk(clk), .rst(rst), .en(en), .q(q), .carry(carry));
    always #5 clk = ~clk;
    initial begin
        model = 0;
        @(negedge clk); rst = 0; en = 1;
        for (cyc = 0; cyc < 40; cyc = cyc + 1) begin
            en = (cyc % 7 != 3);
            @(posedge clk); #1;
            if (en) model = (model == 9) ? 0 : model + 1;
            checks = checks + 1;
            if (q !== model[3:0]) begin
                errors = errors + 1;
                if (errors <= 8) $display("MISMATCH cycle=%0d q=%0d expected=%0d", cyc, q, model);
            end
            @(negedge clk);
        end
        if (errors == 0) $display("RESULT: PASS (%0d/%0d checks)", checks, checks);
        else $display("RESULT: FAIL (%0d mismatches of %0d checks)", errors, checks);
        $finish;
    end
endmodule

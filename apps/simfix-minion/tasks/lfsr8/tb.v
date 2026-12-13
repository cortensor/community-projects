`timescale 1ns/1ps
module tb;
    reg clk = 0, rst = 1; wire [7:0] s;
    reg [7:0] model;
    integer cyc, errors = 0, checks = 0;
    lfsr8 dut(.clk(clk), .rst(rst), .s(s));
    always #5 clk = ~clk;
    initial begin
        model = 8'h01;
        @(posedge clk); #1; rst = 0;
        for (cyc = 0; cyc < 300; cyc = cyc + 1) begin
            @(posedge clk); #1;
            model = {model[6:0], model[7] ^ model[5] ^ model[4] ^ model[3]};
            checks = checks + 1;
            if (s !== model) begin
                errors = errors + 1;
                if (errors <= 8) $display("MISMATCH cycle=%0d s=%h expected=%h", cyc, s, model);
            end
        end
        if (errors == 0) $display("RESULT: PASS (%0d/%0d checks)", checks, checks);
        else $display("RESULT: FAIL (%0d mismatches of %0d checks)", errors, checks);
        $finish;
    end
endmodule

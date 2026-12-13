`timescale 1ns/1ps
module tb;
    reg [7:0] req; wire [2:0] idx; wire valid;
    integer i, k, exp_idx, exp_valid, errors = 0, checks = 0;
    prio_enc8 dut(.req(req), .idx(idx), .valid(valid));
    initial begin
        for (i = 0; i < 256; i = i + 1) begin
            req = i[7:0]; #1;
            exp_idx = 0; exp_valid = 0;
            for (k = 0; k < 8; k = k + 1) if (req[k]) begin exp_idx = k; exp_valid = 1; end
            checks = checks + 1;
            if (valid !== exp_valid[0] || (exp_valid && idx !== exp_idx[2:0])) begin
                errors = errors + 1;
                if (errors <= 8) $display("MISMATCH req=%b idx=%0d valid=%0b expected idx=%0d valid=%0b", req, idx, valid, exp_idx, exp_valid);
            end
        end
        if (errors == 0) $display("RESULT: PASS (%0d/%0d checks)", checks, checks);
        else $display("RESULT: FAIL (%0d mismatches of %0d checks)", errors, checks);
        $finish;
    end
endmodule

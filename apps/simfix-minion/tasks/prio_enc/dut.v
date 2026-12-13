// 8-input priority encoder: the HIGHEST set bit wins, valid=0 when req==0
module prio_enc8 (
    input  wire [7:0] req,
    output reg  [2:0] idx,
    output reg        valid
);
    integer k;
    always @(*) begin
        idx = 3'd0;
        valid = 1'b0;
        for (k = 7; k >= 0; k = k - 1) begin
            if (req[k]) begin
                idx = k[2:0];
                valid = 1'b1;
            end
        end
    end
endmodule

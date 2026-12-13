// One BCD digit counter: counts 0..9 then wraps to 0, carry pulses on 9->0
module bcd_digit (
    input  wire       clk,
    input  wire       rst,
    input  wire       en,
    output reg  [3:0] q,
    output wire       carry
);
    assign carry = en && (q == 4'd9);
    always @(posedge clk) begin
        if (rst) q <= 4'd0;
        else if (en) begin
            if (q == 4'd15) q <= 4'd0;
            else q <= q + 4'd1;
        end
    end
endmodule

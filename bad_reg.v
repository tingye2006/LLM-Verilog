module bad_reg (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       en,
    input  wire [7:0] d,
    output reg  [7:0] q,
    output reg        flag
);

always @(posedge clk or negedge rst_n or en) begin
    if (!rst_n)
        q = 8'b0;
    else if (en)
        q = d;
end

always @(*) begin
    if (q[7])
        flag = 1'b1;
end

endmodule

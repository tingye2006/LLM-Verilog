// Expected LLM risk: out_data changes while out_valid is high and out_ready is low.
module ready_valid_backpressure_bug (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       in_valid,
    input  wire [7:0] in_data,
    output reg        in_ready,
    output reg        out_valid,
    output reg  [7:0] out_data,
    input  wire       out_ready
);

reg [7:0] buffer_data;
reg       buffer_full;

always @(*) begin
    in_ready = !buffer_full || out_ready;
end

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        buffer_data <= 8'd0;
        buffer_full <= 1'b0;
        out_valid   <= 1'b0;
        out_data    <= 8'd0;
    end else begin
        if (in_valid && in_ready) begin
            buffer_data <= in_data;
            buffer_full <= 1'b1;
        end

        if (buffer_full) begin
            out_valid <= 1'b1;
            out_data  <= buffer_data;
        end

        if (out_valid && out_ready) begin
            buffer_full <= 1'b0;
            out_valid   <= 1'b0;
        end

        if (in_valid) begin
            out_data <= in_data;
        end
    end
end

endmodule

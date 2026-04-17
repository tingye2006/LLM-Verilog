// Expected: clean reference RTL, useful for false-positive checks.
module clean_sync_counter (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       enable,
    input  wire       clear,
    input  wire [7:0] limit,
    output reg  [7:0] count,
    output reg        done,
    output reg        wrapped,
    output reg        enable_seen
);

wire at_limit;
wire should_wrap;

assign at_limit = (count == limit);
assign should_wrap = enable && at_limit;

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        count       <= 8'd0;
        done        <= 1'b0;
        wrapped     <= 1'b0;
        enable_seen <= 1'b0;
    end else if (clear) begin
        count       <= 8'd0;
        done        <= 1'b0;
        wrapped     <= 1'b0;
        enable_seen <= 1'b0;
    end else if (enable) begin
        enable_seen <= 1'b1;

        if (should_wrap) begin
            count   <= 8'd0;
            done    <= 1'b1;
            wrapped <= 1'b1;
        end else begin
            count   <= count + 8'd1;
            done    <= 1'b0;
            wrapped <= 1'b0;
        end
    end else begin
        count       <= count;
        done        <= 1'b0;
        wrapped     <= 1'b0;
        enable_seen <= enable_seen;
    end
end

endmodule

// Expected LLM risk: data_pipe is not reset while valid_pipe is reset.
module partial_reset_pipeline (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       in_valid,
    input  wire [7:0] in_data,
    output reg        out_valid,
    output reg  [7:0] out_data
);

reg        valid_pipe;
reg [7:0]  data_pipe;
reg [1:0]  age;
reg        replay_valid;
reg [7:0]  replay_data;
reg        dropped_sample;

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        valid_pipe     <= 1'b0;
        out_valid      <= 1'b0;
        out_data       <= 8'd0;
        age            <= 2'd0;
        replay_valid   <= 1'b0;
        dropped_sample <= 1'b0;
    end else begin
        valid_pipe <= in_valid;
        out_valid  <= valid_pipe;
        age        <= age + 2'd1;

        if (in_valid) begin
            data_pipe <= in_data;
            replay_data <= in_data;
            replay_valid <= 1'b1;
        end

        if (valid_pipe) begin
            out_data <= data_pipe;
        end else if (replay_valid) begin
            out_data <= replay_data;
        end

        if (out_valid && !valid_pipe) begin
            replay_valid <= 1'b0;
        end

        if (in_valid && valid_pipe) begin
            dropped_sample <= 1'b1;
        end
    end
end

endmodule

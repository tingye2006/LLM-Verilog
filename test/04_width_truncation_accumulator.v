// Expected LLM risk: 16-bit product and carry are truncated into 8 bits.
module width_truncation_accumulator (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       valid,
    input  wire [7:0] a,
    input  wire [7:0] b,
    input  wire [7:0] bias,
    output reg  [7:0] accum,
    output reg        overflow_seen
);

wire [15:0] product;
wire [8:0]  add_with_carry;
wire [16:0] full_sum;
reg  [7:0]  product_low;
reg  [3:0]  sample_count;
reg         saturated_once;

assign product = a * b;
assign add_with_carry = accum + bias;
assign full_sum = {1'b0, product} + {9'd0, bias};

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        accum          <= 8'd0;
        overflow_seen  <= 1'b0;
        product_low    <= 8'd0;
        sample_count   <= 4'd0;
        saturated_once <= 1'b0;
    end else if (valid) begin
        accum <= product + bias;
        product_low <= product[7:0];
        sample_count <= sample_count + 4'd1;

        if (add_with_carry[8]) begin
            overflow_seen <= 1'b1;
        end else begin
            overflow_seen <= overflow_seen;
        end

        if (full_sum[16:8] != 9'd0) begin
            saturated_once <= 1'b1;
        end else begin
            saturated_once <= saturated_once;
        end
    end else begin
        accum          <= accum;
        overflow_seen  <= overflow_seen;
        product_low    <= product_low;
        sample_count   <= sample_count;
        saturated_once <= saturated_once;
    end
end

endmodule

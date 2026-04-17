// Expected LLM risk: illegal FSM states keep themselves instead of recovering.
module fsm_no_illegal_recovery (
    input  wire clk,
    input  wire rst_n,
    input  wire start,
    input  wire done_i,
    input  wire error_i,
    output reg  busy,
    output reg  error_o
);

localparam ST_IDLE  = 2'b00;
localparam ST_BUSY  = 2'b01;
localparam ST_DONE  = 2'b10;

reg [1:0] state;
reg [1:0] next_state;

always @(*) begin
    next_state = state;
    busy       = 1'b0;
    error_o    = 1'b0;

    case (state)
        ST_IDLE: begin
            if (start) begin
                next_state = ST_BUSY;
            end
        end
        ST_BUSY: begin
            busy = 1'b1;
            if (error_i) begin
                error_o = 1'b1;
                next_state = ST_IDLE;
            end else if (done_i) begin
                next_state = ST_DONE;
            end
        end
        ST_DONE: begin
            if (!start) begin
                next_state = ST_IDLE;
            end
        end
    endcase
end

always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        state <= ST_IDLE;
    end else begin
        state <= next_state;
    end
end

endmodule

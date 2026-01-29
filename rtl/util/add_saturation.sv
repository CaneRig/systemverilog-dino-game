module add_saturation #(
    parameter WIDTH = 1,
    parameter MIN_VALUE = 0,
    parameter MAX_VALUE = 100
) (
    input [WIDTH-1:0] i_a,
    input [WIDTH-1:0] i_b,
    output logic [WIDTH-1:0] o_sum
);

    // Intermediate sum
    wire [WIDTH:0] full_sum;
    assign full_sum = i_a + i_b;

    // Clamp logic 
    always_comb begin
        if (full_sum < MIN_VALUE) begin
            o_sum = MIN_VALUE[WIDTH-1:0];
        end else if (full_sum > MAX_VALUE) begin
            o_sum = MAX_VALUE[WIDTH-1:0];
        end else begin
            o_sum = full_sum[WIDTH-1:0];
        end
    end

endmodule
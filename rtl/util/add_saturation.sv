// Unsigned add with clamping to [MIN_VALUE, MAX_VALUE].
module add_saturation #(
    parameter WIDTH = 1,
    parameter MIN_VALUE = 0,
    parameter MAX_VALUE = 100
) (
    input [WIDTH-1:0] i_a,
    input [WIDTH-1:0] i_b,
    output logic [WIDTH-1:0] o_sum
);

    localparam int unsigned REPRESENTABLE = (1 << WIDTH) - 1;

    // Limits clamped into the representable range.
    localparam int unsigned EFF_MAX = (MAX_VALUE > REPRESENTABLE)
                                    ? REPRESENTABLE : MAX_VALUE;
    localparam int unsigned EFF_MIN = (MIN_VALUE > REPRESENTABLE)
                                    ? REPRESENTABLE : MIN_VALUE;

    localparam logic [WIDTH:0] MAX_W = (WIDTH+1)'(EFF_MAX);
    localparam logic [WIDTH:0] MIN_W = (WIDTH+1)'(EFF_MIN);

    initial begin
        if (WIDTH < 1)
            $error("add_saturation: WIDTH=%0d must be >= 1", WIDTH);
        if (MIN_VALUE < 0 || MAX_VALUE < 0)
            $error("add_saturation: MIN_VALUE=%0d / MAX_VALUE=%0d must be non-negative",
                   MIN_VALUE, MAX_VALUE);
        if (MIN_VALUE > MAX_VALUE)
            $error("add_saturation: MIN_VALUE=%0d exceeds MAX_VALUE=%0d",
                   MIN_VALUE, MAX_VALUE);
        // Out-of-range limits are clamped rather than truncated; warn so the
        // parameterisation still gets noticed.
        if (MAX_VALUE > REPRESENTABLE)
            $warning("add_saturation: MAX_VALUE=%0d does not fit in WIDTH=%0d bits, clamped to %0d",
                     MAX_VALUE, WIDTH, REPRESENTABLE);
        if (MIN_VALUE > REPRESENTABLE)
            $warning("add_saturation: MIN_VALUE=%0d does not fit in WIDTH=%0d bits, clamped to %0d",
                     MIN_VALUE, WIDTH, REPRESENTABLE);
    end

    // Intermediate sum -- WIDTH+1 bits, so the addition itself cannot wrap.
    wire [WIDTH:0] full_sum;
    assign full_sum = {1'b0, i_a} + {1'b0, i_b};

    // Clamp logic
    always_comb begin
        if (full_sum < MIN_W)
            o_sum = MIN_W[WIDTH-1:0];
        else if (full_sum > MAX_W)
            o_sum = MAX_W[WIDTH-1:0];
        else
            o_sum = full_sum[WIDTH-1:0];
    end

endmodule
// =============================================================================
// Unsigned addition with saturation to `[MIN_VALUE, MAX_VALUE]`.
//
// - `i_a`, `i_b`: unsigned addends of `WIDTH` bits.
// - `o_sum`: saturated unsigned sum of `WIDTH` bits.
// - `WIDTH`: operand/result width.
// - `MIN_VALUE`, `MAX_VALUE`: saturation bounds.
//
// The sum is computed in `WIDTH+1` bits so the addition itself cannot wrap.
// `o_sum` is clamped to `MIN_VALUE` or `MAX_VALUE` when outside the range.
//
// Corner cases:
// - `WIDTH < 1`, negative bounds, or `MIN_VALUE > MAX_VALUE` raise `$error`.
// - Bounds above the representable `WIDTH`-bit maximum are clamped with `$warning`.
// =============================================================================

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

    localparam logic [WIDTH:0] MAX_WIDTH = (WIDTH+1)'(EFF_MAX);
    localparam logic [WIDTH:0] MIN_WIDTH = (WIDTH+1)'(EFF_MIN);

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
        if (full_sum < MIN_WIDTH)
            o_sum = MIN_WIDTH[WIDTH-1:0];
        else if (full_sum > MAX_WIDTH)
            o_sum = MAX_WIDTH[WIDTH-1:0];
        else
            o_sum = full_sum[WIDTH-1:0];
    end

endmodule
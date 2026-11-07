// =============================================================================
// 32-bit linear congruential generator: `next = (curr * MULT + INCR) mod 2**32`.
//
// - `i_next`: advance the generator by one step when high.
// - `o_value`: current 32-bit generator value.
// - `MULT`, `INCR`: LCG multiplier and increment.
// - `INIT`: initial seed loaded on reset.
//
// Corner cases:
// - Arithmetic wraps modulo `2**32` by construction.
// - `INIT`, `MULT`, and `INCR` are cast to 32 bits.
// =============================================================================

module lcg_rand #(
    // Numerical Recipes ranqd1, Chapter 7.1, §An Even Quicker Generator, Eq. 7.1.6 parameters from Knuth and H. W. Lewis
    parameter int MULT = 1664525,
              int INCR = 1013904223,
              int INIT = 1 // generator start o_value
) (
    input i_clk,
    input i_rst,
    input i_next,
    output[31: 0] o_value
);
    logic[31: 0] seed = 32'(INIT);
    logic[31: 0] i_next_seed;

    assign i_next_seed = seed * 32'(MULT) + 32'(INCR);
    assign o_value     = seed;

    always_ff @(posedge i_clk) begin
        if(i_rst)
            seed <= 32'(INIT);
        else if(i_next)
            seed <= i_next_seed;
    end

endmodule
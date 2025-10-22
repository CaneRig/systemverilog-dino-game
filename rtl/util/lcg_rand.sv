// 32bit Linear congruential generator of random numbers
// next = ( curr * MULT + ICR ) mod 2**32
module lcg_rand #(
    // Numerical Recipes ranqd1, Chapter 7.1, §An Even Quicker Generator, Eq. 7.1.6 parameters from Knuth and H. W. Lewis
    parameter   MULT = 1664525,
                INCR = 1013904223,
                INIT = 1 // generator start value
) (
    input clk,
    input rst, 
    input next, 
    output[31: 0] value
);
    logic[31: 0] seed = INIT;
    logic[31: 0] next_seed;

    assign next_seed = seed * 32'(MULT) + 32'(INCR);

    always_ff @( posedge clk ) begin
        if(rst) 
            seed <= 32'(INIT);
        else
            seed <= next_seed;
    end
    
endmodule
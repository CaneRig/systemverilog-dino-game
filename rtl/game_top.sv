import dino_pkg::*;

// =============================================================================
// An topmodule for the Altera De Max10 Lite board
// =============================================================================

module topmodule(
    input i_clk,
    input i_rst,

    // Keyboard
    input i_ps2_clk,
    input i_ps2_data,

    // Video out
    output[COLOR_DEPTH-1: 0] o_vga_r,
    output[COLOR_DEPTH-1: 0] o_vga_g,
    output[COLOR_DEPTH-1: 0] o_vga_b,
    output                   o_vga_hs,
    output                   o_vga_vs,
	 
    // Audio out
    output o_au_sample
);

    localparam COLOR_DEPTH = 4;

    // ----------------------------------------------------------------- //
    // Setup clock divider
    // The initial clock of the DE10MaxLite is 50MHz, while game requires `CLOCK_HS`=25.125MHz
    // ----------------------------------------------------------------- //

    logic pll_clk;
	 
    pll u_pll(
        .inclk0 (  i_clk  ),
        .areset ( ~i_rst  ),
    
        .c0     ( pll_clk )
    );

    // ----------------------------------------------------------------- //
    // Game logic
    // ----------------------------------------------------------------- //

    logic key_duck, key_jump, key_pause;
    logic au_sample_valid;
    logic[AU_SAMPLE_WIDTH-1: 0] au_sample;
	 
    game u_game (
        .i_clk          ( pll_clk         ),
        .i_rst          ( i_rst           ),
        .i_jump         ( key_jump        ),
        .i_duck         ( key_duck        ),
        .i_pause        ( key_pause       ),

        .o_r            ( o_vga_r         ),
        .o_g            ( o_vga_g         ),
        .o_b            ( o_vga_b         ),
        .o_hs           ( o_vga_hs        ),
        .o_vs           ( o_vga_vs        ),

        .o_sample_valid ( au_sample_valid ),
        .o_sample       ( au_sample       )
    );
	 

    // ----------------------------------------------------------------- //
    // Peripherals, i.e. audio pwm output, ps/2 keyboard 
    // ----------------------------------------------------------------- //
     
    peripherals u_peripherals (
        .i_clk        ( pll_clk     ),
        .i_rst        ( i_rst       ),

        .i_ps2_clk    ( i_ps2_clk   ),
        .i_ps2_data   ( i_ps2_data  ),

        .o_key_jump   ( key_jump    ),
        .o_key_duck   ( key_duck    ),
        .o_key_pause  ( key_pause   ),

        .i_au_sample  ( au_sample   ),
        .o_au_sample  ( o_au_sample )        
    );

endmodule
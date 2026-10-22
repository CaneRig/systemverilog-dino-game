import dino_pkg::*;

// =============================================================================
// `vga_signal_generator.sv`
//
// Placeholder for the VGA timing generator, intended to produce the pixel coordinates `o_x`, `o_y` and the sync signals `o_hs`, `o_vs`.
// Not implemented yet.
//
// Corner cases:
// - all outputs are undriven and all inputs are unused.
// =============================================================================

module vga_signal_generator 
(
    input i_clk,
    input i_rst,
    input i_valid,
    input i_frame_begin,

    output[SCREEN_COORD_WIDTH-1: 0] o_x,
    output[SCREEN_COORD_WIDTH-1: 0] o_y,
    output o_hs,
    output o_vs
);
    
// TODO: IMPLEMENT

endmodule
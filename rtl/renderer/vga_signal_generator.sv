import dino_pkg::*;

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
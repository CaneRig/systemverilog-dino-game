import dino_pkg::*;

module background_generator
(
    input i_clk,
    input i_rst,
    input[SCREEN_COORD_WIDTH-1: 0] i_x,
    input[SCREEN_COORD_WIDTH-1: 0] i_y,
    input daytime_t i_daytime,

    output[1: 0] o_background,
    output[DECOR_COUNT-1: 0][RENDER_WIDTH-1: 0] o_decor
);
    
/// TODO: IMPLEMENT

endmodule
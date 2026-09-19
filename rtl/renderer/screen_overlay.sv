module screen_overlay 
    import dino_pkg::*;
(
    input i_clk,
    input i_rst,
    input[SCREEN_COORD_WIDTH-1: 0] i_x,
    input[SCREEN_COORD_WIDTH-1: 0] i_y,
    input[1: 0] i_background,
    input[DECOR_COUNT-1: 0][RENDER_WIDTH-1: 0] i_decor,
    input[RENDER_WIDTH-1: 0] i_dino,
    input[OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0] i_obsticles,

    output[1: 0] o_pixel,
    output o_valid
);
    
endmodule
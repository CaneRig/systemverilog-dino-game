module screen_overlay #(
    parameter   COORD_WIDTH,
                RENDER_WIDTH,
                DECOR_COUNT,
                OBSTICLE_COUNT
) (
    input i_clk,
    input i_rst,
    input[COORD_WIDTH-1: 0] i_x,
    input[COORD_WIDTH-1: 0] i_y,
    input[1: 0] i_background,
    input[RENDER_WIDTH-1: 0][DECOR_COUNT-1: 0] i_decor,
    input[RENDER_WIDTH-1: 0] i_dino,
    input[RENDER_WIDTH-1: 0][OBSTICLE_COUNT-1: 0] i_obsticles,

    output[1: 0] o_pixel,
    output o_valid
);
    
endmodule
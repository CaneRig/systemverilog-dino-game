module screen_overlay (
    input i_clk,
    input i_rst,
    input[dino_config::COORD_WIDTH-1: 0] i_x,
    input[dino_config::COORD_WIDTH-1: 0] i_y,
    input[1: 0] i_background,
    input[dino_config::DECOR_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0] i_decor,
    input[dino_config::RENDER_WIDTH-1: 0] i_dino,
    input[dino_config::OBSTICLE_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0] i_obsticles,

    output[1: 0] o_pixel,
    output o_valid
);
    
endmodule
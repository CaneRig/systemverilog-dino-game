module background_generator(
    input i_clk,
    input i_rst,
    input[dino_config::COORD_WIDTH-1: 0] i_x,
    input[dino_config::COORD_WIDTH-1: 0] i_y,
    input e_daytime i_daytime,

    output[1: 0] o_background,
    output[dino_config::DECOR_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0] o_decor
);
    
/// TODO: IMPLEMENT

endmodule
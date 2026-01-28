module obsticle_generator( 
    input i_clk,
    input i_rst,
    input i_tick,
    input i_paused,
    input[dino_config::SPEED_WIDTH-1: 0] i_speed,

    output[dino_config::COLLIDEDED_COUNT-1: 0][dino_config::COLLIDER_WIDTH-1: 0] o_obsticles,
    output[dino_config::COLLIDEDED_COUNT-1: 0] o_obsticles_valid,
    output[dino_config::OBSTICLE_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0] o_renderers
);

// TODO: IMPLEMENT
    
endmodule
module obsticle_generator
    import dino_pkg::*;
( 
    input i_clk,
    input i_rst,
    input i_tick,
    input i_paused,
    input[SPEED_WIDTH-1: 0] i_speed,

    output[COLLIDEDED_COUNT-1: 0][COLLIDER_WIDTH-1: 0] o_obsticles,
    output[COLLIDEDED_COUNT-1: 0] o_obsticles_valid,
    output[OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0] o_renderers
);

// TODO: IMPLEMENT
    
endmodule
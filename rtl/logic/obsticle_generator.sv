module obsticle_generator#(
    parameter   COLLIDER_WIDTH,
                RENDER_WIDTH,
                COLLIDEDED_COUNT,
                OBSTICLE_COUNT, 
                SPEED_WIDTH 
) ( 
    input i_clk,
    input i_rst,
    input i_paused,
    input[SPEED_WIDTH-1: 0] i_speed,

    output[COLLIDEDED_COUNT-1: 0][COLLIDER_WIDTH-1: 0] o_obsticles,
    output[OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0] o_renderers
);
    
endmodule
//`include "enumerations.sv"

module collision_tester #(
    parameter   COLLIDER_WIDTH,
                OBSTICLE_COUNT
) (
    input i_clk,
    input i_rst,
    input[COLLIDER_WIDTH-1: 0][OBSTICLE_COUNT-1: 0] i_obsticles,
    input[COLLIDER_WIDTH-1: 0] i_dino_collider,
    input e_game_state i_state,

    output o_gameover
);
    
/// TODO: IMPLEMENT

endmodule
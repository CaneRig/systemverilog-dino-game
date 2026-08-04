module score_counter 
    import dino_pkg::*;
(
    input i_clk,
    input i_rst,
    input i_hrst,
    input game_state_t i_gamestate,

    output[15: 0] o_score,
    output[15: 0] o_hiscore
);


endmodule
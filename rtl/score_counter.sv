import dino_pkg::*;

module score_counter
(
    input i_clk,
    input i_rst,
    input i_hrst,
    input game_state_t i_gamestate,

    output[15: 0] o_score,
    output[15: 0] o_hiscore
);

	// TODO: IMPLEMENT

		assign o_score = '0;
		assign o_hiscore = '0;

endmodule
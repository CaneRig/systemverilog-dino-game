module game_state_controller(
    input i_clk,
    input i_rst,
    input i_gameover,
    input i_keydown,

    output e_game_state o_state,
    output o_paused
);

    e_game_state next_state;
    e_game_state current_state;

    // track curent state
    always_ff @(posedge i_clk) begin 
        if(i_rst)
            current_state <= GAME_IDLE;
        else
            current_state <= next_state;
    end

    assign o_state = current_state;

    // compute next state
    always_comb begin
        next_state = current_state;

        if(i_gameover)
            next_state = GAME_GAMEOVER;

        if(current_state == GAME_IDLE && i_keydown)
            next_state = GAME_RUNNING;
    end

    // test if game should be paused
    always_comb begin
        o_paused = current_state == GAME_GAMEOVER || current_state == GAME_IDLE;
    end

endmodule
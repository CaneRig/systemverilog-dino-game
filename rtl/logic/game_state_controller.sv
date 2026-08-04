module game_state_controller
    import dino_pkg::*;
(
    input i_clk,
    input i_rst,

    input i_jump,
    input i_duck,
    input i_pause,

    input i_gameover,

    output game_state_t o_state,
    output o_paused,
    output o_session_rst
);
    // Delcaration of FSM
    game_state_t current_state;
    logic session_rst;

    always_ff @ ( posedge i_rst ) begin
        if (i_rst) begin
            current_state <= GAME_IDLE;
            session_rst <= '0;
        end else begin
            current_state <= state_next;
            session_rst <= session_rst_next & ~session_rst;
        end
    end

    // FSM logic
    game_state_t state_next;
    game_state_t session_rst_next;

    always_comb begin 
        state_next = current_state;
        session_rst_next = session_rst;

        case (current_state)
            GAME_IDLE: begin
                if(i_jump | i_duck | i_pause) begin
                    state_next = GAME_RUNNING;
                end
            end
            GAME_PAUSED: begin
                if(i_pause) begin
                    state_next = GAME_RUNNING;
                end
            end
            GAME_GAMEOVER: begin
                if(i_jump | i_duck) begin
                    state_next = GAME_RUNNING;
                    session_rst_next = '1;
                end
            end
            GAME_RUNNING: begin
                if(i_pause) begin
                    state_next = GAME_PAUSED;
                end

                if(i_gameover) begin
                    state_next = GAME_GAMEOVER;
                end
            end
        endcase
    end

endmodule
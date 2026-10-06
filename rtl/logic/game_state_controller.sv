// Game state FSM for the dino game.
//
// States: GAME_IDLE -> GAME_RUNNING <-> GAME_PAUSED
//                                   -> GAME_GAMEOVER -> GAME_RUNNING
//
// i_jump / i_duck / i_pause are treated as *events*: only a 0->1 transition is
// acted on, so a button held down for many clocks produces a single action.
// i_gameover is treated as a level, since it comes from the collision detector.
import dino_pkg::*;

module game_state_controller
(
    input  logic        i_clk,
    input  logic        i_rst,   

    input  logic        i_jump,
    input  logic        i_duck,
    input  logic        i_pause,

    input  logic        i_gameover,

    output game_state_t o_state,
    output logic        o_paused,
    output logic        o_session_rst, // 1-cycle pulse: clear score/obstacles

    output o_au_hit,
    output o_au_pause
);

    // ----------------------------------------------------------------- //
    // Button edge detection
    // ----------------------------------------------------------------- //
    logic jump_q, duck_q, pause_q;
    logic jump_evt, duck_evt, pause_evt;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            jump_q  <= 1'b0;
            duck_q  <= 1'b0;
            pause_q <= 1'b0;
        end else begin
            jump_q  <= i_jump;
            duck_q  <= i_duck;
            pause_q <= i_pause;
        end
    end

    assign jump_evt  = i_jump  & ~jump_q;
    assign duck_evt  = i_duck  & ~duck_q;
    assign pause_evt = i_pause & ~pause_q;

    // ----------------------------------------------------------------- //
    // FSM
    // ----------------------------------------------------------------- //
    game_state_t state, state_next;
    logic        session_rst, session_rst_next;

    always_comb begin
        state_next       = state;
        session_rst_next = 1'b0;   // default low: gives a 1-cycle pulse

        case (state)
            GAME_IDLE: begin
                if (jump_evt | duck_evt | pause_evt) begin
                    state_next = GAME_RUNNING;
                end
            end

            GAME_RUNNING: begin
                if (pause_evt) begin
                    state_next = GAME_PAUSED;
                end
                if (i_gameover) begin   // collision wins over pause
                    state_next = GAME_GAMEOVER;
                end
            end

            GAME_PAUSED: begin
                if (pause_evt) begin
                    state_next = GAME_RUNNING;
                end
            end

            GAME_GAMEOVER: begin
                if (jump_evt | duck_evt) begin
                    state_next       = GAME_RUNNING;
                    session_rst_next = 1'b1;
                end
            end

            default: begin
                state_next = GAME_IDLE;
            end
        endcase
    end

    // ----------------------------------------------------------------- //
    // Register
    // ----------------------------------------------------------------- //
    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            state       <= GAME_IDLE;
            session_rst <= 1'b0;
        end else begin
            state       <= state_next;
            session_rst <= session_rst_next;
        end
    end

    // ----------------------------------------------------------------- //
    // Outputs
    // ----------------------------------------------------------------- //
    assign o_state       = state;
    assign o_paused      = (state == GAME_PAUSED);
    assign o_session_rst = session_rst;

    assign o_au_hit      = state == GAME_RUNNING && state_next == GAME_GAMEOVER;
    assign o_au_pause    = state != GAME_PAUSED && state_next == GAME_PAUSED;
endmodule
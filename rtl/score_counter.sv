import dino_pkg::*;

module score_counter
(
    input i_clk,
    input i_rst,
    input i_tick,
    input game_state_t i_gamestate,

    output logic [SCORE_WIDTH-1: 0] o_score,
    output logic [SCORE_WIDTH-1: 0] o_hiscore,

    output                  o_au_reached
);

    logic[SCORE_WIDTH-1: 0] current_score;
    logic[SCORE_WIDTH-1: 0] highest_score = '0;

    // -------------------------------------------------------------------------
    // Next state
    // -------------------------------------------------------------------------

    logic[SCORE_WIDTH-1: 0] current_score_next;
    logic[SCORE_WIDTH-1: 0] highest_score_next;

    logic highest_achieved;

    always_comb begin
        current_score_next = current_score + SCORE_WIDTH'(1);
        
        highest_achieved = current_score_next > highest_score;
        
        highest_score_next = highest_achieved? current_score_next : highest_score;

        o_score = current_score;
        o_hiscore = highest_score;
    end

    // -------------------------------------------------------------------------
    // Score update timer
    // -------------------------------------------------------------------------
    localparam TIMER_W = $clog2(TICKS_PER_SCORE);

    logic[TIMER_W-1: 0] timer;
    logic               next_trigger;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            timer <= '0;
        end else if (i_tick) begin
            if(next_trigger)
                timer <= 0;
            else
                timer <= timer + TIMER_W'(1);
        end
    end

    assign next_trigger = timer == TIMER_W'(TICKS_PER_SCORE);

    // -------------------------------------------------------------------------
    // Register
    // -------------------------------------------------------------------------

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            current_score <= '0;
        end else if (next_trigger) begin
            current_score <= current_score_next;
            highest_score <= highest_score_next;
        end 
    end

    // -------------------------------------------------------------------------
    // Audio 
    // -------------------------------------------------------------------------
    logic[SCORE_WIDTH-1: 0] trimmed_score;

    assign trimmed_score = current_score - (current_score / 100) * 100;

    assign o_au_reached = trimmed_score == 0 && current_score != 0;

endmodule
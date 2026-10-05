import dino_pkg::*;

module game 
(
    input i_clk,
    input i_rst,
    input i_jump,
    input i_duck,
    input i_pause,

    output[COLOR_DEPTH-1: 0] o_r,
    output[COLOR_DEPTH-1: 0] o_g,
    output[COLOR_DEPTH-1: 0] o_b,
    output o_hs,
    output o_vs
);
    game_state_t game_state;

    // Game reset 
    logic grst;
    assign grst = i_rst | ((i_jump | i_duck) & (game_state == GAME_GAMEOVER));

    // Score counter
    logic[15: 0] score;
    logic[15: 0] hiscore;

    score_counter u_score(
        .i_clk(i_clk),
        .i_rst(grst),
        .i_hrst(i_rst),
        .i_gamestate(game_state),

        .o_score(score),
        .o_hiscore(hiscore)
    );

    // Game logic
    logic[RENDER_WIDTH-1: 0] dino_renderer;
    logic[OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0] obsticles_renderer;

    logic                    game_tick;
    logic[SPEED_WIDTH-1: 0]  game_speed;

    game_logic u_logic (
        .i_clk(i_clk),
        .i_rst(grst),
        .i_jump(i_jump),
        .i_duck(i_duck),
        .i_pause(i_pause),

        .o_dino_render(dino_renderer),
        .o_obsticles(obsticles_renderer),
        .o_game_state(game_state),
        .o_tick(game_tick),
        .o_speed(game_speed)
    );

    // Game renderer
    game_renderer u_renderer (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_tick(game_tick),
        .i_speed(game_speed),
        .i_game_state(game_state),
        .i_dino(dino_renderer),
        .i_obsticles(obsticles_renderer),
        .i_score(score),
        .i_hiscore(hiscore),

        .o_r(o_r),
        .o_g(o_g),
        .o_b(o_b),
        .o_hs(o_hs),
        .o_vs(o_vs)
    );
endmodule

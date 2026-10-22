import dino_pkg::*;

// =============================================================================
// `game.sv`
//
// Top-level game module: connects score, game logic, audio and the VGA renderer.
// Takes the three player buttons and produces the VGA colour and sync signals plus a stream of audio samples.
//
// - the game state is shared by the score counter, game logic and renderer.
// - sound effects are triggered by jump, hit, pause and score milestones.
//
// Corner cases:
// - game logic and score are reset by `i_rst`, or by `i_jump` / `i_duck` while the state is `GAME_GAMEOVER`.
// - audio and renderer are reset only by `i_rst`.
// =============================================================================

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
    output o_vs,

    
    output logic                              o_sample_valid,
    output logic signed [AU_SAMPLE_WIDTH-1:0] o_sample
);
    game_state_t game_state;
    logic        game_tick;

    // Game reset 
    logic grst;
    assign grst = i_rst | ((i_jump | i_duck) & (game_state == GAME_GAMEOVER));

    // Audio controller
    logic play_press, play_hit, play_reached, play_pause;

    game_audio u_audio(
        .i_clk          (i_clk),
        .i_rst          (i_rst),
        .i_play_press   (play_press),        
        .i_play_hit     (play_hit),    
        .i_play_reached (play_reached),
        .i_play_pause   (play_pause),
        .o_valid        (o_sample_valid),    
        .o_sample       (o_sample)    
    );

    
    // Score counter
    logic[SCORE_WIDTH-1: 0] score;
    logic[SCORE_WIDTH-1: 0] hiscore;

    score_counter u_score(
        .i_clk      (i_clk),
        .i_rst      (grst),

        .i_tick     (game_tick),
        .i_gamestate(game_state),

        .o_score    (score),
        .o_hiscore  (hiscore),

        .o_au_reached  (play_reached)
    );

    // Game logic
    logic[RENDER_WIDTH-1: 0] dino_renderer;
    logic[OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0] obsticles_renderer;

    logic[SPEED_WIDTH-1: 0]  game_speed;

    game_logic u_logic (
        .i_clk          (i_clk),
        .i_rst          (grst),
        .i_jump         (i_jump),
        .i_duck         (i_duck),
        .i_pause        (i_pause),

        .o_dino_render  (dino_renderer),
        .o_obsticles    (obsticles_renderer),
        .o_game_state   (game_state),
        .o_tick         (game_tick),
        .o_speed        (game_speed),

        .o_au_jump      (play_press),
        .o_au_hit       (play_hit),
        .o_au_pause     (play_pause)
    );

    // Game renderer
    game_renderer u_renderer (
        .i_clk          (i_clk),
        .i_rst          (i_rst),
        .i_tick         (game_tick),
        .i_speed        (game_speed),
        .i_game_state   (game_state),
        .i_dino         (dino_renderer),
        .i_obsticles    (obsticles_renderer),
        .i_score        (score),
        .i_hiscore      (hiscore),

        .o_r            (o_r),
        .o_g            (o_g),
        .o_b            (o_b),
        .o_hs           (o_hs),
        .o_vs           (o_vs)
    );

endmodule

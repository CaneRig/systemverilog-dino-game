import dino_pkg::*;

// =============================================================================
// Game logic: joins the dino, the obstacles, the collision test, the game state machine and the game tick.
// Buttons come in, what to draw (dino, obstacles, state, speed, tick) and the sound triggers go out.
//
// - `gametick_generator` makes the game tick (`o_tick`), it only runs while the game is not paused.
// - `dino_controller` moves the dino on `i_jump` / `i_duck` and sets the game speed (`o_speed`), `obsticle_generator` moves the obstacles by that speed.
// - `collision_tester` compares the dino with the obstacles and tells `game_state_controller` about a hit.
// - `game_state_controller` keeps the state (`o_game_state`: idle, running, paused, game over).
// - `o_dino_render` / `o_obsticles` are the render descriptors for the renderer, `o_au_jump` / `o_au_hit` / `o_au_pause` are one clock sound triggers.
// - every sub-module is reset by `session_rst = i_rst | the state machine's session reset pulse`, so a new session starts from scratch.
//
// Corner cases:
// - the sound triggers are pulses made by the sub-modules, they are not stretched here.
// - the speed and the tick are only meaningful in `GAME_RUNNING`, the tick stops in `GAME_PAUSED`.
// =============================================================================

module game_logic
(
    input i_clk, 
    input i_rst,

    input i_jump,
    input i_duck,
    input i_pause,

    output[RENDER_WIDTH-1: 0] o_dino_render,
    output[OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0] o_obsticles,
    output game_state_t o_game_state,
    output o_tick,
    output[SPEED_WIDTH-1: 0] o_speed,
    
    output o_au_jump,
    output o_au_hit,
    output o_au_pause
);
    logic           should_play;
    logic           session_rst;
    game_state_t    game_state;

    // ----------------------------------------------------------------- //
    // Tick generator
    // ----------------------------------------------------------------- //
    logic game_tick;

    gametick_generator u_gametick (
        .i_clk          (i_clk),
        .i_rst          (session_rst),
        .i_should_play  (should_play),

        .o_tick         (game_tick)
    );

    // ----------------------------------------------------------------- //
    // Dino controller
    // ----------------------------------------------------------------- //
    logic[COORD_WIDTH-1     : 0]    dino_y;
    logic[SPEED_WIDTH-1     : 0]    dino_speed;
    logic[COLLIDER_WIDTH-1  : 0]    dino_collision;
    logic[RENDER_WIDTH-1    : 0]    dino_render;

    dino_controller u_dino_controller (
        .i_clk      (i_clk),
        .i_rst      (session_rst),

        .i_jump     (i_jump),
        .i_duck     (i_duck),
        .i_tick     (game_tick),

        .o_ypos     (dino_y),
        .o_speed    (dino_speed),
        .o_collision(dino_collision),
        .o_render   (dino_render),
        .o_au_jump  (o_au_jump)
    );

    // ----------------------------------------------------------------- //
    // Obsticle generator
    // ----------------------------------------------------------------- //
    logic[COLLIDEDED_COUNT-1: 0][COLLIDER_WIDTH-1   : 0]    obsticle_colliders;
    logic[OBSTICLE_COUNT-1  : 0][RENDER_WIDTH-1     : 0]    obsticle_renderers;
    logic[COLLIDEDED_COUNT-1: 0]                            obsticle_colliders_valid; 

    obsticle_generator u_obs_gen (
        .i_clk              (i_clk),
        .i_rst              (session_rst),
        
        .i_tick             (game_tick),
        .i_speed            (dino_speed),

        .o_obsticles        (obsticle_colliders),
        .o_obsticles_valid  (obsticle_colliders_valid),
        .o_renderers        (obsticle_renderers)
    );

    // ----------------------------------------------------------------- //
    // Collision tester
    // ----------------------------------------------------------------- //
    logic dino_collided;

    collision_tester#(
        .OBJECT_COUNT(OBSTICLE_COUNT)
    ) u_collision_tst (
        .i_clk              (i_clk),
        .i_rst              (session_rst),

        .i_obsticles        (obsticle_colliders),
        .i_valid_collider   (obsticle_colliders_valid),
        .i_dino_collider    (dino_collision),
        .i_state            (game_state),

        .o_collide          (dino_collided)
    );

    // ----------------------------------------------------------------- //
    // Game state controller
    // ----------------------------------------------------------------- //
    logic rst_signal;
    logic paused;

    game_state_controller u_state_controller (
        .i_clk          (i_clk),
        .i_rst          (session_rst),

        .i_gameover     (dino_collided),
        .i_jump         (i_jump),
        .i_duck         (i_duck),
        .i_pause        (i_pause),

        .o_state        (game_state),
        .o_session_rst  (rst_signal),
        .o_paused       (paused),

        .o_au_hit       (o_au_hit),
        .o_au_pause     (o_au_pause)
    );

    // Assign
    assign session_rst = i_rst | rst_signal;
    assign should_play = ~paused;

    // For the renderer: what to draw
    assign o_dino_render = dino_render;
    assign o_obsticles   = obsticle_renderers;
    assign o_game_state  = game_state;

    // ... the game tick (animation / scroll step) and the ground speed
    assign o_tick  = game_tick;
    assign o_speed = dino_speed;
endmodule
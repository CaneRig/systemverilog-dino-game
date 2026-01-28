// module handling all game logic
module game_logic (
    input i_clk, 
    input i_rst,

    input i_jump,
    input i_duck,
    input i_pause,

    output[dino_config::RENDER_WIDTH-1: 0] o_dino_render,
    output[dino_config::OBSTICLE_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0] o_obsticles,
    output game_state_t o_game_state
);

    // Game tick controller
    logic raw_gametick; // ticks that are not influenced by any conditions
    logic gametick;

    gametick_generator ins_gametick (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_tick(raw_gametick)
    );

    // Game state controller
    logic gameover;
    logic mode_flip_rst; // reset signal for game logic
    logic ticks_paused;
    game_state_t game_state;
    
    game_state_controller ins_gstate_ctrl(
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_jump(i_jump),
        .i_duck(i_duck),
        .i_pause(i_pause),

        .i_gameover(gameover),

        .o_state(game_state),
        .o_paused(ticks_paused),
        .o_session_rst(mode_flip_rst)
    );

    // Computing wires
    assign gametick = raw_gametick & ~ticks_paused;
    assign game_rst = rst | mode_flip_rst;
    assign gameover = game_state == GAME_GAMEOVER;
    

    // Player controller
    logic[dino_config::COORD_WIDTH-1: 0]      y;
    logic[dino_config::SPEED_WIDTH-1: 0]      speed;
    logic[dino_config::COLLIDER_WIDTH-1: 0]   dino_collider;
    logic[dino_config::RENDER_WIDTH-1: 0]     dino_renderer;

    dino_controller ins_dino_ctrl (
        .i_clk(i_clk),
        .i_rst(game_rst),

        .i_jump(i_jump),
        .i_duck(i_duck),
        .i_tick(gametick),

        .o_ypos(y),
        .o_speed(speed),
        .o_render(dino_renderer),
        .o_collision(dino_collider)
    );
    
    // Obsticle generator
    logic [dino_config::COLLIDEDED_COUNT-1: 0][dino_config::COLLIDER_WIDTH-1: 0] obsticle_colliders;
    logic [dino_config::OBSTICLE_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0]   obsticle_renderers;
    logic [dino_config::OBSTICLE_COUNT-1: 0] valid_obsticles;

    obsticle_generator ins_obs_gen (
        .i_clk(i_clk),
        .i_rst(game_rst),
        .i_speed(speed),
        .i_paused(paused),
        
        .o_obsticles(obsticle_colliders),
        .o_obsticles_valid(valid_obsticles),
        .o_renderers(obsticle_renderers)
    );


    // Collision tester
    collision_tester ins_coll_test (
        .i_clk(i_clk),
        .i_rst(game_rst),

        .i_obsticles(obsticle_colliders),
        .i_valid_collider(valid_obsticles),
        .i_dino_collider(dino_collider),

        .i_state(game_state),

        .o_gameover(gameover)
    );

    // Module output
    assign o_dino_render = dino_renderer;
    assign o_obsticles = obsticle_renderers;
    assign o_game_state = game_state;
endmodule
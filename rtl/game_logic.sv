// module handling all game logic
module game_logic (
    input i_clk, 
    input i_rst,
    input i_jump,
    input i_crouch,

    output[dino_config::RENDER_WIDTH-1: 0] o_dino_render,
    output[dino_config::OBSTICLE_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0] o_obsticles,
    output e_game_state o_game_state
);

    // Game state controller
    logic gameover;
    logic paused;
    e_game_state game_state;
    
    game_state_controller ins_gstate_ctrl(
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_gameover(gameover),

        .o_state(game_state),
        .o_paused(paused)
    );
    

    // Player controller
    logic[dino_config::COORD_WIDTH-1: 0]      y;
    logic[dino_config::SPEED_WIDTH-1: 0]      speed;
    logic[dino_config::COLLIDER_WIDTH-1: 0]   dino_collider;
    logic[dino_config::RENDER_WIDTH-1: 0]     dino_renderer;

    dino_controller ins_dino_ctrl (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_jump(i_jump),
        .i_crouch(i_crouch),
        .i_paused(paused),

        .o_ypos(y),
        .o_speed(speed),
        .o_render(dino_renderer),
        .o_collision(dino_collider)
    );
    


    // Obsticle generator
    logic [dino_config::COLLIDEDED_COUNT-1: 0][dino_config::COLLIDER_WIDTH-1: 0] obsticle_colliders;
    logic [dino_config::OBSTICLE_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0]   obsticle_renderers;

    obsticle_generator ins_obs_gen (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_speed(speed),
        .i_paused(paused),
        
        .o_obsticles(obsticle_colliders),
        .o_renderers(obsticle_renderers)
    );


    // Collision tester
    collision_tester ins_coll_test (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_obsticles(obsticle_colliders),
        .i_dino_collider(dino_collider),
        .i_state(game_state),

        .o_gameover(gameover)
    );

    // Module output
    assign o_dino_render = dino_renderer;
    assign o_obsticles = obsticle_renderers;
    assign o_game_state = game_state;
endmodule
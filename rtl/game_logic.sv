// module handling all game logic
module game_logic #(
    parameter   RENDER_WIDTH,
                OBSTICLE_COUNT,
                COLLIDEDED_COUNT,
                COORD_WIDTH,
                SPEED_WIDTH,
                COLLIDER_WIDTH
) (
    input i_clk, 
    input i_rst,
    input i_jump,
    input i_crouch,

    output[RENDER_WIDTH-1: 0] o_dino_render,
    output[OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0] o_obsticles,
    output e_game_state o_game_state,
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
    logic[COORD_WIDTH-1: 0]      y;
    logic[SPEED_WIDTH-1: 0]      speed;
    logic[COLLIDER_WIDTH-1: 0]   dino_collider;
    logic[RENDER_WIDTH-1: 0]     dino_renderer;

    dino_controller#(
        .COORD_WIDTH(COORD_WIDTH),
        .SPEED_WIDTH(SPEED_WIDTH),
        .RENDER_WIDTH(RENDER_WIDTH),
        .COLLIDER_WIDTH(COLLIDER_WIDTH)
    ) ins_dino_ctrl (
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
    logic [COLLIDEDED_COUNT-1: 0][COLLIDER_WIDTH-1: 0] obsticle_colliders;
    logic [OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0]   obsticle_renderers;

    obsticle_generator#(
        .COLLIDER_WIDTH(COLLIDER_WIDTH),
        .RENDER_WIDTH(RENDER_WIDTH),
        .COLLIDEDED_COUNT(COLLIDEDED_COUNT),
        .OBSTICLE_COUNT(OBSTICLE_COUNT),
        .SPEED_WIDTH(SPEED_WIDTH)
    ) ins_obs_gen (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_speed(speed),
        .i_paused(paused),
        
        .o_obsticles(obsticle_colliders),
        .o_renderers(obsticle_renderers)
    );


    // Collision tester
    collision_tester#(
        .COLLIDER_WIDTH(COLLIDER_WIDTH),
        .OBSTICLE_COUNT(COLLIDEDED_COUNT),
        .COORD_WIDTH(COORD_WIDTH)
    ) ins_coll_test (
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
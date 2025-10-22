module game#(
    parameter COLOR_DEPTH = 2
) (
    input i_clk,
    input i_rst,
    input i_jump,
    input i_crouch,

    output[COLOR_DEPTH-1: 0] o_r,
    output[COLOR_DEPTH-1: 0] o_g,
    output[COLOR_DEPTH-1: 0] o_b,
    output o_hs,
    output o_vs
);

    localparam RENDER_WIDTH      = 5;          
    localparam OBSTICLE_COUNT    = 5;              
    localparam COORD_WIDTH       = 5;          
    localparam DECOR_COUNT       = 5;          
    localparam SCORE_DX          = 1;      
    localparam SCORE_DY          = 1;      
    localparam HISCORE_DX        = 1;          
    localparam HISCORE_DY        = 1;          
    localparam SPEED_WIDTH       = 1;          
    localparam COLLIDER_WIDTH    = 1;   

    // Game reset 
    logic grst;
    assign grst = i_rst | ((i_jump | i_crouch) & (game_state == GAME_GAMEOVER));

    // Score counter
    logic[15: 0] score;
    logic[15: 0] hiscore;
    e_daytime daytime = DAYTIME_DAY;

    score_counter ins_score(
        .i_clk(i_clk),
        .i_rst(grst),
        .i_hrst(i_rst),
        .i_gamestate(game_state),

        .o_score(score),
        .o_hiscore(hiscore)
    );

    // Game logic
    logic[RENDER_WIDTH-1: 0] dino_renderer;
    logic[RENDER_WIDTH-1: 0][OBSTICLE_COUNT-1: 0] obsticles_renderer;
    e_game_state game_state;

    game_logic#(
        .RENDER_WIDTH(RENDER_WIDTH),
        .OBSTICLE_COUNT(OBSTICLE_COUNT),
        .COORD_WIDTH(COORD_WIDTH),
        .SPEED_WIDTH(SPEED_WIDTH),
        .COLLIDER_WIDTH(COLLIDER_WIDTH)
    ) ins_logic (
        .i_clk(i_clk),
        .i_rst(grst),
        .i_jump(i_jump),
        .i_crouch(i_crouch),

        .o_dino_render(dino_renderer),
        .o_obsticles(obsticles_renderer),
        .o_game_state(game_state)
    );

    // Game renderer
    game_renderer#(
        .RENDER_WIDTH(RENDER_WIDTH),
        .OBSTICLE_COUNT(OBSTICLE_COUNT),
        .COLOR_DEPTH(COLOR_DEPTH),
        .COORD_WIDTH(COORD_WIDTH),
        .DECOR_COUNT(DECOR_COUNT),
        .SCORE_DX(SCORE_DX),
        .SCORE_DY(SCORE_DY),
        .HISCORE_DX(HISCORE_DX),
        .HISCORE_DY(HISCORE_DY)
    ) ins_renderer (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_dino(dino_renderer),
        .i_obsticles(obsticle_renderer),
        .i_daytime(daytime),
        .i_score(score),
        .i_hiscore(hiscore),

        .o_r(o_r),
        .o_g(o_g),
        .o_b(o_b),
        .o_hs(o_hs),
        .o_vs(o_vs)
    );

endmodule
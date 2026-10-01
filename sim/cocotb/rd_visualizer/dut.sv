`timescale 1ns / 1ps

import dino_pkg::*;

// One wrapper around every rd_* renderer, so a single simulation can view and
// test all of them. Ports are flat `logic` vectors (no structs/enums/arrays).
//
// * clk / rst / px / py are shared. Each renderer has its own tick and inputs,
//   so stepping one never disturbs the others.
// * <mod>_out is {valid, trnsp, color[1:0]} of that renderer at (px, py).
// * <mod>_dbg_* expose internal state for the debug panel / white-box checks.
// * ref_* are bare tex_* instances sharing (px, py): the golden images the
//   testbench compares the renderers against. They have no behaviour of their
//   own beyond what the texture RTL does.
module dut #(
    parameter int SKY_DAY_TICKS   = 600,
    parameter int SKY_NIGHT_TICKS = 400,
    parameter int SKY_STEP_TICKS  = 2
) (
    input  logic                            clk,
    input  logic                            rst,

    input  logic [SCREEN_COORD_WIDTH-1:0]   px,
    input  logic [SCREEN_COORD_WIDTH-1:0]   py,

    // ---- rd_dino
    input  logic                            dino_tick,
    input  logic [1:0]                      dino_state,
    input  logic [TEXTURE_WIDTH-1:0]        dino_tex,
    input  logic [COORD_WIDTH-1:0]          dino_x,
    input  logic [COORD_WIDTH-1:0]          dino_y,
    output logic [3:0]                      dino_out,
    output logic [2:0]                      dino_dbg_frame,
    output logic [9:0]                      dino_dbg_ticks,

    // ---- rd_obstacles (one entry per slot, slot 0 in the low bits)
    input  logic                                       obs_tick,
    input  logic [OBSTICLE_COUNT*TEXTURE_WIDTH-1:0]    obs_tex,
    input  logic [OBSTICLE_COUNT*COORD_WIDTH-1:0]      obs_x,
    input  logic [OBSTICLE_COUNT*COORD_WIDTH-1:0]      obs_y,
    output logic [3:0]                                 obs_out,
    output logic                                       obs_dbg_wing,
    output logic [9:0]                                 obs_dbg_ticks,

    // ---- rd_horizon_generator
    input  logic                            hor_tick,
    input  logic [SPEED_WIDTH-1:0]          hor_speed,
    output logic [3:0]                      hor_out,
    output logic [9*COORD_WIDTH-1:0]        hor_dbg_x,
    output logic [9*2-1:0]                  hor_dbg_id,

    // ---- rd_sky
    input  logic                            sky_tick,
    input  logic [SPEED_WIDTH-1:0]          sky_speed,
    output logic [3:0]                      sky_out,
    output logic [NIGHT_LEVEL_WIDTH-1:0]    sky_level,
    output logic                            sky_daytime,
    output logic [1:0]                      sky_dbg_phase,
    output logic [15:0]                     sky_dbg_timer,
    output logic [2:0]                      sky_dbg_moon,
    output logic [3*COORD_WIDTH-1:0]        sky_dbg_cloud_x,
    output logic [3*COORD_WIDTH-1:0]        sky_dbg_cloud_y,
    output logic [5*COORD_WIDTH-1:0]        sky_dbg_star_x,
    output logic [5*COORD_WIDTH-1:0]        sky_dbg_star_y,

    // ---- rd_score
    input  logic [SCORE_WIDTH-1:0]          score_val,
    input  logic [SCORE_WIDTH-1:0]          hiscore_val,
    output logic [3:0]                      score_out,

    // ---- rd_overlay
    input  logic [1:0]                      ovl_state,
    output logic [3:0]                      ovl_out,

    // ---- reference textures: shared origin and frame, outputs {valid,trnsp,color}
    input  logic [COORD_WIDTH-1:0]          ref_tx,
    input  logic [COORD_WIDTH-1:0]          ref_ty,
    input  logic [3:0]                      ref_frame,
    output logic [3:0]                      ref_dino,
    output logic [3:0]                      ref_cacti,
    output logic [3:0]                      ref_ptero,
    output logic [3:0]                      ref_horizon,
    output logic [3:0]                      ref_moon,
    output logic [3:0]                      ref_cloud,
    output logic [3:0]                      ref_star,
    output logic [3:0]                      ref_number,
    output logic [3:0]                      ref_game_over,
    output logic [3:0]                      ref_paused
);

    // ------------------------------------------------------------------ //
    // rd_dino
    // ------------------------------------------------------------------ //
    renderer_t   dino_render;
    logic        dino_valid, dino_trnsp;
    screen_color dino_color;

    assign dino_render = '{texture: dino_tex, x: dino_x, y: dino_y};

    rd_dino u_dino (
        .i_clk         (clk),
        .i_rst         (rst),
        .i_tick        (dino_tick),
        .i_px          (px),
        .i_py          (py),
        .i_dino_render (dino_render),
        .i_game_state  (game_state_t'(dino_state)),
        .o_valid       (dino_valid),
        .o_color       (dino_color),
        .o_trnsp       (dino_trnsp)
    );

    assign dino_out       = {dino_valid, dino_trnsp, dino_color};
    assign dino_dbg_frame = u_dino.dino_tex;
    assign dino_dbg_ticks = u_dino.ttick_count;

    // ------------------------------------------------------------------ //
    // rd_obstacles
    // ------------------------------------------------------------------ //
    logic [OBSTICLE_COUNT-1:0][RENDER_WIDTH-1:0] obs_render;
    logic        obs_valid, obs_trnsp;
    screen_color obs_color;

    genvar o;
    generate
        for (o = 0; o < OBSTICLE_COUNT; o++) begin : g_obs
            assign obs_render[o] = {obs_tex[o*TEXTURE_WIDTH +: TEXTURE_WIDTH],
                                    obs_x  [o*COORD_WIDTH   +: COORD_WIDTH],
                                    obs_y  [o*COORD_WIDTH   +: COORD_WIDTH]};
        end
    endgenerate

    rd_obstacles u_obs (
        .i_clk              (clk),
        .i_rst              (rst),
        .i_tick             (obs_tick),
        .i_px               (px),
        .i_py               (py),
        .i_obstacles_render (obs_render),
        .o_valid            (obs_valid),
        .o_color            (obs_color),
        .o_trnsp            (obs_trnsp)
    );

    assign obs_out       = {obs_valid, obs_trnsp, obs_color};
    assign obs_dbg_wing  = u_obs.wing_tick;
    assign obs_dbg_ticks = u_obs.ttick_count;

    // ------------------------------------------------------------------ //
    // rd_horizon_generator
    // ------------------------------------------------------------------ //
    localparam int HOR_TILES = (SCREEN_WIDTH - NO_RENDER_X_BORDERS) / 64 + 1; // = 9

    logic        hor_valid, hor_trnsp;
    screen_color hor_color;

    rd_horizon_generator u_hor (
        .i_clk   (clk),
        .i_rst   (rst),
        .i_tick  (hor_tick),
        .i_px    (px),
        .i_py    (py),
        .i_speed (hor_speed),
        .o_valid (hor_valid),
        .o_color (hor_color),
        .o_trnsp (hor_trnsp)
    );

    assign hor_out = {hor_valid, hor_trnsp, hor_color};

    genvar h;
    generate
        for (h = 0; h < HOR_TILES; h++) begin : g_hor
            assign hor_dbg_x [h*COORD_WIDTH +: COORD_WIDTH] = u_hor.texture_x[h];
            assign hor_dbg_id[h*2           +: 2]           = u_hor.tex_ids[h];
        end
    endgenerate

    // ------------------------------------------------------------------ //
    // rd_sky
    // ------------------------------------------------------------------ //
    localparam int SKY_CLOUDS = 3;
    localparam int SKY_STARS  = 5;

    logic        sky_valid, sky_trnsp;
    screen_color sky_color;
    daytime_t    sky_theme;

    rd_sky #(
        .DAY_TICKS   (SKY_DAY_TICKS),
        .NIGHT_TICKS (SKY_NIGHT_TICKS),
        .STEP_TICKS  (SKY_STEP_TICKS),
        .CLOUD_COUNT (SKY_CLOUDS),
        .STAR_COUNT  (SKY_STARS)
    ) u_sky (
        .i_clk         (clk),
        .i_rst         (rst),
        .i_tick        (sky_tick),
        .i_px          (px),
        .i_py          (py),
        .i_speed       (sky_speed),
        .o_night_level (sky_level),
        .o_daytime     (sky_theme),
        .o_valid       (sky_valid),
        .o_color       (sky_color),
        .o_trnsp       (sky_trnsp)
    );

    assign sky_out       = {sky_valid, sky_trnsp, sky_color};
    assign sky_daytime   = sky_theme;
    assign sky_dbg_phase = u_sky.phase;
    assign sky_dbg_timer = u_sky.timer;
    assign sky_dbg_moon  = u_sky.moon_phase;

    genvar c;
    generate
        for (c = 0; c < SKY_CLOUDS; c++) begin : g_cloud
            assign sky_dbg_cloud_x[c*COORD_WIDTH +: COORD_WIDTH] = u_sky.cloud_x[c];
            assign sky_dbg_cloud_y[c*COORD_WIDTH +: COORD_WIDTH] = u_sky.cloud_y[c];
        end
    endgenerate

    genvar s;
    generate
        for (s = 0; s < SKY_STARS; s++) begin : g_star
            assign sky_dbg_star_x[s*COORD_WIDTH +: COORD_WIDTH] = u_sky.star_x[s];
            assign sky_dbg_star_y[s*COORD_WIDTH +: COORD_WIDTH] = u_sky.star_y[s];
        end
    endgenerate

    // ------------------------------------------------------------------ //
    // rd_score
    // ------------------------------------------------------------------ //
    logic        score_valid, score_trnsp;
    screen_color score_color;

    rd_score u_score (
        .i_clk     (clk),
        .i_rst     (rst),
        .i_px      (px),
        .i_py      (py),
        .i_score   (score_val),
        .i_hiscore (hiscore_val),
        .o_valid   (score_valid),
        .o_color   (score_color),
        .o_trnsp   (score_trnsp)
    );

    assign score_out = {score_valid, score_trnsp, score_color};

    // ------------------------------------------------------------------ //
    // rd_overlay
    // ------------------------------------------------------------------ //
    logic        ovl_valid, ovl_trnsp;
    screen_color ovl_color;

    rd_overlay u_ovl (
        .i_clk        (clk),
        .i_rst        (rst),
        .i_px         (px),
        .i_py         (py),
        .i_game_state (game_state_t'(ovl_state)),
        .o_valid      (ovl_valid),
        .o_color      (ovl_color),
        .o_trnsp      (ovl_trnsp)
    );

    assign ovl_out = {ovl_valid, ovl_trnsp, ovl_color};

    // ------------------------------------------------------------------ //
    // Reference textures
    // ------------------------------------------------------------------ //
    logic        rv [10];
    screen_color rc [10];
    logic        rt [10];

    tex_dino      #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_dino (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty), .i_frame(ref_frame[2:0]),
        .o_valid(rv[0]), .o_color(rc[0]), .o_trnsp(rt[0]));

    tex_cacti     #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_cacti (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty), .i_frame(ref_frame[2:0]),
        .o_valid(rv[1]), .o_color(rc[1]), .o_trnsp(rt[1]));

    tex_ptero     #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_ptero (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty), .i_frame(ref_frame[0:0]),
        .o_valid(rv[2]), .o_color(rc[2]), .o_trnsp(rt[2]));

    tex_horizon   #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_horizon (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty), .i_frame(ref_frame[1:0]),
        .o_valid(rv[3]), .o_color(rc[3]), .o_trnsp(rt[3]));

    tex_moon      #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_moon (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty), .i_frame(ref_frame[2:0]),
        .o_valid(rv[4]), .o_color(rc[4]), .o_trnsp(rt[4]));

    tex_cloud     #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_cloud (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty),
        .o_valid(rv[5]), .o_color(rc[5]), .o_trnsp(rt[5]));

    tex_star      #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_star (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty), .i_frame(ref_frame[1:0]),
        .o_valid(rv[6]), .o_color(rc[6]), .o_trnsp(rt[6]));

    tex_number    #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_number (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty), .i_frame(ref_frame[3:0]),
        .o_valid(rv[7]), .o_color(rc[7]), .o_trnsp(rt[7]));

    tex_game_over #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_game_over (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty),
        .o_valid(rv[8]), .o_color(rc[8]), .o_trnsp(rt[8]));

    tex_paused    #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_ref_paused (
        .i_clk(clk), .i_rst(rst), .i_valid(1'b1), .i_px(px), .i_py(py),
        .i_tx(ref_tx), .i_ty(ref_ty),
        .o_valid(rv[9]), .o_color(rc[9]), .o_trnsp(rt[9]));

    assign ref_dino      = {rv[0], rt[0], rc[0]};
    assign ref_cacti     = {rv[1], rt[1], rc[1]};
    assign ref_ptero     = {rv[2], rt[2], rc[2]};
    assign ref_horizon   = {rv[3], rt[3], rc[3]};
    assign ref_moon      = {rv[4], rt[4], rc[4]};
    assign ref_cloud     = {rv[5], rt[5], rc[5]};
    assign ref_star      = {rv[6], rt[6], rc[6]};
    assign ref_number    = {rv[7], rt[7], rc[7]};
    assign ref_game_over = {rv[8], rt[8], rc[8]};
    assign ref_paused    = {rv[9], rt[9], rc[9]};

endmodule

`timescale 1ns / 1ps

import dino_pkg::*;

// Every rd_* renderer (the six layers of game_renderer) and the fake renderers (fake_rd.sv: one
// correct pipeline and three broken ones) on the same pixel input, with a fixed scene. No behaviour.
//
// * px / py are shared, `tick` steps the renderers that have a tick (the scene is otherwise static).
// * <name>_out is {valid, trnsp, color[1:0]} of that renderer at (px, py).
module dut (
    input  logic                            clk,
    input  logic                            rst,

    input  logic [SCREEN_COORD_WIDTH-1:0]   px,
    input  logic [SCREEN_COORD_WIDTH-1:0]   py,

    input  logic                            tick,
    input  logic [SPEED_WIDTH-1:0]          speed,
    input  logic [1:0]                      game_state,
    input  logic [RENDER_WIDTH-1:0]         dino_render,                       // {texture, x, y}
    input  logic [OBSTICLE_COUNT*RENDER_WIDTH-1:0] obs_render,                 // slot 0 in the low bits
    input  logic [SCORE_WIDTH-1:0]          score,
    input  logic [SCORE_WIDTH-1:0]          hiscore,

    output logic [3:0]                      sky_out,
    output logic [3:0]                      hor_out,
    output logic [3:0]                      dino_out,
    output logic [3:0]                      obs_out,
    output logic [3:0]                      score_out,
    output logic [3:0]                      ovl_out,

    output logic [3:0]                      fk_ok_out,        // correct pipeline, 3 clocks
    output logic [3:0]                      fk_state_out,     // broken: depends on the previous pixel
    output logic [3:0]                      fk_stall_out,     // broken: stalls every 4th clock
    output logic [3:0]                      fk_lat_out        // broken: latency depends on the pixel
);
    logic        v [10];
    logic        t [10];
    screen_color c [10];

    logic [OBSTICLE_COUNT-1:0][RENDER_WIDTH-1:0] obs_render_p;
    assign obs_render_p = obs_render;

    rd_sky u_sky (
        .i_clk(clk), .i_rst(rst), .i_tick(tick), .i_px(px), .i_py(py), .i_speed(speed),
        .o_night_level(), .o_daytime(),
        .o_valid(v[0]), .o_color(c[0]), .o_trnsp(t[0])
    );

    rd_horizon_generator u_hor (
        .i_clk(clk), .i_rst(rst), .i_tick(tick), .i_px(px), .i_py(py), .i_speed(speed),
        .o_valid(v[1]), .o_color(c[1]), .o_trnsp(t[1])
    );

    rd_dino u_dino (
        .i_clk(clk), .i_rst(rst), .i_tick(tick), .i_px(px), .i_py(py),
        .i_dino_render(renderer_t'(dino_render)), .i_game_state(game_state_t'(game_state)),
        .o_valid(v[2]), .o_color(c[2]), .o_trnsp(t[2])
    );

    rd_obstacles u_obs (
        .i_clk(clk), .i_rst(rst), .i_tick(tick), .i_px(px), .i_py(py),
        .i_obstacles_render(obs_render_p),
        .o_valid(v[3]), .o_color(c[3]), .o_trnsp(t[3])
    );

    rd_score u_score (
        .i_clk(clk), .i_rst(rst), .i_px(px), .i_py(py), .i_score(score), .i_hiscore(hiscore),
        .o_valid(v[4]), .o_color(c[4]), .o_trnsp(t[4])
    );

    rd_overlay u_ovl (
        .i_clk(clk), .i_rst(rst), .i_px(px), .i_py(py), .i_game_state(game_state_t'(game_state)),
        .o_valid(v[5]), .o_color(c[5]), .o_trnsp(t[5])
    );

    fake_rd_pipelined #(.LATENCY(3)) u_fk_ok (
        .i_clk(clk), .i_rst(rst), .i_px(px), .i_py(py),
        .o_valid(v[6]), .o_color(c[6]), .o_trnsp(t[6])
    );

    fake_rd_broken_state u_fk_state (
        .i_clk(clk), .i_rst(rst), .i_px(px), .i_py(py),
        .o_valid(v[7]), .o_color(c[7]), .o_trnsp(t[7])
    );

    fake_rd_broken_stall u_fk_stall (
        .i_clk(clk), .i_rst(rst), .i_px(px), .i_py(py),
        .o_valid(v[8]), .o_color(c[8]), .o_trnsp(t[8])
    );

    fake_rd_broken_latency u_fk_lat (
        .i_clk(clk), .i_rst(rst), .i_px(px), .i_py(py),
        .o_valid(v[9]), .o_color(c[9]), .o_trnsp(t[9])
    );

    assign sky_out      = {v[0], t[0], c[0]};
    assign hor_out      = {v[1], t[1], c[1]};
    assign dino_out     = {v[2], t[2], c[2]};
    assign obs_out      = {v[3], t[3], c[3]};
    assign score_out    = {v[4], t[4], c[4]};
    assign ovl_out      = {v[5], t[5], c[5]};
    assign fk_ok_out    = {v[6], t[6], c[6]};
    assign fk_state_out = {v[7], t[7], c[7]};
    assign fk_stall_out = {v[8], t[8], c[8]};
    assign fk_lat_out   = {v[9], t[9], c[9]};
endmodule

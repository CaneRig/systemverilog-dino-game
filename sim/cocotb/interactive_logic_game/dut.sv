`timescale 1ns / 1ps

// ---------------------------------------------------------------------------
//  dut.sv -- flat wrapper around game_logic
//
//  game_logic has no parameters and its ports are package types, so everything
//  here is packing/unpacking plus hierarchical *reads* of internal state for
//  white-box checks.
//
//  Two deviations from "the wrapper contains no behaviour", both forced by RTL
//  bugs (see the reply / testbench.py::test_bug_*):
//
//   1. game_logic never connects gametick_generator.o_tick, so the internal
//      `game_tick` net has no driver at all and sits at X forever. Nothing in
//      the design can advance. With FORCE_TICK=1 the wrapper `force`s that net
//      from the i_tick port so the game can actually be exercised (and so the
//      interactive GUI has something to show). With FORCE_TICK=0 the net is
//      left alone and test_bug_gametick_undriven observes the X.
//
//   2. game_logic never assigns o_dino_render / o_obsticles / o_game_state, so
//      those ports are X too. The `port_*` outputs below expose them verbatim
//      for the bug test; the `o_*` outputs below are taken from the internal
//      nets that *should* have been assigned to them, so the rest of the tests
//      and the GUI have real data to work with.
//
//  No file under rtl/ is touched.
// ---------------------------------------------------------------------------

import dino_pkg::*;

module dut #(
    parameter bit FORCE_TICK = 1'b1
) (
    input  logic i_clk,
    input  logic i_rst,

    input  logic i_jump,
    input  logic i_duck,
    input  logic i_pause,

    // Drives the internal game_tick when FORCE_TICK=1.
    input  logic i_tick,

    // ---- what the module *should* be outputting (read from internal nets) --
    output logic [RENDER_WIDTH-1:0]                o_dino_render,
    output logic [OBSTICLE_COUNT*RENDER_WIDTH-1:0] o_obsticles,
    output logic [1:0]                             o_game_state,

    // ---- the real (unassigned) ports, for the bug test ---------------------
    output logic [RENDER_WIDTH-1:0]                port_dino_render,
    output logic [OBSTICLE_COUNT*RENDER_WIDTH-1:0] port_obsticles,
    output logic [1:0]                             port_game_state,

    // ---- debug / white-box ------------------------------------------------
    output logic                                     dbg_tick,
    output logic                                     dbg_paused,
    output logic                                     dbg_session_rst,
    output logic                                     dbg_collided,

    output logic [COORD_WIDTH-1:0]                   dbg_dino_y,
    output logic [COORD_WIDTH-1:0]                   dbg_dino_v,
    output logic [SPEED_WIDTH-1:0]                   dbg_dino_speed,
    output logic [1:0]                               dbg_dino_state,
    output logic                                     dbg_dino_ducking,
    output logic                                     dbg_dino_reached_min,
    output logic [COLLIDER_WIDTH-1:0]                dbg_dino_collider,

    output logic [OBSTICLE_COUNT-1:0]                dbg_obs_valid,
    output logic [OBSTICLE_COUNT*COLLIDER_WIDTH-1:0] dbg_obs_colliders
);

    // ---------------------------------------------------------------------
    // DUT
    // ---------------------------------------------------------------------
    game_state_t                                    port_state_t;
    logic [RENDER_WIDTH-1:0]                        port_dino_r;
    logic [OBSTICLE_COUNT-1:0][RENDER_WIDTH-1:0]    port_obs_r;

    game_logic u_game (
        .i_clk         (i_clk),
        .i_rst         (i_rst),

        .i_jump        (i_jump),
        .i_duck        (i_duck),
        .i_pause       (i_pause),

        .o_dino_render (port_dino_r),
        .o_obsticles   (port_obs_r),
        .o_game_state  (port_state_t)
    );

    assign port_dino_render = port_dino_r;
    assign port_obsticles   = port_obs_r;
    assign port_game_state  = port_state_t;

    // ---------------------------------------------------------------------
    // Tick injection (workaround for the missing .o_tick connection)
    // ---------------------------------------------------------------------
    generate
        if (FORCE_TICK) begin : g_force_tick
            initial force u_game.game_tick = i_tick;
        end
    endgenerate

    // ---------------------------------------------------------------------
    // Internal state, flattened
    // ---------------------------------------------------------------------
    assign o_dino_render   = u_game.dino_render;
    assign o_game_state    = u_game.game_state;

    assign dbg_tick        = u_game.game_tick;
    assign dbg_paused      = u_game.paused;
    assign dbg_session_rst = u_game.session_rst;
    assign dbg_collided    = u_game.dino_collided;

    assign dbg_dino_y            = u_game.u_dino_controller.y;
    assign dbg_dino_v            = u_game.u_dino_controller.v;
    assign dbg_dino_speed        = u_game.dino_speed;
    assign dbg_dino_state        = u_game.u_dino_controller.current_state;
    assign dbg_dino_ducking      = u_game.u_dino_controller.ducking;
    assign dbg_dino_reached_min  = u_game.u_dino_controller.reached_min_height;
    assign dbg_dino_collider     = u_game.dino_collision;

    assign dbg_obs_valid = u_game.obsticle_colliders_valid;

    genvar g;
    generate
        for (g = 0; g < OBSTICLE_COUNT; g++) begin : g_flat
            assign o_obsticles[RENDER_WIDTH*g +: RENDER_WIDTH] =
                       u_game.obsticle_renderers[g];
            assign dbg_obs_colliders[COLLIDER_WIDTH*g +: COLLIDER_WIDTH] =
                       u_game.obsticle_colliders[g];
        end
    endgenerate

endmodule

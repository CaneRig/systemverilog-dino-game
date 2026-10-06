`timescale 1ns / 1ps

// =============================================================================
//  dut.sv -- cocotb wrapper for obsticle_generator
//
//  Flattens the packed-array ports into plain vectors and exposes the internal
//  state that the tests need for white-box checking. No behaviour lives here:
//  every assign is either a repack or a straight probe.
//
//  The dbg_* echoes below publish every dino_pkg constant the testbench needs
//  to decode the flattened buses. Nothing about the geometry is hardcoded on
//  the Python side, so changing COORD_WIDTH, FRACTIONAL_PART_WIDTH,
//  SCREEN_WIDTH or the speed constants in the package needs no test edit.
//
//  Port width expressions mirror the localparams inside obsticle_generator:
//      TYPE_IDX_W = $clog2(NUM_TYPES) = $clog2(8) = 3
//      SLOT_IDX_W = $clog2(OBSTICLE_COUNT)
//      X_WIDTH    = GAP_W = 13 + FRACTIONAL_PART_WIDTH
//      RND_W      = 16
//  They are written out inline because a localparam cannot be referenced from
//  the port list before it is declared.
// =============================================================================

import dino_pkg::*;

module dut #(
    parameter bit SPEED_GATED_TYPES = 1'b1,
    parameter int RNG_INIT_TYPE     = 32'h0000_0001,
    parameter int RNG_INIT_GAP      = 32'h1234_5678
) (
    input  logic                            clk,
    input  logic                            rst,        // active high, as in the RTL
    input  logic                            game_tick,
    input  logic [SPEED_WIDTH-1: 0]         speed,

    // ---- flattened DUT outputs ---------------------------------------------
    output logic [COLLIDEDED_COUNT*COLLIDER_WIDTH-1: 0] obsticles,
    output logic [COLLIDEDED_COUNT-1: 0]                obsticles_valid,
    output logic [OBSTICLE_COUNT*RENDER_WIDTH-1: 0]     renderers,

    // ---- white-box probes ---------------------------------------------------
    output logic                                 dbg_speed_gated,   // parameter echo
    output logic [15: 0]                         dbg_screen_w,      // dino_pkg echo
    output logic [7: 0]                          dbg_frac_w,        // dino_pkg echo
    output logic [SPEED_WIDTH-1: 0]              dbg_initial_speed, // dino_pkg echo
    output logic [SPEED_WIDTH-1: 0]              dbg_max_speed,     // dino_pkg echo
    output logic [SPEED_WIDTH-1: 0]              dbg_acceleration,  // dino_pkg echo
    output logic                                 dbg_spawn_now,
    output logic                                 dbg_free_found,
    output logic [$clog2(OBSTICLE_COUNT)-1: 0]   dbg_free_idx,
    output logic [$clog2(OBSTICLE_COUNT)-1: 0]   dbg_last_idx,
    output logic [2: 0]                          dbg_sel_type,
    output logic [2: 0]                          dbg_max_type_idx,
    output logic [15: 0]                         dbg_rnd_type,
    output logic [15: 0]                         dbg_rnd_gap,
    output logic [13+FRACTIONAL_PART_WIDTH-1: 0] dbg_gap_min,
    output logic [13+FRACTIONAL_PART_WIDTH-1: 0] dbg_new_gap,

    output logic [OBSTICLE_COUNT*(13+FRACTIONAL_PART_WIDTH)-1: 0] dbg_obs_x,    // signed slices
    output logic [OBSTICLE_COUNT*(13+FRACTIONAL_PART_WIDTH)-1: 0] dbg_obs_gap,
    output logic [OBSTICLE_COUNT*3-1: 0]                          dbg_obs_type
);

    localparam int XW = 13 + FRACTIONAL_PART_WIDTH;

    logic [COLLIDEDED_COUNT-1: 0][COLLIDER_WIDTH-1: 0] obsticles_p;
    logic [OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0]     renderers_p;

    assign obsticles = obsticles_p;
    assign renderers = renderers_p;

    obsticle_generator #(
        .SPEED_GATED_TYPES (SPEED_GATED_TYPES),
        .RNG_INIT_TYPE     (RNG_INIT_TYPE),
        .RNG_INIT_GAP      (RNG_INIT_GAP)
    ) u_dut (
        .i_clk             (clk),
        .i_rst             (rst),
        .i_tick            (game_tick),
        .i_speed           (speed),

        .o_obsticles       (obsticles_p),
        .o_obsticles_valid (obsticles_valid),
        .o_renderers       (renderers_p)
    );

    assign dbg_speed_gated  = SPEED_GATED_TYPES;
    assign dbg_screen_w       = 16'(SCREEN_WIDTH);
    assign dbg_frac_w         = 8'(FRACTIONAL_PART_WIDTH);
    assign dbg_initial_speed  = INITIAL_SPEED;
    assign dbg_max_speed      = MAX_SPEED;
    assign dbg_acceleration   = ACCELERATION;
    assign dbg_spawn_now    = u_dut.spawn_now;
    assign dbg_free_found   = u_dut.free_found;
    assign dbg_free_idx     = u_dut.free_idx;
    assign dbg_last_idx     = u_dut.last_idx;
    assign dbg_sel_type     = u_dut.sel_type;
    assign dbg_max_type_idx = u_dut.max_type_idx;
    assign dbg_rnd_type     = u_dut.rnd_type_used;
    assign dbg_rnd_gap      = u_dut.rnd_gap_used;
    assign dbg_gap_min      = u_dut.gap_min;
    assign dbg_new_gap      = u_dut.new_gap;

    genvar i;
    generate
        for (i = 0; i < OBSTICLE_COUNT; i++) begin : g_probe
            assign dbg_obs_x   [i*XW +: XW] = u_dut.obs_x[i];
            assign dbg_obs_gap [i*XW +: XW] = u_dut.obs_gap[i];
            assign dbg_obs_type[i*3  +: 3 ] = u_dut.obs_type[i];
        end
    endgenerate

endmodule
`timescale 1ns / 1ps

import dino_pkg::*;

// Thin wrapper around collision_tester.
//
// Flattens the package-typed / 2-D-packed ports into plain vectors and exposes
// two internal signals for white-box checking. No behaviour lives here.
module dut (
    input  logic                                     clk,
    input  logic                                     rst,

    // OBSTICLE_COUNT rectangles, obstacle 0 in the least significant slice
    input  logic [OBSTICLE_COUNT*COLLIDER_WIDTH-1:0] obsticles,
    input  logic [OBSTICLE_COUNT-1:0]                valid_collider,
    input  logic [COLLIDER_WIDTH-1:0]                dino_collider,

    // game_state_t encoded as its 2-bit backing vector
    input  logic [1:0]                               state,

    output logic                                     collide,

    // internal state exposed for white-box checks
    output logic [OBSTICLE_COUNT-1:0]                collided_out,
    output logic                                     is_collided_out,

    // dino_pkg constants, so the testbench needs no copy of them
    output logic [7:0]                               dbg_coord_width,
    output logic [7:0]                               dbg_obstacle_count
);

    // ---- unpack -----------------------------------------------------------
    logic [OBSTICLE_COUNT-1:0][COLLIDER_WIDTH-1:0] obsticles_arr;
    game_state_t                                   state_e;

    assign obsticles_arr = obsticles;
    assign state_e       = game_state_t'(state);

    // ---- DUT --------------------------------------------------------------
    collision_tester#(
        .OBJECT_COUNT(OBSTICLE_COUNT)
    ) u_collision_tester (
        .i_clk            (clk),
        .i_rst            (rst),

        .i_obsticles      (obsticles_arr),
        .i_valid_collider (valid_collider),
        .i_dino_collider  (dino_collider),

        .i_state          (state_e),

        .o_collide        (collide)
    );

    // ---- internal taps ----------------------------------------------------
    assign collided_out    = u_collision_tester.collided;
    assign is_collided_out = u_collision_tester.is_collided;

    assign dbg_coord_width    = 8'(COORD_WIDTH);
    assign dbg_obstacle_count = 8'(OBSTICLE_COUNT);

endmodule
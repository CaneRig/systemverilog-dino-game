`timescale 1ns / 1ps

import dino_pkg::*;

// Thin wrapper around game_state_controller.
//
// The only job of this file is to flatten the package-typed port `o_state`
// (game_state_t) into things cocotb can sample:
//   * o_state       - the raw encoding, so the testbench can detect X/Z;
//   * o_is_*        - an encoding-independent decode of the enum, so the tests
//                     never hard-code the numeric value of GAME_IDLE & co.
//
// The `===` comparison is deliberate: it yields 0 (rather than X) when the
// DUT drives an unknown, which keeps the decode readable while the raw
// o_state port still lets the testbench report the X.
module dut #(
    parameter int STATE_W = $bits(game_state_t)
) (
    input  logic               i_clk,
    input  logic               i_rst,

    input  logic               i_jump,
    input  logic               i_duck,
    input  logic               i_pause,
    input  logic               i_gameover,

    output logic [STATE_W-1:0] o_state,
    output logic               o_paused,
    output logic               o_session_rst,

    // decoded view of o_state
    output logic               o_is_idle,
    output logic               o_is_running,
    output logic               o_is_paused,
    output logic               o_is_gameover
);

    game_state_t state_w;

    game_state_controller u_dut (
        .i_clk         (i_clk),
        .i_rst         (i_rst),
        .i_jump        (i_jump),
        .i_duck        (i_duck),
        .i_pause       (i_pause),
        .i_gameover    (i_gameover),
        .o_state       (state_w),
        .o_paused      (o_paused),
        .o_session_rst (o_session_rst)
    );

    assign o_state       = state_w;

    assign o_is_idle     = (state_w === GAME_IDLE);
    assign o_is_running  = (state_w === GAME_RUNNING);
    assign o_is_paused   = (state_w === GAME_PAUSED);
    assign o_is_gameover = (state_w === GAME_GAMEOVER);

endmodule

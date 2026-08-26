`timescale 1ns / 1ps

import dino_pkg::*;

// Thin wrapper around dino_controller.
//
// Besides flattening the DUT ports, it publishes the handful of dino_pkg
// constants the pygame view needs (fixed-point format, sprite geometry) as
// plain outputs, so the testbench never has to hard-code package values.
module dut (
    input  logic i_clk,
    input  logic i_rst,
    input  logic i_jump,
    input  logic i_duck,
    input  logic i_tick,

    // DUT outputs
    output logic [COORD_WIDTH-1:0]     o_ypos,
    output logic [COORD_WIDTH-1:0]     o_yvel,
    output logic [10:0]                o_debug,
    output logic [SPEED_WIDTH-1:0]     o_speed,
    output logic [COLLIDER_WIDTH-1:0]  o_collision,
    output logic [RENDER_WIDTH-1:0]    o_render,

    // internal state exposed for the view / white-box checks
    output logic [1:0]  o_state,
    output logic        o_ducking,

    // static configuration, read once at start of simulation
    output logic [7:0]  o_cfg_frac_bits,
    output logic [15:0] o_cfg_dino_x,
    output logic [15:0] o_cfg_dino_w,
    output logic [15:0] o_cfg_dino_h_stand,
    output logic [15:0] o_cfg_dino_h_duck,
    output logic [31:0] o_cfg_min_jump_height,
    output logic [31:0] o_cfg_max_jump_height,
    output logic [31:0] o_cfg_max_speed
);

    dino_controller ins_dut (
        .i_clk       (i_clk),
        .i_rst       (i_rst),
        .i_jump      (i_jump),
        .i_duck      (i_duck),
        .i_tick      (i_tick),

        .o_ypos      (o_ypos),
        .o_speed     (o_speed),
        .o_collision (o_collision),
        .o_render    (o_render)
    );

    // current_state / ducking are internal registers of the DUT; read-only
    // hierarchical references keep the RTL untouched.
    assign o_state   = ins_dut.current_state;
    assign o_ducking = ins_dut.ducking;
    assign o_yvel    = ins_dut.v;
    
    always_comb begin
        o_debug = '0;
        o_debug[0] = ins_dut.reached_min_height;
    end

    assign o_cfg_frac_bits       = 8'(FRACTIONAL_PART_WIDTH);
    assign o_cfg_dino_x          = 16'(DINO_X_POS);
    assign o_cfg_dino_w          = 16'(DIM_DINO_STANDING.width);
    assign o_cfg_dino_h_stand    = 16'(DIM_DINO_STANDING.height);
    assign o_cfg_dino_h_duck     = 16'(DIM_DINO_DUCK.height);
    assign o_cfg_min_jump_height = 32'(MIN_JUMP_HEIGHT);
    assign o_cfg_max_jump_height = 32'(MAX_JUMP_HEIGHT);
    assign o_cfg_max_speed       = 32'(MAX_SPEED);

endmodule
`timescale 1ns / 1ps

import dino_pkg::*;

// Thin wrapper around dino_controller.
//
// Everything here is either a port rename, a pack/unpack of a package type, a
// hierarchical read of an internal register, or a constant re-export. There is
// no behaviour: no muxes, no counters, no stimulus.
//
// The cfg_* outputs re-export dino_pkg constants so the testbench does not have
// to duplicate the fixed-point magic numbers; it reads them at time 0 and
// builds its reference model from them.
module dut (
    input  logic i_clk,
    input  logic i_rst,   // synchronous, active high
    input  logic i_jump,
    input  logic i_duck,
    input  logic i_tick,

    output logic [COORD_WIDTH-1:0]    o_ypos,
    output logic [SPEED_WIDTH-1:0]    o_speed,
    output logic [COLLIDER_WIDTH-1:0] o_collision,
    output logic [RENDER_WIDTH-1:0]   o_render,

    // ---------------- white-box observation ----------------
    output logic [1:0]                dbg_state,
    output logic [COORD_WIDTH-1:0]    dbg_v,
    output logic                      dbg_reached_min_height,
    output logic                      dbg_ducking,
    output logic [COORD_WIDTH-1:0]    dbg_dino_height,
    output logic [63:0]               dbg_drop_step,

    // ---------------- renderer_t unpacked ------------------
    output logic [31:0]               dbg_render_x,
    output logic [31:0]               dbg_render_y,
    output logic [31:0]               dbg_render_texture,

    // ---------------- dino_pkg constants -------------------
    output logic [31:0] cfg_coord_width,
    output logic [31:0] cfg_speed_width,
    output logic [31:0] cfg_collider_width,
    output logic [31:0] cfg_render_width,
    output logic [31:0] cfg_fractional_part_width,
    output logic [31:0] cfg_initial_speed,
    output logic [31:0] cfg_max_speed,
    output logic [31:0] cfg_acceleration,
    output logic [31:0] cfg_initial_jump_velocity,
    output logic [31:0] cfg_gravity,          // COORD_WIDTH-wide 2's complement pattern
    output logic [31:0] cfg_min_jump_height,
    output logic [31:0] cfg_max_jump_height,
    output logic [31:0] cfg_drop_velocity,
    output logic [31:0] cfg_speed_drop_coefficient,
    output logic [31:0] cfg_dino_x_pos,
    output logic [31:0] cfg_dino_width,
    output logic [31:0] cfg_dino_height_standing,
    output logic [31:0] cfg_dino_height_duck,
    output logic [31:0] cfg_tex_dino_run,
    output logic [31:0] cfg_tex_dino_duck
);

    // ------------------------------------------------------------------ //
    // Device under test
    // ------------------------------------------------------------------ //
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

    // ------------------------------------------------------------------ //
    // Internal state (hierarchical reads - dino_controller has no debug ports)
    // ------------------------------------------------------------------ //
    assign dbg_state              = u_dut.current_state;
    assign dbg_v                  = u_dut.v;
    assign dbg_reached_min_height = u_dut.reached_min_height;
    assign dbg_ducking            = u_dut.ducking;
    assign dbg_dino_height        = u_dut.dino_height;
    assign dbg_drop_step          = 64'(u_dut.drop_step);

    // ------------------------------------------------------------------ //
    // renderer_t unpack
    // ------------------------------------------------------------------ //
    renderer_t                    render_bus;
    logic [$bits(texture_t)-1:0]  render_tex_bits;

    assign render_bus         = renderer_t'(o_render);
    assign render_tex_bits    = render_bus.texture;
    assign dbg_render_x       = 32'(render_bus.x);
    assign dbg_render_y       = 32'(render_bus.y);
    assign dbg_render_texture = 32'(render_tex_bits);

    // ------------------------------------------------------------------ //
    // Constant re-export
    //
    // GRAVITY is negative, so it is first narrowed to COORD_WIDTH (which is the
    // width the RTL actually adds at) and only then zero-extended, so the
    // testbench sees exactly the bit pattern the DUT adds to `v`.
    // ------------------------------------------------------------------ //
    logic [COORD_WIDTH-1:0]       gravity_bits;
    logic [$bits(texture_t)-1:0]  tex_run_bits;
    logic [$bits(texture_t)-1:0]  tex_duck_bits;

    assign gravity_bits  = GRAVITY;
    assign tex_run_bits  = TEX_DINO_RUN;
    assign tex_duck_bits = TEX_DINO_DUCK;

    assign cfg_coord_width            = 32'(COORD_WIDTH);
    assign cfg_speed_width            = 32'(SPEED_WIDTH);
    assign cfg_collider_width         = 32'(COLLIDER_WIDTH);
    assign cfg_render_width           = 32'(RENDER_WIDTH);
    assign cfg_fractional_part_width  = 32'(FRACTIONAL_PART_WIDTH);
    assign cfg_initial_speed          = 32'(INITIAL_SPEED);
    assign cfg_max_speed              = 32'(MAX_SPEED);
    assign cfg_acceleration           = 32'(ACCELERATION);
    assign cfg_initial_jump_velocity  = 32'(INTIAL_JUMP_VELOCITY); // sic - pkg spelling
    assign cfg_gravity                = 32'(gravity_bits);
    assign cfg_min_jump_height        = 32'(MIN_JUMP_HEIGHT);
    assign cfg_max_jump_height        = 32'(MAX_JUMP_HEIGHT);
    assign cfg_drop_velocity          = 32'(DROP_VELOCITY);
    assign cfg_speed_drop_coefficient = 32'(SPEED_DROP_COEFFICIENT);
    assign cfg_dino_x_pos             = 32'(DINO_X_POS);
    assign cfg_dino_width             = 32'(DIM_DINO_STANDING.width);
    assign cfg_dino_height_standing   = 32'(DIM_DINO_STANDING.height);
    assign cfg_dino_height_duck       = 32'(DIM_DINO_DUCK.height);
    assign cfg_tex_dino_run           = 32'(tex_run_bits);
    assign cfg_tex_dino_duck          = 32'(tex_duck_bits);

endmodule
`timescale 1ns / 1ps

import dino_pkg::*;

/// Thin wrapper that flattens every gameplay constant declared in
/// `dino_pkg` into plain `logic` outputs that cocotb can sample.
///
/// No behaviour, no clock, no reset — constants are combinational.
module dut (
    // Meta-info (so the testbench can adapt when widths are swept)
    output logic [31:0] fractional_part_width,
    output logic [31:0] mantissa,
    output logic [31:0] speed_width,
    output logic [31:0] coord_width,

    // Gameplay constants
    output logic [COORD_WIDTH-1:0] dino_x_pos,

    output logic [SPEED_WIDTH-1:0] speed_drop_coefficient,
    output logic [SPEED_WIDTH-1:0] initial_speed,
    output logic [SPEED_WIDTH-1:0] acceleration,
    output logic [SPEED_WIDTH-1:0] max_speed,

    output logic [COORD_WIDTH-1:0] initial_jump_velocity,
    output logic [COORD_WIDTH-1:0] drop_velocity,
    output logic [COORD_WIDTH-1:0] gravity,
    output logic [COORD_WIDTH-1:0] min_jump_height,
    output logic [COORD_WIDTH-1:0] max_jump_height,

    // Dino dimensions (flattened from dimention_t structs)
    output logic [COORD_WIDTH-1:0] dim_dino_standing_width,
    output logic [COORD_WIDTH-1:0] dim_dino_standing_height,
    output logic [COORD_WIDTH-1:0] dim_dino_duck_width,
    output logic [COORD_WIDTH-1:0] dim_dino_duck_height
);

    assign fractional_part_width = FRACTIONAL_PART_WIDTH;
    assign mantissa              = MANTISSA;
    assign speed_width           = SPEED_WIDTH;
    assign coord_width           = COORD_WIDTH;

    assign dino_x_pos             = DINO_X_POS;

    assign speed_drop_coefficient = SPEED_DROP_COEFFICIENT;
    assign initial_speed          = INITIAL_SPEED;
    assign acceleration           = ACCELERATION;
    assign max_speed              = MAX_SPEED;

    assign initial_jump_velocity  = INTIAL_JUMP_VELOCITY;
    assign drop_velocity          = DROP_VELOCITY;
    assign gravity                = GRAVITY;
    assign min_jump_height        = MIN_JUMP_HEIGHT;
    assign max_jump_height        = MAX_JUMP_HEIGHT;

    assign dim_dino_standing_width  = DIM_DINO_STANDING.width;
    assign dim_dino_standing_height = DIM_DINO_STANDING.height;
    assign dim_dino_duck_width      = DIM_DINO_DUCK.width;
    assign dim_dino_duck_height     = DIM_DINO_DUCK.height;

endmodule
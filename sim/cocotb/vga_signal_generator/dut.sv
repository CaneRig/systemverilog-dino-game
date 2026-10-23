`timescale 1ns / 1ps

import dino_pkg::*;

// Wrapper for vga_signal_generator: flat ports, no behaviour.
module dut (
    input  logic                              clk,
    input  logic                              rst,

    output logic [SCREEN_COORD_WIDTH-1:0]     x,
    output logic [SCREEN_COORD_WIDTH-1:0]     y,
    output logic                              new_frame,
    output logic                              in_render,
    output logic                              hs,
    output logic                              vs,

    // package constants the testbench needs
    output logic [15:0]                       dbg_screen_width,
    output logic [15:0]                       dbg_screen_width_pure,
    output logic [15:0]                       dbg_screen_heigh,
    output logic [15:0]                       dbg_no_render_x_borders
);
    vga_signal_generator u_dut (
        .i_clk       (clk),
        .i_rst       (rst),
        .o_x         (x),
        .o_y         (y),
        .o_new_frame (new_frame),
        .o_in_render (in_render),
        .o_hs        (hs),
        .o_vs        (vs)
    );

    assign dbg_screen_width        = 16'(SCREEN_WIDTH);
    assign dbg_screen_width_pure   = 16'(SCREEN_WIDTH_PURE);
    assign dbg_screen_heigh        = 16'(SCREEN_HEIGH);
    assign dbg_no_render_x_borders = 16'(NO_RENDER_X_BORDERS);
endmodule

`timescale 1ns / 1ps

import dino_pkg::*;

// Thin wrapper around texture_band_multiplexer: flat ports, no behaviour.
module dut #(
    parameter int OBJECT_COUNT = 3,
    parameter int BAND_LO      = 40,
    parameter int BAND_H       = 20,
    parameter int TEX_WIDTH    = 16,
    parameter int FRAME_WIDTH  = 2
) (
    input  logic                                   clk,
    input  logic                                   rst,

    input  logic [SCREEN_COORD_WIDTH-1:0]          px,
    input  logic [SCREEN_COORD_WIDTH-1:0]          py,

    // object 0 in the least significant slice
    input  logic [OBJECT_COUNT*COORD_WIDTH-1:0]    txs,
    input  logic [OBJECT_COUNT*COORD_WIDTH-1:0]    tys,
    input  logic [OBJECT_COUNT*FRAME_WIDTH-1:0]    frames,

    output logic [SCREEN_COORD_WIDTH-1:0]          o_px,
    output logic [SCREEN_COORD_WIDTH-1:0]          o_py,
    output logic [COORD_WIDTH-1:0]                 o_tx,
    output logic [COORD_WIDTH-1:0]                 o_ty,
    output logic [FRAME_WIDTH-1:0]                 o_frame,
    output logic                                   o_valid,

    output logic [7:0]                             dbg_coord_width,
    output logic [7:0]                             dbg_screen_coord_width,
    output logic [7:0]                             dbg_frac_width,
    output logic [7:0]                             dbg_object_count,
    output logic [7:0]                             dbg_frame_width,
    output logic [7:0]                             dbg_band_lo,
    output logic [7:0]                             dbg_band_h,
    output logic [7:0]                             dbg_tex_width
);
    logic [OBJECT_COUNT-1:0][COORD_WIDTH-1:0] txs_arr, tys_arr;
    logic [OBJECT_COUNT-1:0][FRAME_WIDTH-1:0] frames_arr;

    assign txs_arr    = txs;
    assign tys_arr    = tys;
    assign frames_arr = frames;

    texture_band_multiplexer #(
        .OBJECT_COUNT (OBJECT_COUNT),
        .BAND_LO      (BAND_LO),
        .BAND_H       (BAND_H),
        .TEX_WIDTH    (TEX_WIDTH),
        .FRAME_WIDTH  (FRAME_WIDTH)
    ) u_dut (
        .i_clk    (clk),
        .i_rst    (rst),
        .i_px     (px),
        .i_py     (py),
        .i_txs    (txs_arr),
        .i_tys    (tys_arr),
        .i_frames (frames_arr),
        .o_px     (o_px),
        .o_py     (o_py),
        .o_tx     (o_tx),
        .o_ty     (o_ty),
        .o_frame  (o_frame),
        .o_valid  (o_valid)
    );

    assign dbg_coord_width        = 8'(COORD_WIDTH);
    assign dbg_screen_coord_width = 8'(SCREEN_COORD_WIDTH);
    assign dbg_frac_width         = 8'(FRACTIONAL_PART_WIDTH);
    assign dbg_object_count       = 8'(OBJECT_COUNT);
    assign dbg_frame_width        = 8'(FRAME_WIDTH);
    assign dbg_band_lo            = 8'(BAND_LO);
    assign dbg_band_h             = 8'(BAND_H);
    assign dbg_tex_width          = 8'(TEX_WIDTH);
endmodule

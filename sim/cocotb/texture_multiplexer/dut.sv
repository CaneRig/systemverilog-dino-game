`timescale 1ns / 1ps

import dino_pkg::*;

// Thin wrapper around texture_multiplexer and texture_band_multiplexer.
//
// The three INTERSECT_MODE variants of texture_multiplexer (0 = AABB, 1 = vertical only, 2 = horizontal only)
// and one texture_band_multiplexer are instantiated side by side on the same inputs, so one build checks all of
// them. Every o_* port holds the three mode results concatenated, mode 0 in the least significant slice; the
// band multiplexer has its own b_o_* outputs. No behaviour lives here.
module dut #(
    parameter int OBJECT_COUNT = 4,
    parameter int TEX_WIDTH    = 20,
    parameter int TEX_HEIGHT   = 12,
    parameter int FRAME_WIDTH  = 3,
    // texture_band_multiplexer: object i owns the rows [BAND_LO + i*BAND_H, BAND_LO + (i+1)*BAND_H)
    parameter int BAND_LO      = 40,
    parameter int BAND_H       = 20
) (
    input  logic                                   clk,
    input  logic                                   rst,

    input  logic [SCREEN_COORD_WIDTH-1:0]          px,
    input  logic [SCREEN_COORD_WIDTH-1:0]          py,

    // object 0 in the least significant slice
    input  logic [OBJECT_COUNT*COORD_WIDTH-1:0]    txs,
    input  logic [OBJECT_COUNT*COORD_WIDTH-1:0]    tys,
    input  logic [OBJECT_COUNT*FRAME_WIDTH-1:0]    frames,

    output logic [3*SCREEN_COORD_WIDTH-1:0]        o_px,
    output logic [3*SCREEN_COORD_WIDTH-1:0]        o_py,
    output logic [3*COORD_WIDTH-1:0]               o_tx,
    output logic [3*COORD_WIDTH-1:0]               o_ty,
    output logic [3*FRAME_WIDTH-1:0]               o_frame,
    output logic [2:0]                             o_valid,

    // texture_band_multiplexer
    output logic [SCREEN_COORD_WIDTH-1:0]          b_o_px,
    output logic [SCREEN_COORD_WIDTH-1:0]          b_o_py,
    output logic [COORD_WIDTH-1:0]                 b_o_tx,
    output logic [COORD_WIDTH-1:0]                 b_o_ty,
    output logic [FRAME_WIDTH-1:0]                 b_o_frame,
    output logic                                   b_o_valid,

    // dino_pkg constants and parameters, so the testbench needs no copy of them
    output logic [7:0]                             dbg_coord_width,
    output logic [7:0]                             dbg_screen_coord_width,
    output logic [7:0]                             dbg_frac_width,
    output logic [7:0]                             dbg_object_count,
    output logic [7:0]                             dbg_frame_width,
    output logic [7:0]                             dbg_tex_width,
    output logic [7:0]                             dbg_tex_height,
    output logic [7:0]                             dbg_band_lo,
    output logic [7:0]                             dbg_band_h
);

    logic [OBJECT_COUNT-1:0][COORD_WIDTH-1:0] txs_arr;
    logic [OBJECT_COUNT-1:0][COORD_WIDTH-1:0] tys_arr;
    logic [OBJECT_COUNT-1:0][FRAME_WIDTH-1:0] frames_arr;

    assign txs_arr    = txs;
    assign tys_arr    = tys;
    assign frames_arr = frames;

    for (genvar m = 0; m < 3; m++) begin : g_mode
        logic [SCREEN_COORD_WIDTH-1:0] m_px, m_py;
        logic [COORD_WIDTH-1:0]        m_tx, m_ty;
        logic [FRAME_WIDTH-1:0]        m_frame;
        logic                          m_valid;

        texture_multiplexer #(
            .OBJECT_COUNT   (OBJECT_COUNT),
            .TEX_WIDTH      (TEX_WIDTH),
            .TEX_HEIGHT     (TEX_HEIGHT),
            .FRAME_WIDTH    (FRAME_WIDTH),
            .INTERSECT_MODE (m)
        ) u_dut (
            .i_clk    (clk),
            .i_rst    (rst),
            .i_px     (px),
            .i_py     (py),
            .i_txs    (txs_arr),
            .i_tys    (tys_arr),
            .i_frames (frames_arr),
            .o_px     (m_px),
            .o_py     (m_py),
            .o_tx     (m_tx),
            .o_ty     (m_ty),
            .o_frame  (m_frame),
            .o_valid  (m_valid)
        );

        assign o_px   [m*SCREEN_COORD_WIDTH +: SCREEN_COORD_WIDTH] = m_px;
        assign o_py   [m*SCREEN_COORD_WIDTH +: SCREEN_COORD_WIDTH] = m_py;
        assign o_tx   [m*COORD_WIDTH        +: COORD_WIDTH]        = m_tx;
        assign o_ty   [m*COORD_WIDTH        +: COORD_WIDTH]        = m_ty;
        assign o_frame[m*FRAME_WIDTH        +: FRAME_WIDTH]        = m_frame;
        assign o_valid[m]                                          = m_valid;
    end

    texture_band_multiplexer #(
        .OBJECT_COUNT (OBJECT_COUNT),
        .BAND_LO      (BAND_LO),
        .BAND_H       (BAND_H),
        .TEX_WIDTH    (TEX_WIDTH),
        .FRAME_WIDTH  (FRAME_WIDTH)
    ) u_band (
        .i_clk    (clk),
        .i_rst    (rst),
        .i_px     (px),
        .i_py     (py),
        .i_txs    (txs_arr),
        .i_tys    (tys_arr),
        .i_frames (frames_arr),
        .o_px     (b_o_px),
        .o_py     (b_o_py),
        .o_tx     (b_o_tx),
        .o_ty     (b_o_ty),
        .o_frame  (b_o_frame),
        .o_valid  (b_o_valid)
    );

    assign dbg_coord_width        = 8'(COORD_WIDTH);
    assign dbg_screen_coord_width = 8'(SCREEN_COORD_WIDTH);
    assign dbg_frac_width         = 8'(FRACTIONAL_PART_WIDTH);
    assign dbg_object_count       = 8'(OBJECT_COUNT);
    assign dbg_frame_width        = 8'(FRAME_WIDTH);
    assign dbg_tex_width          = 8'(TEX_WIDTH);
    assign dbg_tex_height         = 8'(TEX_HEIGHT);
    assign dbg_band_lo            = 8'(BAND_LO);
    assign dbg_band_h             = 8'(BAND_H);

endmodule

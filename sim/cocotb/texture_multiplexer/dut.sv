`timescale 1ns / 1ps

import dino_pkg::*;

// Thin wrapper around texture_multiplexer.
//
// The three INTERSECT_MODE variants (0 = AABB, 1 = vertical only, 2 = horizontal only) are instantiated
// side by side on the same inputs, so one build checks all of them. Every output port holds the three
// mode results concatenated, mode 0 in the least significant slice. No behaviour lives here.
module dut #(
    parameter int OBJECT_COUNT = 4,
    parameter int TEX_WIDTH    = 20,
    parameter int TEX_HEIGHT   = 12,
    parameter int FRAME_WIDTH  = 3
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

    // dino_pkg constants and parameters, so the testbench needs no copy of them
    output logic [7:0]                             dbg_coord_width,
    output logic [7:0]                             dbg_screen_coord_width,
    output logic [7:0]                             dbg_frac_width,
    output logic [7:0]                             dbg_object_count,
    output logic [7:0]                             dbg_frame_width,
    output logic [7:0]                             dbg_tex_width,
    output logic [7:0]                             dbg_tex_height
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

    assign dbg_coord_width        = 8'(COORD_WIDTH);
    assign dbg_screen_coord_width = 8'(SCREEN_COORD_WIDTH);
    assign dbg_frac_width         = 8'(FRACTIONAL_PART_WIDTH);
    assign dbg_object_count       = 8'(OBJECT_COUNT);
    assign dbg_frame_width        = 8'(FRAME_WIDTH);
    assign dbg_tex_width          = 8'(TEX_WIDTH);
    assign dbg_tex_height         = 8'(TEX_HEIGHT);

endmodule

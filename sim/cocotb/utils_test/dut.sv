`timescale 1ns / 1ps

// Single wrapper holding all the DUTs. They are independent blocks with no
// connections between them; the testbench exercises one group of ports at a
// time. Only wiring and constant exposure live here -- no behaviour.

import dino_pkg::*;

module dut #(
    // add_saturation, "sane" instance -- sweepable from test.json
    parameter int ADD_WIDTH = 8,
    parameter int ADD_MIN   = 0,
    parameter int ADD_MAX   = 200,
    // lcg_rand
    parameter int LCG_MULT  = 1664525,
    parameter int LCG_INCR  = 1013904223,
    parameter int LCG_INIT  = 1
) (
    input  logic                                  clk,
    input  logic                                  rst,          // active high

    // ---- aabb_test -------------------------------------------------------
    input  logic                                   i_valid,
    input  logic [COLLIDER_WIDTH-1:0]              i_first,
    input  logic [COLLIDER_WIDTH-1:0]              i_second,
    output logic                                   o_collide,

    // ---- rect_t layout probe: a constant rect_t with four distinguishable fields, so the
    //      testbench learns the field order of the package type
    output logic [COLLIDER_WIDTH-1:0]              o_rect_probe,

    // ---- add_saturation, parameterised instance --------------------------
    input  logic [ADD_WIDTH-1:0]                   i_a,
    input  logic [ADD_WIDTH-1:0]                   i_b,
    output logic [ADD_WIDTH-1:0]                   o_sum,

    // ---- add_saturation, fixed WIDTH=8 / MIN=10 / MAX=300 instance -------
    input  logic [7:0]                             i_a_t,
    input  logic [7:0]                             i_b_t,
    output logic [7:0]                             o_sum_trunc,

    // ---- lcg_rand --------------------------------------------------------
    input  logic                                   next,
    output logic [31:0]                            o_lcg_value,  // module output port
    output logic [31:0]                            o_lcg_seed,   // internal state (XMR)

    // ---- delayer: five instances on the same input, delays 0, 1, 2, 5 and 3 (with RESET_DATA = 0xA5) -----
    input  logic                                   dl_valid,
    input  logic [7:0]                             dl_data,
    output logic                                   dl_v0, dl_v1, dl_v2, dl_v5, dl_v3r,
    output logic [7:0]                             dl_d0, dl_d1, dl_d2, dl_d5, dl_d3r,

    // ---- num2dec: a:(WIDTH 16, 5 digits), b:(8, 3), c:(8, 2: the number does not fit), d:(1, 1) -----
    input  logic [15:0]                            n2d_a_num,
    output logic [19:0]                            n2d_a_dec,
    input  logic [7:0]                             n2d_b_num,
    output logic [11:0]                            n2d_b_dec,
    input  logic [7:0]                             n2d_c_num,
    output logic [7:0]                             n2d_c_dec,
    input  logic                                   n2d_d_num,
    output logic [3:0]                             n2d_d_dec,

    // ---- elaboration constants, so the testbench needs no hard-coded widths
    output logic [7:0]                             o_coord_width,
    output logic [15:0]                            o_collider_width,
    output logic [7:0]                             o_add_width,
    output logic [31:0]                            o_add_min,
    output logic [31:0]                            o_add_max,
    output logic [31:0]                            o_lcg_mult,
    output logic [31:0]                            o_lcg_incr,
    output logic [31:0]                            o_lcg_init
);

    assign o_coord_width    = 8'(COORD_WIDTH);
    assign o_collider_width = 16'(COLLIDER_WIDTH);
    assign o_add_width      = 8'(ADD_WIDTH);
    assign o_add_min        = 32'(ADD_MIN);
    assign o_add_max        = 32'(ADD_MAX);
    assign o_lcg_mult       = 32'(LCG_MULT);
    assign o_lcg_incr       = 32'(LCG_INCR);
    assign o_lcg_init       = 32'(LCG_INIT);

    aabb_test u_aabb (
        .i_clk     (clk),
        .i_rst     (rst),
        .i_valid   (i_valid),
        .i_first   (i_first),
        .i_second  (i_second),
        .o_collide (o_collide)
    );


    rect_t rect_probe;
    assign rect_probe   = '{min_x: COORD_WIDTH'(1), min_y: COORD_WIDTH'(2),
                            max_x: COORD_WIDTH'(4), max_y: COORD_WIDTH'(8)};
    assign o_rect_probe = rect_probe;

    add_saturation #(
        .WIDTH     (ADD_WIDTH),
        .MIN_VALUE (ADD_MIN),
        .MAX_VALUE (ADD_MAX)
    ) u_add (
        .i_a   (i_a),
        .i_b   (i_b),
        .o_sum (o_sum)
    );

    // Second instance pinned to parameters that expose the clamp-constant
    // truncation (300 does not fit in 8 bits) and the non-zero MIN_VALUE path.
    add_saturation #(
        .WIDTH     (8),
        .MIN_VALUE (10),
        .MAX_VALUE (300)
    ) u_add_trunc (
        .i_a   (i_a_t),
        .i_b   (i_b_t),
        .o_sum (o_sum_trunc)
    );

    lcg_rand #(
        .MULT (LCG_MULT),
        .INCR (LCG_INCR),
        .INIT (LCG_INIT)
    ) u_lcg (
        .i_clk   (clk),
        .i_rst   (rst),
        .i_next  (next),
        .o_value (o_lcg_value)
    );

    // lcg_rand never drives `value`, so the state is read out hierarchically
    // to allow the sequence itself to be checked despite the broken port.
    assign o_lcg_seed = u_lcg.seed;

    // ---- delayer ---------------------------------------------------------
    delayer #(.CLOCKS(0), .WIDTH(8)) u_dl0 (
        .i_clk(clk), .i_rst(rst), .i_valid(dl_valid), .i_data(dl_data), .o_valid(dl_v0), .o_data(dl_d0));
    delayer #(.CLOCKS(1), .WIDTH(8)) u_dl1 (
        .i_clk(clk), .i_rst(rst), .i_valid(dl_valid), .i_data(dl_data), .o_valid(dl_v1), .o_data(dl_d1));
    delayer #(.CLOCKS(2), .WIDTH(8)) u_dl2 (
        .i_clk(clk), .i_rst(rst), .i_valid(dl_valid), .i_data(dl_data), .o_valid(dl_v2), .o_data(dl_d2));
    delayer #(.CLOCKS(5), .WIDTH(8)) u_dl5 (
        .i_clk(clk), .i_rst(rst), .i_valid(dl_valid), .i_data(dl_data), .o_valid(dl_v5), .o_data(dl_d5));
    delayer #(.CLOCKS(3), .WIDTH(8), .RESET_DATA(8'hA5)) u_dl3r (
        .i_clk(clk), .i_rst(rst), .i_valid(dl_valid), .i_data(dl_data), .o_valid(dl_v3r), .o_data(dl_d3r));

    // ---- num2dec ---------------------------------------------------------
    num2dec #(.WIDTH(16), .DEC_COUNT(5)) u_n2d_a (
        .i_clk(clk), .i_rst(rst), .i_number(n2d_a_num), .o_decimals(n2d_a_dec));
    num2dec #(.WIDTH(8),  .DEC_COUNT(3)) u_n2d_b (
        .i_clk(clk), .i_rst(rst), .i_number(n2d_b_num), .o_decimals(n2d_b_dec));
    num2dec #(.WIDTH(8),  .DEC_COUNT(2)) u_n2d_c (
        .i_clk(clk), .i_rst(rst), .i_number(n2d_c_num), .o_decimals(n2d_c_dec));
    num2dec #(.WIDTH(1),  .DEC_COUNT(1)) u_n2d_d (
        .i_clk(clk), .i_rst(rst), .i_number(n2d_d_num), .o_decimals(n2d_d_dec));

endmodule
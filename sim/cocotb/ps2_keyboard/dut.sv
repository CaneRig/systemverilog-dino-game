`timescale 1ns / 1ps

import dino_pkg::*;

// Wrapper for the PS/2 chain, concrete parameters and flat ports, no behaviour:
//   * ps2_keyboard         (driver + key parser) -> key_jump / key_duck / key_pause
//   * ps2_keyboard_driver  (the byte receiver on its own, to test the driver directly)
// both listen to the same ps2_clk / ps2_data pins.
module dut #(
    parameter int CLOCK_FREQ        = 10_000_000,   // Hz of `clk`, the testbench reads CLOCK_FREQ from the environment
    parameter bit SCAN_CODE_1_LEVEL = 1'b1,         // level of scan_code that selects scan code 1
    parameter int TRCN_ID_WIDTH     = 2,
    parameter int DEBOUNCE_US       = 2,
    parameter int TIMEOUT_US        = 200
) (
    input  logic                       clk,
    input  logic                       rst,

    input  logic                       ps2_clk,
    input  logic                       ps2_data,

    // ---- ps2_keyboard
    input  logic                       scan_code,
    output logic                       key_jump,
    output logic                       key_duck,
    output logic                       key_pause,

    // ---- ps2_keyboard_driver
    output logic                       trcn_done,
    output logic                       valid,
    output logic [TRCN_ID_WIDTH-1:0]   id,
    output logic [7:0]                 data,

    // white-box probes of the driver
    output logic [3:0]                 dbg_bit_counter,
    output logic [31:0]                dbg_debounce_ticks,
    output logic [31:0]                dbg_timeout_ticks
);
    ps2_keyboard #(
        .TRCN_ID_WIDTH     (TRCN_ID_WIDTH),
        .CLOCK_FREQ        (CLOCK_FREQ),
        .DEBOUNCE_US       (DEBOUNCE_US),
        .TIMEOUT_US        (TIMEOUT_US),
        .SCAN_CODE_1_LEVEL (SCAN_CODE_1_LEVEL)
    ) u_keyboard (
        .i_clk       (clk),
        .i_rst       (rst),
        .i_ps2_clk   (ps2_clk),
        .i_ps2_data  (ps2_data),
        .i_scan_code (scan_code),
        .o_key_jump  (key_jump),
        .o_key_duck  (key_duck),
        .o_key_pause (key_pause)
    );

    ps2_keyboard_driver #(
        .TRCN_ID_WIDTH (TRCN_ID_WIDTH),
        .CLOCK_FREQ    (CLOCK_FREQ),
        .DEBOUNCE_US   (DEBOUNCE_US),
        .TIMEOUT_US    (TIMEOUT_US)
    ) u_driver (
        .i_clk           (clk),
        .i_rst           (rst),
        .i_ps2_clk       (ps2_clk),
        .i_ps2_data      (ps2_data),
        .o_ps2_trcn_done (trcn_done),
        .o_ps2_valid     (valid),
        .o_ps2_id        (id),
        .o_ps2_data      (data)
    );

    assign dbg_bit_counter    = u_driver.data_counter;
    assign dbg_debounce_ticks = 32'(u_driver.DEBOUNCE_TICKS);
    assign dbg_timeout_ticks  = 32'(u_driver.TIMEOUT_TICKS);
endmodule

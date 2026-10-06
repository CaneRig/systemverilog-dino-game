`timescale 1ns / 1ps

import dino_pkg::*;

// Wrapper for the audio blocks, no behaviour:
//   six waveform generators (square / triangle at 64, 512, 777 Hz) sharing one `next`
//   strobe, the sound_generator (its own sample timer) and game_audio (sound_generator
//   -> audio_band_filter). Both sound blocks get the same play_* pulses.
module dut (
    input  logic clk,
    input  logic rst,

    input  logic next,                  // sample strobe of the raw generators

    input  logic play_press,
    input  logic play_hit,
    input  logic play_reached,
    input  logic play_pause,

    output logic signed [AU_SAMPLE_WIDTH-1:0] sq64,
    output logic signed [AU_SAMPLE_WIDTH-1:0] sq512,
    output logic signed [AU_SAMPLE_WIDTH-1:0] sq777,
    output logic signed [AU_SAMPLE_WIDTH-1:0] tri64,
    output logic signed [AU_SAMPLE_WIDTH-1:0] tri512,
    output logic signed [AU_SAMPLE_WIDTH-1:0] tri777,

    output logic signed [AU_SAMPLE_WIDTH-1:0] sg_sample,
    output logic                              sg_next,

    output logic signed [AU_SAMPLE_WIDTH-1:0] ga_sample,
    output logic                              ga_valid,

    // audio_band_filter on its own, driven directly by the testbench
    input  logic                              flt_i_valid,
    input  logic signed [AU_SAMPLE_WIDTH-1:0] flt_i_sample,
    output logic                              flt_o_valid,
    output logic signed [AU_SAMPLE_WIDTH-1:0] flt_o_sample
);
    localparam int VOL = 1 << AU_SAMPLE_FRACT_WIDTH;

    signal_square_generator   #(.FREQ(64),  .VOLUME(VOL)) u_sq64   (.i_clk(clk), .i_rst(rst), .i_next(next), .o_sample(sq64));
    signal_square_generator   #(.FREQ(512), .VOLUME(VOL)) u_sq512  (.i_clk(clk), .i_rst(rst), .i_next(next), .o_sample(sq512));
    signal_square_generator   #(.FREQ(777), .VOLUME(VOL)) u_sq777  (.i_clk(clk), .i_rst(rst), .i_next(next), .o_sample(sq777));
    signal_triangle_generator #(.FREQ(64),  .VOLUME(VOL)) u_tri64  (.i_clk(clk), .i_rst(rst), .i_next(next), .o_sample(tri64));
    signal_triangle_generator #(.FREQ(512), .VOLUME(VOL)) u_tri512 (.i_clk(clk), .i_rst(rst), .i_next(next), .o_sample(tri512));
    signal_triangle_generator #(.FREQ(777), .VOLUME(VOL)) u_tri777 (.i_clk(clk), .i_rst(rst), .i_next(next), .o_sample(tri777));

    sound_generator u_sound_gen (
        .i_clk(clk), .i_rst(rst),
        .i_play_press(play_press), .i_play_hit(play_hit), .i_play_reached(play_reached), .i_play_pause(play_pause),
        .o_sample(sg_sample), .o_next(sg_next)
    );

    game_audio u_game_audio (
        .i_clk(clk), .i_rst(rst),
        .i_play_press(play_press), .i_play_hit(play_hit), .i_play_reached(play_reached), .i_play_pause(play_pause),
        .o_valid(ga_valid), .o_sample(ga_sample)
    );

    audio_band_filter u_filter (
        .i_clk(clk), .i_rst(rst),
        .i_valid(flt_i_valid), .i_sample(flt_i_sample),
        .o_valid(flt_o_valid), .o_sample(flt_o_sample)
    );
endmodule

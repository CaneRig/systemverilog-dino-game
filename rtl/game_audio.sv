import dino_pkg::*;

// =============================================================================
// Game audio: `sound_generator` -> `audio_band_filter`.
// A one clock pulse on `i_play_press` / `i_play_hit` / `i_play_reached` / `i_play_pause` (re)starts that sound,
// the mixed sound goes through the band-pass filter and comes out as the stream `o_sample`.
//
// - `o_valid` is high for one clock per sample, `SAMPLE_RATE` samples per second.
// - `o_sample` is signed fixed point with `AU_SAMPLE_FRACT_WIDTH` fractional bits.
// - the generator output is registered once before the filter, so `o_valid` follows the generator's strobe by 1 + `LATENCY` of `audio_band_filter` clocks.
// - the sounds can overlap, they are simply added.
//
// Corner cases:
// - `o_sample` is only meaningful while `o_valid` is high.
// - `SAMPLE_RATE` must match the rate the filter was generated for (`scripts/gen_audio_filter.py`), otherwise the filter reports it at elaboration.
// - while no sound plays the output is silence (0).
// =============================================================================

module game_audio #(
    parameter int SAMPLE_RATE = AU_SAMPLE_RATE
) (
    input  logic i_clk,
    input  logic i_rst,

    input  logic i_play_press,
    input  logic i_play_hit,
    input  logic i_play_reached,
    input  logic i_play_pause,

    output logic                              o_valid,
    output logic signed [AU_SAMPLE_WIDTH-1:0] o_sample 
);
    // ----------------------------------------------------------------- //
    // Register logic & sync
    // ----------------------------------------------------------------- //
    

    logic signed [AU_SAMPLE_WIDTH-1:0] raw_sample;
    logic                              raw_next;

    logic signed [AU_SAMPLE_WIDTH-1:0] raw_sample_next;
    logic                              raw_next_next;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            raw_sample <= '0;
            raw_next <= '0;
        end else begin
            raw_next <= raw_next_next;
            raw_sample <= raw_sample_next;
        end
    end

    // ----------------------------------------------------------------- //
    // Generate sound
    // ----------------------------------------------------------------- //


    sound_generator #(
        .TARGET_FS(SAMPLE_RATE)
    ) u_sound_gen (
        .i_clk          (i_clk),
        .i_rst          (i_rst),

        .i_play_press   (i_play_press),
        .i_play_hit     (i_play_hit),
        .i_play_reached (i_play_reached),
        .i_play_pause   (i_play_pause),

        .o_sample       (raw_sample_next),
        .o_next         (raw_next_next)
    );

    // ----------------------------------------------------------------- //
    // Apply lo-pas filter
    // ----------------------------------------------------------------- //

    audio_band_filter #(
        .SAMPLE_RATE(SAMPLE_RATE)
    ) u_filter (
        .i_clk    (i_clk),
        .i_rst    (i_rst),

        .i_valid  (raw_next),
        .i_sample (raw_sample),

        .o_valid  (o_valid),
        .o_sample (o_sample)
    );
endmodule

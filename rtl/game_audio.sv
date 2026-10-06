import dino_pkg::*;

// Game audio: sound_generator -> audio_band_filter.
// Each i_play_* is a one-clock pulse that (re)starts that sound. o_valid pulses once per
// output sample (AU_SAMPLE_RATE per second); o_sample is signed Q.AU_SAMPLE_FRACT_WIDTH.
// Latency from the sample strobe of the generator to the filtered sample: 2 clocks.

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

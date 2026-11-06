import dino_pkg::*;

// =============================================================================
// PWM output for the audio: turns the signed sample `i_sample` into a PWM wave on `o_sample`, to be low-pass filtered outside (RC).
// The PWM counter is `PWM_WIDTH` bits wide and free-runs, so the PWM carrier is `CLOCK_FREQ / 2**PWM_WIDTH` and its resolution is `PWM_WIDTH` bits.
//
// - `i_sample` is signed fixed point with `SAMPLE_FRACT_WIDTH` fractional bits, `+-1.0` is the full scale of the output.
// - 0 gives a 50 % duty, `+1.0` almost 100 %, `-1.0` 0 %.
// - the duty is taken from `i_sample` once per PWM period, so `i_sample` can change at any time (it may be a stream with a sample rate of its own).
// - the output is registered (one clock of latency).
//
// Corner cases:
// - a sample outside of `+-1.0` is clamped to the full scale.
// - the duty never reaches exactly 100 %: at least one clock per period is low.
// - the PWM carrier is below the sample rate of the audio when the resolution is high, use a lower `PWM_WIDTH` then.
// - assertions fire at elaboration if the carrier is below 40 kHz (audible) or `PWM_WIDTH` is less than 2.
// =============================================================================

module audio_pwm_output #(
    parameter int SAMPLE_WIDTH        = AU_SAMPLE_WIDTH,
    parameter int SAMPLE_FRACT_WIDTH  = AU_SAMPLE_FRACT_WIDTH,
    parameter int PWM_WIDTH           = 8,
    parameter int CLOCK_FREQ          = CLOCK_HS
) (
    input i_clk,
    input i_rst,

    input logic signed[SAMPLE_WIDTH-1: 0] i_sample,

    output logic o_sample
);
    localparam int CARRIER_HZ = CLOCK_FREQ / (1 << PWM_WIDTH);

    initial begin
        assert (PWM_WIDTH >= 2)
            else $error("audio_pwm_output: PWM_WIDTH (%0d) must be at least 2", PWM_WIDTH);
        assert (CARRIER_HZ >= 40_000)
            else $error("audio_pwm_output: the PWM carrier (%0d Hz = %0d Hz / 2**%0d) is audible, it must be at least 40 kHz",
                        CARRIER_HZ, CLOCK_FREQ, PWM_WIDTH);
    end

    // ----------------------------------------------------------------- //
    // PWM counter, the period starts when it wraps
    // ----------------------------------------------------------------- //
    logic[PWM_WIDTH-1: 0] pwm_counter;
    logic                 period_end;

    assign period_end = &pwm_counter;     // the last count of the period

    always_ff @(posedge i_clk) begin
        if(i_rst)
            pwm_counter <= '0;
        else
            pwm_counter <= pwm_counter + 1'b1;
    end

    // ----------------------------------------------------------------- //
    // Sample -> duty: scale the full scale (+-1.0) to +-2**(PWM_WIDTH-1), clamp, make unsigned
    // ----------------------------------------------------------------- //
    localparam int SCALED_WIDTH = SAMPLE_WIDTH + PWM_WIDTH + 1;
    localparam logic signed[SCALED_WIDTH-1: 0] HALF = SCALED_WIDTH'(1) <<< (PWM_WIDTH - 1);

    logic signed[SCALED_WIDTH-1: 0] sample_ext;
    logic signed[SCALED_WIDTH-1: 0] scaled;
    logic signed[SCALED_WIDTH-1: 0] clamped;
    
    logic[PWM_WIDTH-1: 0] duty_next;
    logic[PWM_WIDTH-1: 0] duty;

    always_comb begin
        sample_ext = SCALED_WIDTH'(i_sample);
        scaled     = (sample_ext <<< (PWM_WIDTH - 1)) >>> SAMPLE_FRACT_WIDTH;

        if (scaled > HALF - 1)      clamped = HALF - 1;
        else if (scaled < -HALF)    clamped = -HALF;
        else                        clamped = scaled;

        duty_next = PWM_WIDTH'(clamped + HALF);     // signed -> unsigned: 0 is the middle
    end

    always_ff @(posedge i_clk) begin
        if(i_rst)
            duty <= PWM_WIDTH'(HALF);               // silence
        else if(period_end)
            duty <= duty_next;
    end

    // ----------------------------------------------------------------- //
    // Output
    // ----------------------------------------------------------------- //
    always_ff @(posedge i_clk) begin
        if(i_rst)
            o_sample <= 1'b0;
        else
            o_sample <= pwm_counter < duty;
    end

endmodule

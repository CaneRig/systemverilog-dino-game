import dino_pkg::*;

// =============================================================================
// `signal_triangle_generator.sv`
//
// Triangle-wave sample generator with frequency `FREQ` and peak amplitude `VOLUME`, sampled at `TARGET_FS`.
// A new sample is produced each time `i_next` is high, and the output ramps linearly between `+VOLUME` and `-VOLUME`.
//
// - starts at `+VOLUME` after reset and falls to `-VOLUME` over half a period, then rises back.
// - `o_sample` holds its value while `i_next` is low.
//
// Corner cases:
// - reset clears `o_sample` to zero until the first `i_next`.
// - the half period is rounded to a whole number of samples, so the real frequency can deviate from `FREQ`.
// - an assertion fires at elaboration if `FREQ` is not in `(0, TARGET_FS / 2]`, or if `VOLUME` does not fit a signed sample.
// =============================================================================

module signal_triangle_generator #(
    parameter int TARGET_FS = AU_SAMPLE_RATE,
    parameter int FREQ      = 100,
    parameter int VOLUME    = 2 ** AU_SAMPLE_FRACT_WIDTH
) (
    input  logic i_clk,
    input  logic i_rst,

    input  logic i_next,

    output logic signed [AU_SAMPLE_WIDTH-1: 0] o_sample
);
    localparam int HALF_PERIOD   = (TARGET_FS + FREQ) / (2 * FREQ);     // rounded, samples
    localparam int COUNTER_WIDTH = $clog2(HALF_PERIOD) > 0 ? $clog2(HALF_PERIOD) : 1;

    localparam int      STEP_FRAC = 16;
    localparam longint  STEP      = ((longint'(2 * VOLUME) << STEP_FRAC) + HALF_PERIOD / 2) / HALF_PERIOD;

    initial begin
        assert (FREQ > 0 && HALF_PERIOD >= 1)
            else $error("signal_triangle_generator: FREQ (%0d) must be in (0, TARGET_FS / 2 (%0d)]", FREQ, TARGET_FS / 2);
        assert (VOLUME >= 0 && VOLUME < 2 ** (AU_SAMPLE_WIDTH - 1))
            else $error("signal_triangle_generator: VOLUME (%0d) does not fit a signed %0d bit sample", VOLUME, AU_SAMPLE_WIDTH);
    end

    logic [COUNTER_WIDTH-1: 0] counter;     // samples already output on the current slope
    logic                      rising;

    // distance travelled from the start of the slope, 0 .. 2 * VOLUME
    logic signed [AU_SAMPLE_WIDTH+1: 0] travelled;
    assign travelled = (AU_SAMPLE_WIDTH+2)'(((longint'(counter) * STEP) + (longint'(1) << (STEP_FRAC - 1))) >>> STEP_FRAC);

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            counter  <= '0;
            rising   <= 1'b0;
            o_sample <= '0;
        end else if (i_next) begin
            o_sample <= rising ? AU_SAMPLE_WIDTH'(travelled - VOLUME)
                               : AU_SAMPLE_WIDTH'(VOLUME - travelled);

            if (counter == COUNTER_WIDTH'(HALF_PERIOD - 1)) begin
                counter <= '0;
                rising  <= ~rising;
            end else begin
                counter <= counter + COUNTER_WIDTH'(1);
            end
        end
    end
endmodule

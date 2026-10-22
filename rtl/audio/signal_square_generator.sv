import dino_pkg::*;

// =============================================================================
// `signal_square_generator.sv`
//
// Square-wave sample generator with frequency `FREQ` and amplitude `VOLUME`, sampled at `TARGET_FS`.
// A new sample is produced each time `i_next` is high, and the sign flips every half period of `FREQ`.
//
// - starts at `-VOLUME` after reset, then alternates between `+VOLUME` and `-VOLUME`.
// - `o_sample` holds its value while `i_next` is low.
//
// Corner cases:
// - reset clears `o_sample` to zero until the first `i_next`.
// - the half period is rounded to a whole number of samples, so the real frequency can deviate from `FREQ`.
// - an assertion fires at elaboration if `FREQ` is not in `(0, TARGET_FS / 2]`, or if `VOLUME` does not fit a signed sample.
// =============================================================================

module signal_square_generator #(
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

    initial begin
        assert (FREQ > 0 && HALF_PERIOD >= 1)
            else $error("signal_square_generator: FREQ (%0d) must be in (0, TARGET_FS / 2 (%0d)]", FREQ, TARGET_FS / 2);
        assert (VOLUME >= 0 && VOLUME < 2 ** (AU_SAMPLE_WIDTH - 1))
            else $error("signal_square_generator: VOLUME (%0d) does not fit a signed %0d bit sample", VOLUME, AU_SAMPLE_WIDTH);
    end

    logic [COUNTER_WIDTH-1: 0] counter;     // samples already output at the current level
    logic                      high;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            counter  <= '0;
            high     <= 1'b0;
            o_sample <= '0;
        end else if (i_next) begin
            o_sample <= high ? AU_SAMPLE_WIDTH'(VOLUME) : -(AU_SAMPLE_WIDTH'(VOLUME));

            if (counter == COUNTER_WIDTH'(HALF_PERIOD - 1)) begin
                counter <= '0;
                high    <= ~high;
            end else begin
                counter <= counter + COUNTER_WIDTH'(1);
            end
        end
    end
endmodule

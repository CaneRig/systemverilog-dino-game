import dino_pkg::*;

// Triangle wave of ~FREQ Hz and amplitude +-VOLUME, one sample per `i_next` pulse
// (TARGET_FS pulses per second). Exactly symmetric: the falling and the rising slope last the
// same whole number of samples, HALF_PERIOD = round(TARGET_FS / (2 * FREQ)), in every period, so the
// real frequency is TARGET_FS / (2 * HALF_PERIOD) (the same as signal_square_generator's).
// Starts at +VOLUME, reaches -VOLUME exactly at half a period and +VOLUME again at the end.
// Latency: 1 clock after `i_next`.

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

    // Slope: 2 * VOLUME over HALF_PERIOD samples, in Q.STEP_FRAC. The level is computed from the
    // sample counter (not accumulated), so the rounding error does not grow along the slope.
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

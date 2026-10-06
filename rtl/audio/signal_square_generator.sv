import dino_pkg::*;

// Square wave of ~FREQ Hz and amplitude +-VOLUME, one sample per `i_next` pulse
// (TARGET_FS pulses per second). Exactly 50/50: the low and the high level last the same
// whole number of samples, HALF_PERIOD = round(TARGET_FS / (2 * FREQ)), in every period. So the
// real frequency is TARGET_FS / (2 * HALF_PERIOD) (e.g. 100.16 Hz for 100 Hz at 39062 Hz).
// Starts low. Latency: 1 clock after `i_next`.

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
            o_sample <= high ? AU_SAMPLE_WIDTH'(VOLUME) : -AU_SAMPLE_WIDTH'(VOLUME);

            if (counter == COUNTER_WIDTH'(HALF_PERIOD - 1)) begin
                counter <= '0;
                high    <= ~high;
            end else begin
                counter <= counter + COUNTER_WIDTH'(1);
            end
        end
    end
endmodule

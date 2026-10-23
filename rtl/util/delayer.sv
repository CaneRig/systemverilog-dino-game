// =============================================================================
// Delays a valid bit and a data word by `CLOCKS` clocks (a shift register).
//
// - `o_valid` / `o_data` are `i_valid` / `i_data` of `CLOCKS` clocks ago.
// - with `CLOCKS = 0` it is just wires.
//
// Corner cases:
// - the first `CLOCKS` clocks after reset the outputs are `0` for the valid bit and `RESET_DATA` for the data.
// - an assertion fires at elaboration if `CLOCKS` is negative.
// =============================================================================

module delayer #(
    parameter int                CLOCKS     = 2,
    parameter int                WIDTH      = 1,
    parameter logic[WIDTH-1: 0]  RESET_DATA = '0
) (
    input i_clk,
    input i_rst,

    input               i_valid,
    input[WIDTH-1: 0]   i_data,

    output              o_valid,
    output[WIDTH-1: 0]  o_data
);
    initial assert (CLOCKS >= 0)
        else $error("delayer: CLOCKS (%0d) must not be negative", CLOCKS);

    generate
        if (CLOCKS == 0) begin : gen_wires
            assign o_valid = i_valid;
            assign o_data  = i_data;
        end else begin : gen_shift
            logic[CLOCKS-1: 0]              valid_sr;
            logic[CLOCKS-1: 0][WIDTH-1: 0]  data_sr;

            always_ff @(posedge i_clk) begin
                if(i_rst) begin
                    valid_sr <= '0;
                    for (int k = 0; k < CLOCKS; k++) data_sr[k] <= RESET_DATA;
                end else begin
                    valid_sr[0] <= i_valid;
                    data_sr [0] <= i_data;
                    for (int k = 1; k < CLOCKS; k++) begin
                        valid_sr[k] <= valid_sr[k-1];
                        data_sr [k] <= data_sr [k-1];
                    end
                end
            end

            assign o_valid = valid_sr[CLOCKS-1];
            assign o_data  = data_sr [CLOCKS-1];
        end
    endgenerate

endmodule

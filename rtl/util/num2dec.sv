// =============================================================================
// This module implements the Double Dabble algorithm that will split `i_number` to the
// decimals in `o_decimals` where each 4 bits hold one decimal digit (`o_decimals[0]` is the least significant one).
// Algorithm starts the conversion if i_number differs from last remembered value.
// When new number is arrived, the module blocks for `WIDTH` clocks and then update output.
//
// - the conversion takes `WIDTH + 2` clocks from the clock edge at which a new `i_number` is first seen:
//   1 clock to remember it, `WIDTH` clocks of shifts, 1 clock to present the result.
// - `o_decimals` is registered and holds the previous result during the conversion, it changes only once, at the end.
// - if `i_number` changes during the conversion, the running conversion is finished first (its result is presented),
//   then the new value is converted.
// - after reset `o_decimals` is 0, which is the result for `i_number` = 0 (no conversion is run for it).
//
// Corner cases:
// - a number that does not fit into `DEC_COUNT` digits is shown modulo `10**DEC_COUNT` (the higher digits are dropped).
// =============================================================================

module num2dec #(
    parameter int WIDTH     = 8,
    parameter int DEC_COUNT = 3
) (
    input             i_clk,
    input             i_rst,
    input[WIDTH-1: 0] i_number,

    output logic[DEC_COUNT-1: 0][3: 0] o_decimals
);
    typedef enum logic[1: 0] { IDLE, FEED, PRESENT} state_t;

    localparam BCD_WIDTH        = DEC_COUNT * 4;
    localparam COUNTER_WIDTH    = $clog2(WIDTH + 1);

    initial begin
        assert (WIDTH >= 1)
            else $error("num2dec: WIDTH (%0d) must be at least 1", WIDTH);
        assert (DEC_COUNT >= 1)
            else $error("num2dec: DEC_COUNT (%0d) must be at least 1", DEC_COUNT);
    end

    // ------------------------------------------------------------------ //
    // Important wires
    // ------------------------------------------------------------------ //
    logic[BCD_WIDTH-1: 0] reg_bcd;
    logic[WIDTH    -1: 0] reg_original;

    logic[BCD_WIDTH-1: 0] reg_bcd_next;
    logic[WIDTH    -1: 0] reg_original_next;

    logic[DEC_COUNT-1: 0][3: 0] decimals_next;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            reg_bcd      <= '0;
            reg_original <= '0;
            o_decimals   <= '0;
        end else begin
            reg_bcd      <= reg_bcd_next;
            reg_original <= reg_original_next;
            o_decimals   <= decimals_next;
        end
    end

    // ------------------------------------------------------------------ //
    // Double Dabble
    // Before every shift each digit that is more than 4 gets +3 (so that the shift carries it into the next digit)
    // ------------------------------------------------------------------ //
    logic[BCD_WIDTH         - 1: 0] dd_correction;
    logic[WIDTH + BCD_WIDTH - 1: 0] double_dabble_out;

    always_comb begin
        for (int i = 0; i < BCD_WIDTH; i += 4) begin
            if(reg_bcd[i +: 4] > 4'd4)
                dd_correction[i +: 4] = reg_bcd[i +: 4] + 4'd3;
            else
                dd_correction[i +: 4] = reg_bcd[i +: 4];
        end

        double_dabble_out = {dd_correction, reg_original};
    end

    // ------------------------------------------------------------------ //
    // FSM logic
    // ------------------------------------------------------------------ //
    logic[WIDTH        -1: 0]   last_number;
    logic[COUNTER_WIDTH-1: 0]   iteration_counter; // counter for double dabble
    state_t                     fsm_state;

    logic[WIDTH        -1: 0]   last_number_next;
    state_t                     fsm_state_next;
    logic[COUNTER_WIDTH-1: 0]   iteration_counter_next;

    always_comb begin
        fsm_state_next         = fsm_state;
        iteration_counter_next = '0;
        last_number_next       = last_number;

        reg_bcd_next        = reg_bcd;
        reg_original_next   = reg_original;
        decimals_next       = o_decimals;

        case (fsm_state)
            IDLE: begin
                if(last_number != i_number) begin
                    fsm_state_next      = FEED;
                    reg_bcd_next        = '0;
                    reg_original_next   = i_number;
                    last_number_next    = i_number;
                end
            end
            FEED: begin
                // the shift: the top bit of the original moves into the lowest bit of the bcd
                {reg_bcd_next, reg_original_next} = double_dabble_out << 1;
                iteration_counter_next            = iteration_counter + 1'b1;

                if(iteration_counter_next == COUNTER_WIDTH'(WIDTH)) begin
                    fsm_state_next = PRESENT;
                end
            end
            PRESENT: begin
                decimals_next  = reg_bcd;
                fsm_state_next = IDLE;
            end
            default: begin
                fsm_state_next = IDLE;
            end
        endcase
    end

    always_ff @( posedge i_clk ) begin
        if(i_rst) begin
            fsm_state         <= IDLE;
            last_number       <= '0;
            iteration_counter <= '0;
        end else begin
            fsm_state         <= fsm_state_next;
            last_number       <= last_number_next;
            iteration_counter <= iteration_counter_next;
        end
    end

endmodule

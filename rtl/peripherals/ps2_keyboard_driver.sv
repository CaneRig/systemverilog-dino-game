import dino_pkg::*;

// =============================================================================
// PS/2 receiver: turns the 11 bit frames of a PS/2 device
// {start (0) | D0 .. D7 (LSB first) | odd parity | stop (1)}
// into bytes. The device drives the clock (10 .. 16.7 kHz) and changes the data while the clock is
// high; the data is valid on the falling edge of the clock.
//
// Every time that depends on i_clk is calculated from CLOCK_FREQ, so the module works at any
// system clock:
//   * DEBOUNCE_US: a PS/2 line must be stable this long to be believed (glitch filter on both lines)
//   * TIMEOUT_US : no clock edge for this long in the middle of a frame -> the frame is dropped and
//                  the receiver waits for a new start bit. The PS/2 clock is never high longer than
//                  50 us inside a frame, so 200 us is safe and still far below the gap between frames.
//
// Outputs (one frame -> one clock-wide o_ps2_trcn_done):
//   o_ps2_trcn_done  a whole frame was received
//   o_ps2_valid      ... and it was correct (start, stop, parity); o_ps2_data / o_ps2_id changed
//   o_ps2_id         counts the correct frames (wraps)
//   o_ps2_data       the last correct byte
// =============================================================================
    
module ps2_keyboard_driver #(
    parameter int TRCN_ID_WIDTH = 2,
    parameter int CLOCK_FREQ    = CLOCK_HS,     // i_clk, Hz
    parameter int DEBOUNCE_US   = 2,
    parameter int TIMEOUT_US    = 200
) (
    input i_clk,
    input i_rst,

    input i_ps2_clk,
    input i_ps2_data,

    output logic                        o_ps2_trcn_done,
    output logic                        o_ps2_valid,
    output logic[TRCN_ID_WIDTH-1: 0]    o_ps2_id,
    output logic[7              : 0]    o_ps2_data
);
    localparam TRANSACTION_WIDTH = 11;
    localparam DATA_WIDTH        = 8;

    // clocks of i_clk per microsecond, rounded up
    function automatic int us_to_ticks(input int us);
        us_to_ticks = int'((longint'(CLOCK_FREQ) * us + 999_999) / 1_000_000);
    endfunction

    localparam DEBOUNCE_TICKS = us_to_ticks(DEBOUNCE_US);
    localparam TIMEOUT_TICKS  = us_to_ticks(TIMEOUT_US);
    localparam TIMEOUT_WIDTH  = $clog2(TIMEOUT_TICKS + 1);

    initial begin
        // the fastest PS/2 clock is 16.7 kHz (60 us period): a clock of at least 1 MHz gives >= 60
        // samples per period, which the synchroniser, the glitch filter and the edge detector need
        assert (CLOCK_FREQ >= 1_000_000)
            else $error("ps2_keyboard_driver: CLOCK_FREQ (%0d Hz) is too low to sample a 16.7 kHz PS/2 clock (>= 1 MHz)", CLOCK_FREQ);
        // both lines are delayed by the filter; the clock low phase can be as short as 30 us
        assert (DEBOUNCE_US <= 10)
            else $error("ps2_keyboard_driver: DEBOUNCE_US (%0d) is too long for the 30 us low phase of the PS/2 clock (<= 10)", DEBOUNCE_US);
        assert (TRCN_ID_WIDTH >= 1)
            else $error("ps2_keyboard_driver: TRCN_ID_WIDTH (%0d) must be at least 1", TRCN_ID_WIDTH);
        assert (DEBOUNCE_TICKS >= 1)
            else $error("ps2_keyboard_driver: DEBOUNCE_US (%0d) is below one clock of %0d Hz", DEBOUNCE_US, CLOCK_FREQ);
        assert (TIMEOUT_US > 100 && TIMEOUT_TICKS > 2 * DEBOUNCE_TICKS)
            else $error("ps2_keyboard_driver: TIMEOUT_US (%0d) must exceed the longest PS/2 clock period (100 us)", TIMEOUT_US);
    end

    // ----------------------------------------------------------------- //
    // Sync & debounce
    // ----------------------------------------------------------------- //
    logic ps2_clk_raw, ps2_data_raw;
    logic ps2_clk_prv;

    logic falling;

    sync_debouncer #(
        .DEBOUNCE_TICKS(DEBOUNCE_TICKS)
    ) u_sd_clk (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_sw(i_ps2_clk),
        .o_sw(ps2_clk_raw)
    );
    sync_debouncer #(
        .DEBOUNCE_TICKS(DEBOUNCE_TICKS)
    ) u_sd_data (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_sw(i_ps2_data),
        .o_sw(ps2_data_raw)
    );

    // The debouncer resets to 0, so the previous level resets to 0 too: no edge right after reset
    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            ps2_clk_prv <= '0;
        end else begin
            ps2_clk_prv <= ps2_clk_raw;
        end
    end

    assign falling = (ps2_clk_prv & ~ps2_clk_raw);

    // ----------------------------------------------------------------- //
    // Time since the last clock edge: a frame that stalls is dropped
    // ----------------------------------------------------------------- //
    logic[TIMEOUT_WIDTH-1: 0] idle_cnt;
    logic                     idle_timeout;

    assign idle_timeout = idle_cnt == TIMEOUT_WIDTH'(TIMEOUT_TICKS);

    always_ff @(posedge i_clk) begin
        if(i_rst | falling)
            idle_cnt <= '0;
        else if(!idle_timeout)
            idle_cnt <= idle_cnt + 1'b1;
    end

    // ----------------------------------------------------------------- //
    // Shift register: the first bit received (start) travels to [0], the stop bit ends in [10]
    // ----------------------------------------------------------------- //
    localparam int DATA_COUNTER_WIDTH = $clog2(TRANSACTION_WIDTH + 1);

    logic[TRANSACTION_WIDTH -1: 0] data_shift;
    logic[DATA_COUNTER_WIDTH-1: 0] data_counter;
    logic                          trcn_end;

    // the frame is complete one clock after its 11th falling edge, for exactly one clock
    assign trcn_end = data_counter == DATA_COUNTER_WIDTH'(TRANSACTION_WIDTH);

    always_ff @(posedge i_clk) begin
        // idle_timeout is a level: it must not eat the falling edge that ends the idle time
        if(i_rst | trcn_end | (idle_timeout & ~falling)) begin
            data_counter    <= '0;
        end else if(falling) begin
            data_counter    <= data_counter + 1'b1;
        end

        if(i_rst) begin
            data_shift      <= '0;
        end else if(falling) begin
            data_shift      <= {ps2_data_raw, data_shift[TRANSACTION_WIDTH-1: 1]};
        end
    end

    // ----------------------------------------------------------------- //
    // Transformation logic
    // ----------------------------------------------------------------- //
    logic                   d_start;    // low  - at the begin of the transaction
    logic                   d_end;      // high - at the end of the transation
    logic                   d_parity;   // odd parity: the number of ones in data + parity is odd
    logic[DATA_WIDTH-1: 0]  d_data;
    logic                   error;

    always_comb begin
        // Parse the data wire
        d_start = data_shift[0];
        d_data  = data_shift[8:1];
        d_parity= data_shift[9];
        d_end   = data_shift[10];

        error = d_start | ~d_end | ~(^{d_data, d_parity});
    end

    // ----------------------------------------------------------------- //
    // Output
    // ----------------------------------------------------------------- //
    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            o_ps2_id        <= '0;
            o_ps2_data      <= '0;
            o_ps2_valid     <= '0;
            o_ps2_trcn_done <= '0;
        end else begin
            o_ps2_trcn_done <= trcn_end;
            o_ps2_valid     <= trcn_end & ~error;

            if(trcn_end & ~error) begin
                o_ps2_id    <= o_ps2_id + 1'b1;
                o_ps2_data  <= d_data;
            end
        end
    end

endmodule

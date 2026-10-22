import dino_pkg::*;

// =============================================================================
// `gametick_generator.sv`
//
// The game is targeted around 60FPS
//
// Divides `i_clk` by `CLOCK_HS / TARGET_GAMETICK_HZ` to produce the game tick pulse on `o_tick`, gated by `i_should_play`.
//
// - `o_tick` is high for one `i_clk` cycle each time the counter reaches `TICK_COUNTER_VALUE` while `i_should_play` is high.
// - The counter is cleared on reset and on every emitted tick, otherwise it increments every clock.
//
// Corner cases: 
// - when `i_should_play` is low the counter keeps free-running and wraps, so the tick phase is not preserved across a pause and the next tick fires on the first cycle where the counter equals `TICK_COUNTER_VALUE` with `i_should_play` high.
// =============================================================================

module gametick_generator
(
    input i_clk, 
    input i_rst,
    input i_should_play,

    output o_tick
);
    // ----------------------------------------------------------------- //
    // Parameters
    // ----------------------------------------------------------------- //
    localparam TICK_COUNTER_VALUE = CLOCK_HS / TARGET_GAMETICK_HZ;
    localparam TICK_COUNTER_WIDTH = $clog2(TICK_COUNTER_VALUE) + 1;

    // ----------------------------------------------------------------- //
    // Counter
    // ----------------------------------------------------------------- //
    logic tick;
    logic[TICK_COUNTER_WIDTH-1: 0] counter;

    always_ff @( posedge i_clk ) begin 
        if(i_rst | tick) begin
            counter <= '0;
        end else begin
            counter <= counter + (TICK_COUNTER_WIDTH)'(1); 
        end
    end

    // ----------------------------------------------------------------- //
    // Trigger tick
    // ----------------------------------------------------------------- //
    assign tick = (counter == (TICK_COUNTER_WIDTH)'(TICK_COUNTER_VALUE)) & i_should_play;
    assign o_tick = tick;

endmodule
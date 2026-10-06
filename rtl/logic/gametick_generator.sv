import dino_pkg::*;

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
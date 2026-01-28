module gametick_generator(
    input i_clk, 
    input i_rst,

    output o_tick
);
    // Parameters
    localparam TICK_COUNTER_VALUE = dino_config::CLOCK_HS / dino_config::TARGET_GAMETICK_HZ;
    localparam TICK_COUNTER_WIDTH = $clog2(TICK_COUNTER_VALUE) + 1;

    // Counter
    logic tick;
    logic[TICK_COUNTER_WIDTH-1: 0] counter;

    always_ff @( i_clk ) begin 
        if(i_rst | tick) begin
            counter <= '0;
        end else begin
            counter <= counter + (TICK_COUNTER_WIDTH)'(1); 
        end
    end

    // Trigger tick
    assign tick = counter == (TICK_COUNTER_WIDTH)'(TICK_COUNTER_VALUE);
    assign o_tick = tick;

endmodule
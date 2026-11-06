// =============================================================================
// Per-bit input synchronizer plus debouncer.
// - `i_sw` is synchronized through `METASTABLE_WIDTH` flops, then `o_sw` updates only after the synchronized value stays different from `o_sw` for `DEBOUNCE_TICKS` clocks.
// - `o_sw` is registered and changes only on `i_clk`; it is not combinational.
// - `WIDTH` sets the number of independent bits, each debounced separately.
// 
// Corner cases: 
// - `DEBOUNCE_TICKS = 0` bypasses debouncing and updates `o_sw` on the next mismatch.
// - `METASTABLE_WIDTH` must be at least 2 because the synchronizer slices `sync[METASTABLE_WIDTH-2:0]`.
// =============================================================================

module sync_debouncer #(
    parameter int WIDTH = 1,
              int DEBOUNCE_TICKS = 255,
              int METASTABLE_WIDTH = 2
) (
    input i_clk,
    input i_rst,
    
    input [WIDTH-1: 0] i_sw,
    output[WIDTH-1: 0] o_sw
);
    localparam DEPTH = (DEBOUNCE_TICKS > 0) ? $clog2(DEBOUNCE_TICKS + 1) : 1;   // holds DEBOUNCE_TICKS
    genvar b_cnt;

    generate
        for(b_cnt = 0; b_cnt < WIDTH; b_cnt+=1) begin: gen_sync_deb
            // ----------------------------------------------------------------- //
            // io
            // ----------------------------------------------------------------- //
            logic sw_in;
            logic sw_out;
            assign sw_in = i_sw[b_cnt];
            assign o_sw[b_cnt] = sw_out;
            
            // ----------------------------------------------------------------- //
            // syncronization
            // ----------------------------------------------------------------- //
            logic[METASTABLE_WIDTH-1: 0] sync;
            logic sw_sync;

            assign sw_sync = sync[METASTABLE_WIDTH-1];

            always_ff @(posedge i_clk) begin
                if(i_rst)
                    sync <= '0;
                else
                    sync <= {sync[METASTABLE_WIDTH-2: 0], sw_in};
            end

            // ----------------------------------------------------------------- //
            // counter
            // ----------------------------------------------------------------- //
            logic[DEPTH-1       : 0] cnt;
            logic                    cnt_trigger;

            assign cnt_trigger = cnt == DEPTH'(DEBOUNCE_TICKS);

            always_ff @(posedge i_clk) begin
                if(i_rst) begin
                    cnt <= '0;
                    sw_out <= '0;
                end else begin
                    if(sw_out != sw_sync) begin
                        if(cnt_trigger) begin
                            cnt <= '0;
                            sw_out <= sw_sync;
                        end else begin
                            cnt <= cnt + 1'b1;
                        end
                    end else begin
                        cnt <= '0;
                    end
                end
            end
        end
    endgenerate
endmodule
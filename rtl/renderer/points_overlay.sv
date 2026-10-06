import dino_pkg::*;

//// =============================================================================
// points_overlay.sv
// Stacked image overlay. The lower-index are located lower in the stack
// The layer `i` is skipped iff `i_trnsp[i]|~i_valid[i]`
// The result is registered (one clock of latency); o_valid is high once every
// layer is valid.
// =============================================================================

module points_overlay#(
    parameter           LAYER_COUNT = 2
) (
    input               i_clk,
    input               i_rst,

    input logic [LAYER_COUNT-1: 0][$bits(screen_color)-1: 0] i_color,

    input logic       [LAYER_COUNT-1: 0] i_trnsp,

    input logic       [LAYER_COUNT-1: 0] i_valid,

    output screen_color o_color,
    output logic        o_trnsp,
    output logic        o_valid
);

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            o_color <= SCREEN_COLOR_NONE;
            o_trnsp <= 1'b1;
            o_valid <= 1'b0;
        end else begin
            o_color <= SCREEN_COLOR_NONE;
            o_trnsp <= 1'b1;

            // the last (highest) opaque layer wins
            for (int i=0; i<LAYER_COUNT; i+=1) begin
                if(i_valid[i] && !i_trnsp[i]) begin
                    o_color <= screen_color'(i_color[i]);
                    o_trnsp <= 1'b0;
                end
            end

            o_valid <= &i_valid;
        end
    end

endmodule

import dino_pkg::*;

//// =============================================================================
// points_overlay.sv
// Stacked image overlay. The lower-index are located lower in the stack
// The layer `i` is skipped iff `i_trnsp[i]|~i_valid[i]`
// =============================================================================

module points_overlay#(
    parameter           LAYER_COUNT = 2
) (
    input               i_clk,
    input               i_rst,

    input screen_color[LAYER_COUNT-1: 0] i_color,

    input loigc       [LAYER_COUNT-1: 0] i_trnsp,

    input logic       [LAYER_COUNT-1: 0] i_valid,

    output screen_color o_color,
    output logic        o_trnsp,
    output logic        o_valid
);
    screen_color[LAYER_COUNT-1: 0] colors;
    logic       [LAYER_COUNT-1: 0] ntrnsps;
    
    logic valid;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            valid <= '0;
            colors <= '0;
            ntrnsps <= '1;
        end else begin
            for (int i=0; i<LAYER_COUNT; i+=1) begin
                if(i_valid[i]) begin
                    colors[i] <= i_color[i];
                    ntrnsps[i] <= ~i_trnsp[i];
                end
            end

            valid <= valid | (|i_valid);
        end
    end

    always_comb begin
        o_color = '0;
        o_valid = valid;
        o_trnsp = '0;

        for (int i=0; i<LAYER_COUNT; ++i) begin
            if(ntrnsps[i]) begin
                o_color = colors[i];
            end
        end
    end

endmodule
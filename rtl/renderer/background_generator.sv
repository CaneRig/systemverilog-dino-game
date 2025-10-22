//`include "enumerations.sv"

module background_generator #(
    parameter   COORD_WIDTH,
                RENDER_WIDTH,
                DECOR_COUNT
) (
    input i_clk,
    input i_rst,
    input[COORD_WIDTH-1: 0] i_x,
    input[COORD_WIDTH-1: 0] i_y,
    input e_daytime i_daytime,

    output[1: 0] o_background,
    output[RENDER_WIDTH-1: 0][DECOR_COUNT-1: 0] o_decor
);
    
/// TODO: IMPLEMENT

endmodule
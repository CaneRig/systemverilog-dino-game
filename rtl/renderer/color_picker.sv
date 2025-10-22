//`include "enumerations.sv"

module color_picker #(
    parameter COLOR_DEPTH
) (
    input i_clk,
    input i_rst,
    input [1: 0] i_color,
    input i_valid,
    input e_daytime i_theme,

    output[COLOR_DEPTH-1: 0] o_r,
    output[COLOR_DEPTH-1: 0] o_g,
    output[COLOR_DEPTH-1: 0] o_b
);
    
/// TODO: IMPLEMENT

endmodule
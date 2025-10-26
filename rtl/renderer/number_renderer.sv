module number_renderer #(
    parameter   int             COORD_WIDTH,
                resolution_t    ANCHOR
) (
    input i_clk,
    input i_rst,
    input[COORD_WIDTH-1: 0] i_x,
    input[COORD_WIDTH-1: 0] i_y,
    input[1: 0] i_pixel,
    input i_valid,
    input[15: 0] i_text,

    output[1: 0] o_pixel,
    output o_valid
);
    
/// TODO: IMPLEMENT
    
endmodule
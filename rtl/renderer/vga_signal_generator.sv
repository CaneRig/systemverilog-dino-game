module vga_signal_generator #(
    parameter   COORD_WIDTH
) (
    input i_clk,
    input i_rst,

    output[COORD_WIDTH-1: 0] o_x,
    output[COORD_WIDTH-1: 0] o_y,
    output o_hs,
    output o_vs
);
    
endmodule
module#(
    parameter COORD_WIDTH = 5
) image_template (
    input[COORD_WIDTH-1: 0] i_x,
    input[COORD_WIDTH-1: 0] i_y,

    output[COLOR_WIDTH-1: 0] o_color,
    output o_transparency
);
    localparam WIDTH_WIDTH = 4;
    localparam HEIGHT_WIDTH = 5;
    localparam COLOR_WIDTH = 1;
    
    wire[COLOR_WIDTH-1: 0] tex_color;
    wire tex_transp;
    wire in_bounds;

    assign in_bounds = (x < WIDTH_WIDTH) & (y < HEIGHT_WIDTH);
    assign o_transparency = in_bounds&tex_transp;
    assign o_color = tex_color;

    
    wire[WIDTH_WIDTH-1: 0][HEIGHT_WIDTH-1: 0][COLOR_WIDTH-1:0] texture_map;
    wire[WIDTH_WIDTH-1: 0][HEIGHT_WIDTH-1: 0] transparency_map;

    assign tex_color = texture_map[i_x[WIDTH_WIDTH-1: 0]][i_y[HEIGHT_WIDTH-1: 0]];
    assign tex_transp = transparency_map[i_x[WIDTH_WIDTH-1: 0]][i_y[HEIGHT_WIDTH-1: 0]];
    
    
endmodule
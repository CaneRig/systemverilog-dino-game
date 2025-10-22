import math
import svimg
from textwrap import wrap

def generate_code(img: svimg.svimg) -> str:
    width, height = img.width, img.height
    color_width = math.ceil(math.log2(img.color_count))


    code = f'''
module image_template#(
    parameter COORD_WIDTH = 5
) (
    input[COORD_WIDTH-1: 0] i_x,
    input[COORD_WIDTH-1: 0] i_y,

    output[COLOR_WIDTH-1: 0] o_color,
    output o_transparency
);
    localparam WIDTH_WIDTH = {width};
    localparam HEIGHT_WIDTH = {height};
    localparam COLOR_WIDTH = {color_width};

    localparam WW_SZ = $clog2(WIDTH_WIDTH);
    localparam HW_SZ = $clog2(HEIGHT_WIDTH);
       
    logic[COLOR_WIDTH-1: 0] tex_color;
    logic tex_transp;
    logic in_bounds;

    assign in_bounds = (i_x < WIDTH_WIDTH) & (i_y < HEIGHT_WIDTH);
    assign o_transparency = in_bounds&tex_transp;
    assign o_color = tex_color;

    assign tex_color = texture_map      [i_x[WW_SZ-1: 0]][i_y[HW_SZ-1: 0]];
    assign tex_transp = transparency_map[i_x[WW_SZ-1: 0]][i_y[HW_SZ-1: 0]];

    /// Tex transparancy
'''
    
    pixel_count = len(img.pixels)
    transparency = ''.join(map(lambda x: str(int(x)), map(lambda x: x!=0, img.pixels)))

    code += f'''
    logic[WIDTH_WIDTH-1: 0][HEIGHT_WIDTH-1: 0] transparency_map;
'''
    for x, line in enumerate(img.pixels):
        code += f'''
    assign transparency_map[{x}] = {width}'b{''.join(map(lambda x: '1' if (x != 0) else '0', line))};
'''
    code += '\n'*3

    def tobin(x: list[int]):
        ls = []
        for i in x:
            ls.append(f'(COLOR_WIDTH)\'({i})')
        return f'\'{{ {', '.join(ls)} }}'
        
    code += f'''
    /// Tex colour
    logic[WIDTH_WIDTH-1: 0][HEIGHT_WIDTH-1: 0][COLOR_WIDTH-1:0] texture_map;
'''
    for x, line in enumerate(img.pixels):
        code += f'''
    assign texture_map[{x}] = '{{ {', '.join(map(lambda x: f'{color_width}\'d{max(0, x-1)}', line))} }};
'''
    
    code += '''
endmodule
'''
    return code


print(generate_code(svimg.load_svimg(open('image.svimg').read())))
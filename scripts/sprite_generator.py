import math
import svimg
from textwrap import wrap

def generate_code(img: svimg.svimg) -> str:
    width, height = img.width, img.height
    color_width = math.ceil(math.log2(img.color_count))


    code = f'''
module#(
    parameter COORD_WIDTH = 5
) image_template (
    input[COORD_WIDTH-1: 0] i_x,
    input[COORD_WIDTH-1: 0] i_y,

    output[COLOR_WIDTH-1: 0] o_color,
    output o_transparency
);
    localparam WIDTH_WIDTH = {width};
    localparam HEIGHT_WIDTH = {height};
    localparam COLOR_WIDTH = {color_width};
    
    wire[COLOR_WIDTH-1: 0] tex_color;
    wire tex_transp;
    wire in_bounds;

    assign in_bounds = (x < WIDTH_WIDTH) & (y < HEIGHT_WIDTH);
    assign o_transparency = in_bounds&tex_transp;
    assign o_color = tex_color;

    assign tex_color = texture_map[i_x[WIDTH_WIDTH-1: 0]][i_y[HEIGHT_WIDTH-1: 0]];
    assign tex_transp = transparency_map[i_x[WIDTH_WIDTH-1: 0]][i_y[HEIGHT_WIDTH-1: 0]];

    /// Tex transparancy
'''
    
    pixel_count = len(img.pixels)
    transparency = ''.join(map(lambda x: str(int(x)), map(lambda x: x!=0, img.pixels)))

    code += f'''
    wire[WIDTH_WIDTH-1: 0][HEIGHT_WIDTH-1: 0] transparency_map = \'{{
        {',\n        '.join([f'{width}\'b{''.join(str(int(img.pixels[x][y]==0)) for x in range(width))}' for y in range(height)])}
    }};
'''

    def tobin(x: list[int]):
        ls = []
        for i in x:
            ls.append(f'(COLOR_WIDTH)\'({i})')
        return f'\'{{ {', '.join(ls)} }}'
        pass
    code += f'''
    /// Tex colour
    wire[WIDTH_WIDTH-1: 0][HEIGHT_WIDTH-1: 0][COLOR_WIDTH-1:0] texture_map = \'{{'''
        
    for i in range(height):
        pass

    code += f'''
    }};

'''
    
    code += '''
endmodule
'''
    return code


print(generate_code(svimg.load_svimg(open('image.svimg').read())))
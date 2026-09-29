import dino_pkg::*;
import animaiton_keys::*;

module horizon_generator(
    input i_clk,
    input i_rst,

    input i_tick,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px,
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py, 

    input       [SPEED_WIDTH       -1:0] i_speed,
);
    localparam screen_color TARGET_COLOR = SCREEN_COLOR_FG;
    
    localparam HORIZON_Y = 30;
    localparam HORIZON_WIDTH = 64;
    localparam TEXTURE_COUNT = (SCREEN_WIDTH - NO_RENDER_X_BORDERS) / HORIZON_WIDTH + 1;
    localparam HORIZONTAL_SHIFT = SCREEN_WIDTH * MANTISSA - NO_RENDER_X_BORDERS_COORD;
    localparam VARIATION_WIDTH = $clog2(4);
    localparam RANDOM_WIDTH = TEXTURE_COUNT * (VARIATION_WIDTH+1);

    // ----------------------------------------------------------------- //
    /// Image sliding logic
    // ----------------------------------------------------------------- //
    initial assert (NO_RENDER_X_BORDERS > HORIZON_WIDTH)
        else $error("Safe zone should be bigger than `HORIZON_WIDTH`");

    logic[COORD_WIDTH-1: 0][TEXTURE_COUNT-1: 0] texture_x;
    logic[COORD_WIDTH-1: 0][TEXTURE_COUNT-1: 0] texture_x_next;

    always_comb begin
        for(int i = 0; i < TEXTURE_COUNT; i+=1) begin
            texture_x_next[i] = texture_x[i];
            if (texture_x[i] < NO_RENDER_X_BORDERS_COORD) begin
                texture_x_next[i] += HORIZONTAL_SHIFT;
            end
            texture_x_next[i] -= speed_fx;
        end
    end

    always_ff @(posedge clk) begin
        if(i_rst) begin
            for(int i = 0; i < TEXTURE_COUNT; i+=1) begin
                texture_x[i] <= HORIZON_WIDTH * i;
            end
        end else if(i_tick) begin
            texture_x <= texture_x_next;
        end 
    end

    // ----------------------------------------------------------------- //
    /// Random generation
    // ----------------------------------------------------------------- //

    function automatic logic[VARIATION_WIDTH-1: 0] rnd_mapping(input logic[VARIATION_WIDTH: 0] rnd_raw);
        rnd_mapping = rnd_raw[VARIATION_WIDTH]? '0: rnd_raw[VARIATION_WIDTH-1: 0];
    endfunction

    logic[VARIATION_WIDTH-1 : 0][TEXTURE_COUNT-1: 0] tex_ids;


    // ----------------------------------------------------------------- //
    /// Rendering
    // ----------------------------------------------------------------- //
    screen_color[TEXTURE_COUNT-1: 0] colors;
    logic       [TEXTIRE_COUNT-1: 0] transparents;
    logic       [TEXTIRE_COUNT-1: 0] valids;

    points_overlay#(
        .LAYER_COUNT(TEXTURE_COUNT)
    ) u_overlay (
        .i_clk(i_clk),
        .i_rst(i_rst),

    );

    genvar I;
    generate;
        for (I=0; I<TEXTURE_COUNT; I+=1) begin
            tex_horizon#(
                .TARGET_COLOR(TARGET_COLOR)
            ) u_tex_h (
                .i_clk(i_clk),
                .i_rst(i_rst),
                .i_valid('1),

                .i_px(i_px),
                .i_py(i_py),

                .i_tx(texture_x[i]),
                .i_ty(HORIZON_Y),

                .i_frame(tex_ids[I]),

            );
        end
    endgenerate


endmodule
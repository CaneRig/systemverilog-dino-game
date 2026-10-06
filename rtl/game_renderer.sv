// =============================================================================
// game_renderer.sv
//
// vga_signal_generator -> (x, y) -> six renderers -> points_overlay -> color_picker
//
// Layers, bottom to top (the order of the points_overlay inputs):
//   0 rd_sky                 
//   1 rd_horizon_generator   
//   2 rd_dino
//   3 rd_obstacles
//   4 rd_score
//   5 rd_overlay             GAME OVER / PAUSED banner
// =============================================================================
import dino_pkg::*;

module game_renderer
(
    input i_clk,
    input i_rst,

    input                                         i_tick,        // game tick (animation / scrolling step)
    input [SPEED_WIDTH-1: 0]                      i_speed,       // ground speed
    input game_state_t                            i_game_state,

    input [RENDER_WIDTH-1: 0]                     i_dino,
    input [OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0]i_obsticles,
    input [SCORE_WIDTH-1: 0]                      i_score,
    input [SCORE_WIDTH-1: 0]                      i_hiscore,

    output[COLOR_DEPTH-1: 0] o_r,
    output[COLOR_DEPTH-1: 0] o_g,
    output[COLOR_DEPTH-1: 0] o_b,
    output o_hs,
    output o_vs
);
    localparam int LAYER_COUNT = 6;

    // Clocks from (x, y) to the colour: renderer (1) + points_overlay (1) + color_picker (1). The sync pulses are delayed by the same amount.
    localparam int PIPE_LATENCY = 3;

    // ----------------------------------------------------------------- //
    // VGA signal generator
    // ----------------------------------------------------------------- //
    logic[SCREEN_COORD_WIDTH-1: 0] x;
    logic[SCREEN_COORD_WIDTH-1: 0] y;
    logic hs, vs;

    vga_signal_generator u_vga_sgen (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .o_x(x),
        .o_y(y),
        .o_hs(hs),
        .o_vs(vs)
    );

    // ----------------------------------------------------------------- //
    // Score input: rd_score shows 4 digits
    // ----------------------------------------------------------------- //
    logic[SCORE_WIDTH-1: 0] score_c;
    logic[SCORE_WIDTH-1: 0] hiscore_c;

    assign score_c   = (i_score   > 16'(9999)) ? SCORE_WIDTH'(9999) : SCORE_WIDTH'(i_score);
    assign hiscore_c = (i_hiscore > 16'(9999)) ? SCORE_WIDTH'(9999) : SCORE_WIDTH'(i_hiscore);

    // ----------------------------------------------------------------- //
    // Layers
    // ----------------------------------------------------------------- //
    screen_color            layer_color [LAYER_COUNT];
    logic[LAYER_COUNT-1: 0] layer_trnsp;
    logic[LAYER_COUNT-1: 0] layer_valid;

    logic[NIGHT_LEVEL_WIDTH-1: 0] night_level;

    // 0: sky
    rd_sky u_sky (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_tick(i_tick),
        .i_px(x),
        .i_py(y),
        .i_speed(i_speed),

        .o_night_level(night_level),
        .o_daytime(),

        .o_valid(layer_valid[0]),
        .o_color(layer_color[0]),
        .o_trnsp(layer_trnsp[0])
    );

    // 1: horizon
    rd_horizon_generator u_horizon (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_tick(i_tick),
        .i_px(x),
        .i_py(y),
        .i_speed(i_speed),

        .o_valid(layer_valid[1]),
        .o_color(layer_color[1]),
        .o_trnsp(layer_trnsp[1])
    );

    // 2: dino
    rd_dino u_dino (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_tick(i_tick),
        .i_px(x),
        .i_py(y),
        .i_dino_render(renderer_t'(i_dino)),
        .i_game_state(i_game_state),

        .o_valid(layer_valid[2]),
        .o_color(layer_color[2]),
        .o_trnsp(layer_trnsp[2])
    );

    // 3: obstacles
    rd_obstacles u_obstacles (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_tick(i_tick),
        .i_px(x),
        .i_py(y),
        .i_obstacles_render(i_obsticles),

        .o_valid(layer_valid[3]),
        .o_color(layer_color[3]),
        .o_trnsp(layer_trnsp[3])
    );

    // 4: score
    rd_score u_score (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_px(x),
        .i_py(y),
        .i_score(score_c),
        .i_hiscore(hiscore_c),

        .o_valid(layer_valid[4]),
        .o_color(layer_color[4]),
        .o_trnsp(layer_trnsp[4])
    );

    // 5: game over / paused banner
    rd_overlay u_overlay (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_px(x),
        .i_py(y),
        .i_game_state(i_game_state),

        .o_valid(layer_valid[5]),
        .o_color(layer_color[5]),
        .o_trnsp(layer_trnsp[5])
    );

    // ----------------------------------------------------------------- //
    // Join the layers (index 0 at the bottom, 5 on top)
    // ----------------------------------------------------------------- //
    logic [LAYER_COUNT-1: 0][$bits(screen_color)-1: 0] overlay_colors;
    screen_color                   pixel_color;
    logic                          pixel_trnsp;
    logic                          pixel_valid;

    always_comb begin
        for (int i = 0; i < LAYER_COUNT; i++) begin
            overlay_colors[i] = layer_color[i];
        end
    end

    points_overlay #(
        .LAYER_COUNT(LAYER_COUNT)
    ) u_overlayer (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_color(overlay_colors),
        .i_trnsp(layer_trnsp),
        .i_valid(layer_valid),

        .o_color(pixel_color),
        .o_trnsp(pixel_trnsp),
        .o_valid(pixel_valid)
    );

    // ----------------------------------------------------------------- //
    // Color picker: palette blended by the night level
    // ----------------------------------------------------------------- //
    color_picker u_color_pckr (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_color(pixel_color),
        .i_valid(pixel_valid),
        .i_night_level(night_level),

        .o_r(o_r),
        .o_g(o_g),
        .o_b(o_b)
    );

    // ----------------------------------------------------------------- //
    // Sync pulses, delayed to line up with the colour
    // ----------------------------------------------------------------- //
    logic[PIPE_LATENCY-1: 0] hs_d;
    logic[PIPE_LATENCY-1: 0] vs_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            hs_d <= '0;
            vs_d <= '0;
        end else begin
            hs_d <= {hs_d[PIPE_LATENCY-2: 0], hs};
            vs_d <= {vs_d[PIPE_LATENCY-2: 0], vs};
        end
    end

    assign o_hs = hs_d[PIPE_LATENCY-1];
    assign o_vs = vs_d[PIPE_LATENCY-1];

endmodule

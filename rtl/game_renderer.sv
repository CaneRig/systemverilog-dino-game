// =============================================================================
// vga_signal_generator -> (x, y) -> six renderers -> points_overlay -> color_picker
//
// Every VGA pixel gets its own (x, y); the colour of it, and the matching sync levels, come out PIPE_LATENCY clocks later.
// The renderers do not all take the same number of clocks (rd_timings.sv, measured by the test `rd_pipeline`): each
// of them is followed by a delay of `RD_MAX_LATENCY - RD_LATENCY[layer]` clocks, so that all the layers reach the
// points_overlay together, `RD_MAX_LATENCY` clocks after (x, y).
// Outside of the game picture (margins, porches, sync) the colour is black: the picture flag of the VGA generator
// is delayed to the colour_picker, which blanks its output while it is low.
// The animated layers (sky, horizon, dino, obstacles) step once per VGA frame, on `o_new_frame`, which is
// in the top margin, so nothing moves while the picture is drawn. `i_tick` (the game tick) is not used here.
//
// Layers, bottom to top (the order of the points_overlay inputs):
//   0 rd_sky                 
//   1 rd_horizon_generator   
//   2 rd_dino
//   3 rd_obstacles
//   4 rd_score
//   5 rd_overlay             GAME OVER / PAUSED banner
// (the indexes of rd_timings.sv)
// =============================================================================
import dino_pkg::*;
import rd_timings::*;

module game_renderer
(
    input i_clk,
    input i_rst,

    input                                         i_tick,        // game tick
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
    localparam int LAYER_COUNT = RD_LAYER_COUNT;

    // Clocks from (x, y) to the colour: the slowest renderer (RD_MAX_LATENCY, the others are delayed to it) + points_overlay (1)
    // + color_picker (1). The sync pulses are delayed by the same amount.
    localparam int PIPE_LATENCY = RD_MAX_LATENCY + 2;

    initial assert (LAYER_COUNT == 6)
        else $error("game_renderer has 6 layers, rd_timings.sv has %0d: regenerate it (scripts/update_rd_timings.py)", LAYER_COUNT);

    // ----------------------------------------------------------------- //
    // VGA signal generator
    // ----------------------------------------------------------------- //
    logic[SCREEN_COORD_WIDTH-1: 0] x;
    logic[SCREEN_COORD_WIDTH-1: 0] y;
    logic hs, vs;
    logic new_frame;
    logic in_render;

    vga_signal_generator u_vga_sgen (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_tick(i_tick),

        .o_new_frame(new_frame),
        .o_in_render(in_render),

        .o_x(x),
        .o_y(y),
        .o_hs(hs),
        .o_vs(vs)
    );

    // ----------------------------------------------------------------- //
    // Layers
    // ----------------------------------------------------------------- //
    // what the renderers give (layers differ in latency) and what comes out of the delay lines (all aligned)
    screen_color            rd_color    [LAYER_COUNT];
    logic[LAYER_COUNT-1: 0] rd_trnsp;
    logic[LAYER_COUNT-1: 0] rd_valid;

    screen_color            layer_color [LAYER_COUNT];
    logic[LAYER_COUNT-1: 0] layer_trnsp;
    logic[LAYER_COUNT-1: 0] layer_valid;

    logic[NIGHT_LEVEL_WIDTH-1: 0] night_level;

    // 0: sky
    rd_sky u_sky (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_tick(new_frame),
        .i_px(x),
        .i_py(y),
        .i_speed(i_speed),

        .o_night_level(night_level),
        .o_daytime(),

        .o_valid(rd_valid[RD_SKY]),
        .o_color(rd_color[RD_SKY]),
        .o_trnsp(rd_trnsp[RD_SKY])
    );

    // 1: horizon
    rd_horizon_generator u_horizon (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_tick(new_frame),
        .i_px(x),
        .i_py(y),
        .i_speed(i_speed),

        .o_valid(rd_valid[RD_HORIZON]),
        .o_color(rd_color[RD_HORIZON]),
        .o_trnsp(rd_trnsp[RD_HORIZON])
    );

    // 2: dino
    rd_dino u_dino (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_tick(new_frame),
        .i_px(x),
        .i_py(y),
        .i_dino_render(renderer_t'(i_dino)),
        .i_game_state(i_game_state),

        .o_valid(rd_valid[RD_DINO]),
        .o_color(rd_color[RD_DINO]),
        .o_trnsp(rd_trnsp[RD_DINO])
    );

    // 3: obstacles
    rd_obstacles u_obstacles (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_tick(new_frame),
        .i_px(x),
        .i_py(y),
        .i_obstacles_render(i_obsticles),

        .o_valid(rd_valid[RD_OBSTACLES]),
        .o_color(rd_color[RD_OBSTACLES]),
        .o_trnsp(rd_trnsp[RD_OBSTACLES])
    );

    // 4: score
    rd_score u_score (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_px(x),
        .i_py(y),
        .i_score(i_score),
        .i_hiscore(i_hiscore),

        .o_valid(rd_valid[RD_SCORE]),
        .o_color(rd_color[RD_SCORE]),
        .o_trnsp(rd_trnsp[RD_SCORE])
    );

    // 5: game over / paused banner
    rd_overlay u_overlay (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_px(x),
        .i_py(y),
        .i_game_state(i_game_state),

        .o_valid(rd_valid[RD_OVERLAY]),
        .o_color(rd_color[RD_OVERLAY]),
        .o_trnsp(rd_trnsp[RD_OVERLAY])
    );

    // ----------------------------------------------------------------- //
    // Equal latency: every layer is delayed up to the slowest one
    // ----------------------------------------------------------------- //
    genvar g;
    generate
        for (g = 0; g < LAYER_COUNT; g++) begin : gen_layer_delay
            delayer #(
                .CLOCKS(RD_MAX_LATENCY - RD_LATENCY[g]),
                .WIDTH (1 + $bits(screen_color))
            ) u_delay (
                .i_clk  (i_clk),
                .i_rst  (i_rst),
                .i_valid(rd_valid[g]),
                .i_data ({rd_trnsp[g], rd_color[g]}),
                .o_valid(layer_valid[g]),
                .o_data ({layer_trnsp[g], layer_color[g]})
            );
        end
    endgenerate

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
    // Picture flag, delayed to the points_overlay output (the layers + points_overlay = PIPE_LATENCY - 1 clocks)
    // ----------------------------------------------------------------- //
    logic in_render_delayed;

    delayer #(
        .CLOCKS(PIPE_LATENCY - 1),
        .WIDTH (1)
    ) u_in_render_delay (
        .i_clk  (i_clk),
        .i_rst  (i_rst),
        .i_valid(1'b1),
        .i_data (in_render),
        .o_valid(),
        .o_data (in_render_delayed)
    );

    // ----------------------------------------------------------------- //
    // Color picker: palette blended by the night level, black outside of the picture
    // ----------------------------------------------------------------- //
    color_picker u_color_pckr (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_color(pixel_color),
        .i_valid(pixel_valid & in_render_delayed),
        .i_night_level(night_level),

        .o_r(o_r),
        .o_g(o_g),
        .o_b(o_b)
    );

    // ----------------------------------------------------------------- //
    // Sync pulses (active low), delayed to line up with the colour; idle (high) in reset
    // ----------------------------------------------------------------- //
    delayer #(
        .CLOCKS    (PIPE_LATENCY),
        .WIDTH     (2),
        .RESET_DATA(2'b11)
    ) u_sync_delay (
        .i_clk  (i_clk),
        .i_rst  (i_rst),
        .i_valid(1'b1),
        .i_data ({vs, hs}),
        .o_valid(),
        .o_data ({o_vs, o_hs})
    );

endmodule

import dino_pkg::*;
import animaiton_keys::*;

// =============================================================================
// Score line renderer: draws `HI <i_hiscore> <i_score>` in the top right corner of the screen, in `TARGET_COLOR`.
// The pixel `(i_px, i_py)` is asked for and the answer (`o_color` / `o_trnsp`) comes `NUMBER_LATENCY` (3) clocks later.
//
// - "HI" is two glyphs, each number is `DIGIT_COUNT` (4) digits of `rd_number`, one glyph cell is `GLYPH_STEP` pixels wide.
// - the line is placed `MARGIN` pixels from the right and top edges, the origin x is limited so that every glyph origin stays inside the range `texture_controller` accepts.
// - the three groups never overlap, the score wins over the hiscore, the hiscore over "HI".
// - `o_valid` is high when all the parts are valid.
// - the "HI" glyphs are plain `tex_number`s (2 clocks), the numbers go through `rd_number` (3 clocks): the glyphs are delayed to line up.
//
// Corner cases:
// - a value above `10**DIGIT_COUNT - 1` (9999) is shown as 9999.
// - leading zeros are not removed, a number always occupies all its digits.
// - an assertion fires at elaboration if `SCORE_WIDTH` does not match `DIGIT_COUNT`.
// =============================================================================

module rd_score #(
    parameter screen_color TARGET_COLOR = SCREEN_COLOR_FG
) (
    input i_clk,
    input i_rst,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px,
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py,

    input  wire [SCORE_WIDTH-1:0]        i_score,
    input  wire [SCORE_WIDTH-1:0]        i_hiscore,

    output logic        o_valid,
    output screen_color o_color,
    output logic        o_trnsp
);
    // ----------------------------------------------------------------- //
    // Parameters
    // ----------------------------------------------------------------- //
    localparam int DIGIT_COUNT   = 4;
    localparam int SCORE_MAX     = 10**DIGIT_COUNT;
    localparam int GLYPH_STEP    = 11; // 9(width)+2(space)
    localparam int GLYPH_H       = 11;
    localparam int MARGIN        = 10;

    localparam int GLYPH_LATENCY  = 2;  // tex_number: i_valid -> o_valid
    localparam int NUMBER_LATENCY = 3;  // rd_number: texture_multiplexer + tex_number

    // Layout, in glyph cells from the left edge: "HI" _ hiscore _ score
    localparam int HI_CELLS      = 2;
    localparam int HISCORE_CELL  = HI_CELLS + 1;
    localparam int SCORE_CELL    = HISCORE_CELL + DIGIT_COUNT + 1;
    localparam int LAST_CELL     = SCORE_CELL + DIGIT_COUNT - 1;

    // texture_controller keeps the integer part of a texture origin in a
    // signed field, so no glyph origin may be right of this.
    localparam int MAX_ORIGIN_X  = (1 << (COORD_WIDTH - FRACTIONAL_PART_WIDTH - 1)) - 1;
    localparam int WANTED_X      = SCREEN_WIDTH - MARGIN - (LAST_CELL + 1) * GLYPH_STEP;
    localparam int ORIGIN_X      = (WANTED_X + LAST_CELL * GLYPH_STEP > MAX_ORIGIN_X)
                                 ? MAX_ORIGIN_X - LAST_CELL * GLYPH_STEP : WANTED_X;
    // Screen y grows upward (like the dino), so the top row is at the top.
    localparam int ORIGIN_Y      = SCREEN_HEIGH - MARGIN - GLYPH_H;

    localparam logic [COORD_WIDTH-1: 0] HI_Y_FX = COORD_WIDTH'(ORIGIN_Y) << FRACTIONAL_PART_WIDTH;

    initial begin
        assert (SCORE_WIDTH == $clog2(SCORE_MAX))
            else $error("SCORE_WIDTH (%0d) doesn't match DIGIT_COUNT (%0d) digits", SCORE_WIDTH, DIGIT_COUNT);
    end

    // ----------------------------------------------------------------- //
    // Clamp: rd_number can't show more than DIGIT_COUNT digits
    // ----------------------------------------------------------------- //
    logic [SCORE_WIDTH-1: 0] score_c, hiscore_c;
    assign score_c   = (i_score   < SCORE_MAX) ? i_score   : SCORE_WIDTH'(SCORE_MAX - 1);
    assign hiscore_c = (i_hiscore < SCORE_MAX) ? i_hiscore : SCORE_WIDTH'(SCORE_MAX - 1);

    // ----------------------------------------------------------------- //
    // "HI"
    // ----------------------------------------------------------------- //
    logic        hi_valid [HI_CELLS];
    screen_color hi_color [HI_CELLS];
    logic        hi_trnsp [HI_CELLS];

    logic        glyph_valid [HI_CELLS];
    screen_color glyph_color [HI_CELLS];
    logic        glyph_trnsp [HI_CELLS];

    genvar g;
    generate
        for (g = 0; g < HI_CELLS; g++) begin : gen_hi
            localparam logic [COORD_WIDTH-1: 0] X_FX = COORD_WIDTH'(ORIGIN_X + g * GLYPH_STEP) << FRACTIONAL_PART_WIDTH;
            localparam TEX_ANIM_NUMBER GLYPH = (g == 0) ? TEX_ANIM_NUMBER_H : TEX_ANIM_NUMBER_I;

            tex_number #(.TARGET_COLOR(TARGET_COLOR)) u_glyph (
                .i_clk(i_clk),
                .i_rst(i_rst),
                .i_valid('1),
                .i_px(i_px),
                .i_py(i_py),
                .i_tx(X_FX),
                .i_ty(HI_Y_FX),
                .i_frame(GLYPH),
                .o_valid(glyph_valid[g]),
                .o_color(glyph_color[g]),
                .o_trnsp(glyph_trnsp[g])
            );

            // line up with the numbers
            delayer #(
                .CLOCKS     (NUMBER_LATENCY - GLYPH_LATENCY),
                .WIDTH      (1 + $bits(screen_color)),
                .RESET_DATA ({1'b1, SCREEN_COLOR_NONE})
            ) u_glyph_delay (
                .i_clk   (i_clk),
                .i_rst   (i_rst),
                .i_valid (glyph_valid[g]),
                .i_data  ({glyph_trnsp[g], glyph_color[g]}),
                .o_valid (hi_valid[g]),
                .o_data  ({hi_trnsp[g], hi_color[g]})
            );
        end
    endgenerate

    // ----------------------------------------------------------------- //
    // Numbers
    // ----------------------------------------------------------------- //
    screen_color hs_color, sc_color;
    logic        hs_valid, sc_valid;
    logic        hs_trnsp, sc_trnsp;

    rd_number #(
        .INPUT_VALUE_MAX(SCORE_MAX),
        .DIGIT_COUNT    (DIGIT_COUNT),
        .TARGET_COLOR   (TARGET_COLOR),
        .ANCHOR_X       (ORIGIN_X + HISCORE_CELL * GLYPH_STEP),
        .ANCHOR_Y       (ORIGIN_Y),
        .DIGIT_SPACING  (GLYPH_STEP)
    ) u_hiscore (
        .i_clk   (i_clk),
        .i_rst   (i_rst),
        .i_valid ('1),
        .i_x     (i_px),
        .i_y     (i_py),
        .i_number(hiscore_c),
        .o_pixel (hs_color),
        .o_trnsp (hs_trnsp),
        .o_valid (hs_valid)
    );

    rd_number #(
        .INPUT_VALUE_MAX(SCORE_MAX),
        .DIGIT_COUNT    (DIGIT_COUNT),
        .TARGET_COLOR   (TARGET_COLOR),
        .ANCHOR_X       (ORIGIN_X + SCORE_CELL * GLYPH_STEP),
        .ANCHOR_Y       (ORIGIN_Y),
        .DIGIT_SPACING  (GLYPH_STEP)
    ) u_score (
        .i_clk   (i_clk),
        .i_rst   (i_rst),
        .i_valid ('1),
        .i_x     (i_px),
        .i_y     (i_py),
        .i_number(score_c),
        .o_pixel (sc_color),
        .o_trnsp (sc_trnsp),
        .o_valid (sc_valid)
    );

    // ----------------------------------------------------------------- //
    // Combine: the three groups never overlap, first opaque wins
    // ----------------------------------------------------------------- //
    always_comb begin
        o_color = SCREEN_COLOR_NONE;
        o_trnsp = 1'b1;

        if (!sc_trnsp) begin
            o_color = sc_color;
            o_trnsp = 1'b0;
        end else if (!hs_trnsp) begin
            o_color = hs_color;
            o_trnsp = 1'b0;
        end else begin
            for (int i = 0; i < HI_CELLS; i++) begin
                if (!hi_trnsp[i]) begin
                    o_color = hi_color[i];
                    o_trnsp = 1'b0;
                end
            end
        end
    end

    assign o_valid = sc_valid & hs_valid & hi_valid[0];

endmodule

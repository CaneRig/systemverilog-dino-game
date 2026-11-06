import dino_pkg::*;
import animaiton_keys::*;

// =============================================================================
// Locates the digits of an unsigned number: a fixed row of `DIGIT_COUNT` decimal digits starting at `ANCHOR_X`, `ANCHOR_Y`, spaced by `DIGIT_SPACING` pixels.
//
// - it draws nothing itself: a `texture_multiplexer` picks the digit under the pixel (horizontal test only, the texture bounds the y range itself) and outputs the pixel, the origin and the value (`o_sel_*`) for a `tex_number` owned by the parent, so several numbers can share one texture.
// - the outputs are registered: they are one clock behind `i_x` / `i_y`. `o_sel_hit` tells that a digit is under the pixel, the other `o_sel_*` are meaningless without it.
// - the value goes together with the pixel, but the texture picks its LUT one clock later than it takes the origin: the parent has to delay `o_sel_frame` by one clock.
//
// Corner cases:
// - leading zeros are drawn, since the digit count is fixed.
// - values with more than `DIGIT_COUNT` digits show only the lowest digits.
// - assertions fire at elaboration if `INPUT_VALUE_MAX` does not fit in `DIGIT_COUNT` digits, or if `DIGIT_SPACING` is smaller than the glyph width.
// =============================================================================

module rd_number #(
    parameter int                       INPUT_VALUE_MAX   = 1000,
              int                       DIGIT_COUNT       = 3,
              screen_color              TARGET_COLOR      = SCREEN_COLOR_FG,
              logic[COORD_WIDTH-1: 0]   ANCHOR_X          = 1,
              logic[COORD_WIDTH-1: 0]   ANCHOR_Y          = 1,
              logic[COORD_WIDTH-1: 0]   DIGIT_SPACING     = 11, // 9(width)+2(space)
              int                       INPUT_VALUE_WIDTH = $clog2(INPUT_VALUE_MAX),
              int                       DIGIT_FRAME_WIDTH = $bits(TEX_ANIM_NUMBER) // tex_number i_frame
) (
    input                            i_clk,
    input                            i_rst,

    input  [SCREEN_COORD_WIDTH-1:0]  i_x,
    input  [SCREEN_COORD_WIDTH-1:0]  i_y,
    input  [INPUT_VALUE_WIDTH-1:0]       i_number,

    output logic [SCREEN_COORD_WIDTH-1: 0] o_sel_px,
    output logic [SCREEN_COORD_WIDTH-1: 0] o_sel_py,
    output logic [COORD_WIDTH-1       : 0] o_sel_tx,
    output logic [COORD_WIDTH-1       : 0] o_sel_ty,
    output logic [DIGIT_FRAME_WIDTH-1     : 0] o_sel_frame,
    output logic                           o_sel_hit
);
    // ------------------------------------------------------------------ //
    // Initialization
    // ------------------------------------------------------------------ //

    localparam int DIGIT_WIDTH_PX  = 10;   // tex_number IMAGE_WIDTH
    localparam int DIGIT_HEIGHT_PX = 12;   // tex_number IMAGE_HEIGHT, not used by the horizontal-only hit test

    localparam int INTERSECT_HORIZONTAL = 2;  // texture_multiplexer INTERSECT_MODE

    initial begin
        assert (INPUT_VALUE_MAX <= 10**DIGIT_COUNT)
            else $error("INPUT_VALUE_MAX (%0d) doesn't fit in DIGIT_COUNT (%0d) digits",
                        INPUT_VALUE_MAX, DIGIT_COUNT);
        assert (DIGIT_SPACING >= DIGIT_WIDTH_PX)
            else $error("DIGIT_SPACING (%0d) is narrower than the %0dpx glyph -- adjacent digits will overlap and fuse together",
                        DIGIT_SPACING, DIGIT_WIDTH_PX);
    end

    // ------------------------------------------------------------------ //
    // Split binary into decimal digits
    // ------------------------------------------------------------------ //

    logic[DIGIT_COUNT-1: 0][3  : 0] digits;
    num2dec#(
        .WIDTH(INPUT_VALUE_WIDTH),
        .DEC_COUNT(DIGIT_COUNT)
    ) u_bin2dec (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_number(i_number),

        .o_decimals(digits)
    );

    // ------------------------------------------------------------------ //
    // Origin and value of every digit: slot 0 is the left-most one
    // ------------------------------------------------------------------ //

    logic[DIGIT_COUNT-1: 0][COORD_WIDTH-1     : 0] mux_txs;
    logic[DIGIT_COUNT-1: 0][COORD_WIDTH-1     : 0] mux_tys;
    logic[DIGIT_COUNT-1: 0][DIGIT_FRAME_WIDTH-1   : 0] mux_frames;

    genvar i;
    generate
        for (i = 0; i < DIGIT_COUNT; i++) begin : gen
            assign mux_txs[i]    = COORD_WIDTH'(ANCHOR_X + i*DIGIT_SPACING) <<< FRACTIONAL_PART_WIDTH;
            assign mux_tys[i]    = COORD_WIDTH'(ANCHOR_Y                  ) <<< FRACTIONAL_PART_WIDTH;
            assign mux_frames[i] = digits[DIGIT_COUNT - 1 - i];
        end
    endgenerate

    // ------------------------------------------------------------------ //
    // Pick the digit under the pixel
    // ------------------------------------------------------------------ //

    texture_multiplexer #(
        .OBJECT_COUNT   (DIGIT_COUNT),
        .TEX_WIDTH      (DIGIT_WIDTH_PX),
        .TEX_HEIGHT     (DIGIT_HEIGHT_PX),
        .FRAME_WIDTH    (DIGIT_FRAME_WIDTH),
        .INTERSECT_MODE (INTERSECT_HORIZONTAL)
    ) u_mux (
        .i_clk    (i_clk),
        .i_rst    (i_rst),

        .i_px     (i_x),
        .i_py     (i_y),

        .i_txs    (mux_txs),
        .i_tys    (mux_tys),
        .i_frames (mux_frames),

        .o_px     (o_sel_px),
        .o_py     (o_sel_py),
        .o_tx     (o_sel_tx),
        .o_ty     (o_sel_ty),
        .o_frame  (o_sel_frame),
        .o_valid  (o_sel_hit)
    );

endmodule
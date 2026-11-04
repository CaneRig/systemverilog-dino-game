import dino_pkg::*;

// =============================================================================
// Renders an unsigned number as a fixed row of `DIGIT_COUNT` decimal digits starting at `ANCHOR_X`, `ANCHOR_Y`.
// Digits are spaced by `DIGIT_SPACING` pixels and drawn in `TARGET_COLOR`.
//
// - all digits share one `tex_number`: a `texture_multiplexer` picks the digit under the pixel (horizontal test only, the texture bounds the y range itself) and hands its origin and value to the texture.
// - latency is `MUX_LATENCY + TEX_LATENCY` (3) clocks; `o_valid` is `i_valid` delayed by that.
//
// Corner cases:
// - leading zeros are drawn, since the digit count is fixed.
// - values with more than `DIGIT_COUNT` digits show only the lowest digits.
// - assertions fire at elaboration if `INPUT_VALUE_MAX` does not fit in `DIGIT_COUNT` digits, or if `DIGIT_SPACING` is smaller than the glyph width.
// =============================================================================

module rd_number #(
    parameter int                       INPUT_VALUE_MAX = 1000,
              int                       DIGIT_COUNT     = 3,
              screen_color              TARGET_COLOR    = SCREEN_COLOR_FG,
              logic[COORD_WIDTH-1: 0]   ANCHOR_X        = 1,
              logic[COORD_WIDTH-1: 0]   ANCHOR_Y        = 1,
              logic[COORD_WIDTH-1: 0]   DIGIT_SPACING   = 11, // 9(width)+2(space)
              int                       INPUT_VALUE_W   = $clog2(INPUT_VALUE_MAX)
) (
    input                            i_clk,
    input                            i_rst,
    input                            i_valid,

    input  [SCREEN_COORD_WIDTH-1:0]  i_x,
    input  [SCREEN_COORD_WIDTH-1:0]  i_y,
    input  [INPUT_VALUE_W-1:0]       i_number,

    output screen_color              o_pixel,
    output logic                     o_trnsp,
    output logic                     o_valid
);
    // ------------------------------------------------------------------ //
    // Initialization
    // ------------------------------------------------------------------ //

    localparam int DIGIT_WIDTH_PX  = 10;   // tex_number IMAGE_WIDTH
    localparam int DIGIT_HEIGHT_PX = 12;   // tex_number IMAGE_HEIGHT, not used by the horizontal-only hit test
    localparam int DIGIT_FRAME_W   = 4;

    localparam int INTERSECT_HORIZONTAL = 2;  // texture_multiplexer INTERSECT_MODE
    localparam int MUX_LATENCY          = 1;  // texture_multiplexer: input -> output
    localparam int TEX_LATENCY          = 2;  // tex_* / texture_controller: i_valid -> o_valid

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
        .WIDTH(INPUT_VALUE_W),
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
    logic[DIGIT_COUNT-1: 0][DIGIT_FRAME_W-1   : 0] mux_frames;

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

    logic [SCREEN_COORD_WIDTH-1: 0] sel_px;
    logic [SCREEN_COORD_WIDTH-1: 0] sel_py;
    logic [COORD_WIDTH-1       : 0] sel_tx;
    logic [COORD_WIDTH-1       : 0] sel_ty;
    logic [DIGIT_FRAME_W-1     : 0] sel_frame;
    logic                           sel_hit;

    texture_multiplexer #(
        .OBJECT_COUNT   (DIGIT_COUNT),
        .TEX_WIDTH      (DIGIT_WIDTH_PX),
        .TEX_HEIGHT     (DIGIT_HEIGHT_PX),
        .FRAME_WIDTH    (DIGIT_FRAME_W),
        .INTERSECT_MODE (INTERSECT_HORIZONTAL)
    ) u_mux (
        .i_clk    (i_clk),
        .i_rst    (i_rst),

        .i_px     (i_x),
        .i_py     (i_y),

        .i_txs    (mux_txs),
        .i_tys    (mux_tys),
        .i_frames (mux_frames),

        .o_px     (sel_px),
        .o_py     (sel_py),
        .o_tx     (sel_tx),
        .o_ty     (sel_ty),
        .o_frame  (sel_frame),
        .o_valid  (sel_hit)
    );

    // ------------------------------------------------------------------ //
    // Render it
    // ------------------------------------------------------------------ //

    // tex_number picks the LUT with `i_frame` in its second stage (next to the registered row address),
    // so the digit has to arrive one clock after the pixel / origin
    logic [DIGIT_FRAME_W-1: 0] frame_d;
    logic                      valid_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            frame_d <= '0;
            valid_d <= 1'b0;
        end else begin
            frame_d <= sel_frame;
            valid_d <= i_valid;
        end
    end

    screen_color tex_color;
    logic        tex_trnsp;

    tex_number #(.TARGET_COLOR(TARGET_COLOR)) u_chr_smplr (
        .i_clk   (i_clk),
        .i_rst   (i_rst),
        .i_valid (valid_d),
        .i_px    (sel_px),
        .i_py    (sel_py),
        .i_tx    (sel_tx),
        .i_ty    (sel_ty),
        .i_frame (frame_d),
        .o_color (tex_color),
        .o_valid (o_valid),
        .o_trnsp (tex_trnsp)
    );

    // "a digit is under this pixel" travels next to the texture and masks its output
    logic [TEX_LATENCY-1: 0] hit_d;

    always_ff @(posedge i_clk) begin
        if (i_rst)
            hit_d <= '0;
        else
            hit_d <= {hit_d, sel_hit};
    end

    always_comb begin
        o_pixel = SCREEN_COLOR_NONE;
        o_trnsp = 1'b1;
        if (hit_d[TEX_LATENCY-1] && !tex_trnsp) begin
            o_pixel = tex_color;
            o_trnsp = 1'b0;
        end
    end

endmodule
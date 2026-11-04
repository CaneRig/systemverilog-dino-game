import dino_pkg::*;

// =============================================================================
// Renders an unsigned number as a fixed row of `DIGIT_COUNT` decimal digits starting at `ANCHOR_X`, `ANCHOR_Y`.
// Digits are spaced by `DIGIT_SPACING` pixels and drawn in `TARGET_COLOR`.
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

    localparam int DIGIT_WIDTH_PX = 9;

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

    screen_color local_color [DIGIT_COUNT];
    logic        [DIGIT_COUNT-1: 0] valids;
    logic        [DIGIT_COUNT-1: 0] trnsps;

    // ------------------------------------------------------------------ //
    // Render each digit
    // ------------------------------------------------------------------ //

    genvar i;
    generate
        for (i = 0; i < DIGIT_COUNT; i++) begin : gen
            localparam int LOCAL_POWER = 10**(DIGIT_COUNT - 1 - i);

            logic [3:0] local_digit;
            assign local_digit = digits[DIGIT_COUNT - i - 1];

            localparam LOCAL_ANCHOR_X = COORD_WIDTH'(ANCHOR_X + i*DIGIT_SPACING) <<< FRACTIONAL_PART_WIDTH;
            localparam LOCAL_ANCHOR_Y = COORD_WIDTH'(ANCHOR_Y                  ) <<< FRACTIONAL_PART_WIDTH;

            tex_number #(.TARGET_COLOR(TARGET_COLOR)) u_chr_smplr (
                .i_clk   (i_clk),
                .i_rst   (i_rst),
                .i_valid (i_valid),
                .i_px    (i_x),
                .i_py    (i_y),
                .i_tx    (LOCAL_ANCHOR_X),
                .i_ty    (LOCAL_ANCHOR_Y),
                .i_frame (local_digit),
                .o_color (local_color[i]),
                .o_valid (valids[i]),
                .o_trnsp (trnsps[i])
            );
        end
    endgenerate

    always_comb begin
        o_pixel = SCREEN_COLOR_NONE;
        o_valid = |valids;
        o_trnsp = 1'b1;
        for (int i = 0; i < DIGIT_COUNT; i++) begin
            if (valids[i] && !trnsps[i]) begin
                o_pixel = local_color[i];
                o_trnsp = 1'b0;
            end
        end
    end

endmodule
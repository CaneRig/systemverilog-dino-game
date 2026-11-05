import dino_pkg::*;
import animaiton_keys::*;

// =============================================================================
// Score line renderer: draws `HI <i_hiscore> <i_score>` in the top right corner of the screen, in `TARGET_COLOR`.
// The pixel `(i_px, i_py)` is asked for and the answer (`o_color` / `o_trnsp`) comes `LATENCY` (3) clocks later.
//
// - "HI" is two glyphs, each number is `DIGIT_COUNT` (4) digits, one glyph cell is `GLYPH_STEP` pixels wide.
// - the line is placed `MARGIN` pixels from the right and top edges, the origin x is limited so that every glyph origin stays inside the range `texture_controller` accepts.
// - ONE `tex_number` draws everything. What it draws is chosen by comparing the x coordinate, in rounds:
//     1. x decides the group: "HI", the hiscore or the score;
//     2. "HI": x decides the glyph, H or I;
//        numbers: the digit under x is found by the `texture_multiplexer` of `rd_number`.
// - the three groups never overlap, so nothing has to be prioritised.
// - `o_valid` follows the texture (`i_valid` of it is always high).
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
    localparam int GLYPH_W       = 10; // tex_number IMAGE_WIDTH
    localparam int GLYPH_STEP    = 11; // 9(width)+2(space)
    localparam int GLYPH_H       = 11;
    localparam int MARGIN        = 10;

    localparam int DIGIT_FRAME_W = $bits(TEX_ANIM_NUMBER);
    localparam int TEX_LATENCY   = 2;  // tex_number: i_valid -> o_valid
    localparam int LATENCY       = 3;  // x rounds / rd_number's multiplexer (1) + tex_number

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

    // x where every group / glyph starts
    localparam int HI_H_X        = ORIGIN_X;
    localparam int HI_I_X        = ORIGIN_X + GLYPH_STEP;
    localparam int HISCORE_X     = ORIGIN_X + HISCORE_CELL * GLYPH_STEP;
    localparam int SCORE_X       = ORIGIN_X + SCORE_CELL   * GLYPH_STEP;

    function automatic logic [COORD_WIDTH-1: 0] to_fx(input int v);
        to_fx = COORD_WIDTH'(v) << FRACTIONAL_PART_WIDTH;
    endfunction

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
    // The digits of both numbers: pixel, origin and value of the digit under the pixel (1 clock behind i_px)
    // ----------------------------------------------------------------- //
    logic [SCREEN_COORD_WIDTH-1: 0] hig_px, cur_px;
    logic [SCREEN_COORD_WIDTH-1: 0] hig_py, cur_py;
    logic [COORD_WIDTH-1       : 0] hig_tx, cur_tx;
    logic [COORD_WIDTH-1       : 0] hig_ty, cur_ty;
    logic [DIGIT_FRAME_W-1     : 0] hig_frame, cur_frame;
    logic                           hig_hit, cur_hit;

    rd_number #(
        .INPUT_VALUE_MAX(SCORE_MAX),
        .DIGIT_COUNT    (DIGIT_COUNT),
        .ANCHOR_X       (HISCORE_X),
        .ANCHOR_Y       (ORIGIN_Y),
        .DIGIT_SPACING  (GLYPH_STEP)
    ) u_hiscore (
        .i_clk       (i_clk),
        .i_rst       (i_rst),
        .i_x         (i_px),
        .i_y         (i_py),
        .i_number    (hiscore_c),

        .o_sel_px    (hig_px),
        .o_sel_py    (hig_py),
        .o_sel_tx    (hig_tx),
        .o_sel_ty    (hig_ty),
        .o_sel_frame (hig_frame),
        .o_sel_hit   (hig_hit)
    );

    rd_number #(
        .INPUT_VALUE_MAX(SCORE_MAX),
        .DIGIT_COUNT    (DIGIT_COUNT),
        .ANCHOR_X       (SCORE_X),
        .ANCHOR_Y       (ORIGIN_Y),
        .DIGIT_SPACING  (GLYPH_STEP)
    ) u_score (
        .i_clk       (i_clk),
        .i_rst       (i_rst),
        .i_x         (i_px),
        .i_y         (i_py),
        .i_number    (score_c),

        .o_sel_px    (cur_px),
        .o_sel_py    (cur_py),
        .o_sel_tx    (cur_tx),
        .o_sel_ty    (cur_ty),
        .o_sel_frame (cur_frame),
        .o_sel_hit   (cur_hit)
    );

    // ----------------------------------------------------------------- //
    // Rounds of x comparisons (registered, in step with the digits above)
    //   1. which group is under x
    //   2. "HI": which glyph is under x
    // ----------------------------------------------------------------- //
    typedef enum logic [1: 0] { GRP_HI, GRP_HISCORE, GRP_SCORE } group_t;

    group_t                         group_q;
    logic                           hi_is_i_q;     // "HI": 0 = H, 1 = I
    logic                           hi_hit_q;      // "HI": x is inside of a glyph
    logic [SCREEN_COORD_WIDTH-1: 0] px_q, py_q;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            group_q   <= GRP_HI;
            hi_is_i_q <= 1'b0;
            hi_hit_q  <= 1'b0;
            px_q      <= '0;
            py_q      <= '0;
        end else begin
            px_q <= i_px;
            py_q <= i_py;

            // round 1
            if      (int'(i_px) >= SCORE_X)    group_q <= GRP_SCORE;
            else if (int'(i_px) >= HISCORE_X)  group_q <= GRP_HISCORE;
            else                               group_q <= GRP_HI;

            // round 2
            hi_is_i_q <= (int'(i_px) >= HI_I_X);
            hi_hit_q  <= ((int'(i_px) >= HI_H_X) && (int'(i_px) < HI_H_X + GLYPH_W))
                      || ((int'(i_px) >= HI_I_X) && (int'(i_px) < HI_I_X + GLYPH_W));
        end
    end

    // ----------------------------------------------------------------- //
    // What the one texture draws
    // ----------------------------------------------------------------- //
    logic [SCREEN_COORD_WIDTH-1: 0] sel_px;
    logic [SCREEN_COORD_WIDTH-1: 0] sel_py;
    logic [COORD_WIDTH-1       : 0] sel_tx;
    logic [COORD_WIDTH-1       : 0] sel_ty;
    logic [DIGIT_FRAME_W-1     : 0] sel_frame;
    logic                           sel_hit;

    always_comb begin
        case (group_q)
            GRP_SCORE: begin
                sel_px    = cur_px;
                sel_py    = cur_py;
                sel_tx    = cur_tx;
                sel_ty    = cur_ty;
                sel_frame = cur_frame;
                sel_hit   = cur_hit;
            end
            GRP_HISCORE: begin
                sel_px    = hig_px;
                sel_py    = hig_py;
                sel_tx    = hig_tx;
                sel_ty    = hig_ty;
                sel_frame = hig_frame;
                sel_hit   = hig_hit;
            end
            default: begin // "HI"
                sel_px    = px_q;
                sel_py    = py_q;
                sel_tx    = hi_is_i_q ? to_fx(HI_I_X) : to_fx(HI_H_X);
                sel_ty    = to_fx(ORIGIN_Y);
                sel_frame = hi_is_i_q ? DIGIT_FRAME_W'(TEX_ANIM_NUMBER_I) : DIGIT_FRAME_W'(TEX_ANIM_NUMBER_H);
                sel_hit   = hi_hit_q;
            end
        endcase
    end

    // tex_number picks the LUT with `i_frame` in its second stage (next to the registered row address `uy`), so the
    // glyph has to arrive one clock after the pixel / origin
    logic [DIGIT_FRAME_W-1: 0] sel_frame_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) sel_frame_d <= '0;
        else       sel_frame_d <= sel_frame;
    end

    // ----------------------------------------------------------------- //
    // The only texture
    // ----------------------------------------------------------------- //
    logic        num_valid;
    logic        num_trnsp;
    screen_color num_color;

    tex_number #(.TARGET_COLOR(TARGET_COLOR)) u_num_smplr (
        .i_clk   (i_clk),
        .i_rst   (i_rst),
        .i_valid ('1),
        .i_px    (sel_px),
        .i_py    (sel_py),
        .i_tx    (sel_tx),
        .i_ty    (sel_ty),
        .i_frame (sel_frame_d),
        .o_color (num_color),
        .o_valid (num_valid),
        .o_trnsp (num_trnsp)
    );

    // "something is drawn under this pixel" travels next to the texture and masks its output
    logic [TEX_LATENCY-1: 0] sel_hit_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) sel_hit_d <= '0;
        else       sel_hit_d <= {sel_hit_d, sel_hit};
    end

    always_comb begin
        o_color = SCREEN_COLOR_NONE;
        o_trnsp = 1'b1;

        if (sel_hit_d[TEX_LATENCY-1] && !num_trnsp) begin
            o_color = num_color;
            o_trnsp = 1'b0;
        end
    end

    assign o_valid = num_valid;

endmodule

import dino_pkg::*;
import animaiton_keys::*;

// =============================================================================
// Draws the "GAME OVER" / "PAUSED" banner in the middle of the screen: the text above, an icon below it.
// Depending on the `i_game_state` it draws differenct banners:
// - on `GAME_GAMEOVER` the text "GAME OVER" and the loop (restart) icon
// - on `GAME_PAUSED` the text "PAUSED" and the pause icon
// - in the other states nothing
// The pixel `(i_px, i_py)` is asked for and the answer (`o_color` / `o_trnsp`) comes `LATENCY` (3) clocks later.
//
// - the text is one `tex_character` shared by all the letters: a `texture_multiplexer` picks the letter slot under the pixel (horizontal test only, the texture bounds the y range itself) and hands its origin and letter to the texture.
// - the icon is one `tex_overlay_icon`, its output is delayed to line up with the text.
// - a slot that is not used (a space, an unused slot, the other states) is parked on the most negative origin, so no pixel is ever inside of it.
// - `o_valid` is the textures' `i_valid` (always high) delayed by the pipeline.
//
// Corner cases:
// - the letters are `CHAR_STEP` pixels apart, the space of "GAME OVER" is an empty slot.
// - an assertion fires at elaboration if the text does not fit into the visible area or `CHAR_STEP` is smaller than the letter.
// =============================================================================

module rd_overlay #(
    parameter screen_color TARGET_COLOR = SCREEN_COLOR_FG
) (
    input i_clk,
    input i_rst,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px,
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py,

    input  game_state_t                  i_game_state,

    output logic        o_valid,
    output screen_color o_color,
    output logic        o_trnsp
);
    // ----------------------------------------------------------------- //
    // Parameters
    // ----------------------------------------------------------------- //
    // Sizes of the textures (keep in sync if the sprites are regenerated).
    localparam int CHAR_W    = 11;
    localparam int CHAR_H    = 11;
    localparam int ICON_W    = 34;
    localparam int ICON_H    = 30;
    localparam int CHAR_STEP = CHAR_W + 6; // 11(width)+3(space)

    localparam int SLOT_COUNT  = 9;                  // the longest text: "GAME OVER"
    localparam int GO_COUNT    = 9;
    localparam int PAUSED_COUNT= 6;
    localparam int FRAME_WIDTH = $bits(TEX_ANIM_CHARACTER);

    localparam int INTERSECT_HORIZONTAL = 2;  // texture_multiplexer INTERSECT_MODE
    localparam int MUX_LATENCY          = 1;  // texture_multiplexer: input -> output
    localparam int TEX_LATENCY          = 2;  // tex_* / texture_controller: i_valid -> o_valid
    localparam int LATENCY              = MUX_LATENCY + TEX_LATENCY;

    // The visible area starts after the no-render border.
    localparam int CENTER_X = NO_RENDER_X_BORDERS + (SCREEN_WIDTH - NO_RENDER_X_BORDERS) / 2;
    localparam int CENTER_Y = SCREEN_HEIGH / 2;

    // Text above the center line, the icon below it
    localparam int TEXT_Y = CENTER_Y + 4;
    localparam int ICON_Y = CENTER_Y - 4 - ICON_H;
    localparam int ICON_X = CENTER_X - ICON_W / 2;

    localparam int GO_LEFT     = CENTER_X - ((GO_COUNT     - 1) * CHAR_STEP + CHAR_W) / 2;
    localparam int PAUSED_LEFT = CENTER_X - ((PAUSED_COUNT - 1) * CHAR_STEP + CHAR_W) / 2;

    // An empty slot is parked on the most negative origin so that no pixel is ever inside of it
    localparam logic [COORD_WIDTH-1: 0] PARKED_COORD = COORD_WIDTH'(1) << (COORD_WIDTH-1);

    localparam logic [COORD_WIDTH-1: 0] TEXT_Y_FX = COORD_WIDTH'(TEXT_Y) << FRACTIONAL_PART_WIDTH;
    localparam logic [COORD_WIDTH-1: 0] ICON_Y_FX = COORD_WIDTH'(ICON_Y) << FRACTIONAL_PART_WIDTH;
    localparam logic [COORD_WIDTH-1: 0] ICON_X_FX = COORD_WIDTH'(ICON_X) << FRACTIONAL_PART_WIDTH;

    // The letters of every text, slot 0 is the left-most one. The mask says which slots are used.
    localparam logic [SLOT_COUNT-1: 0][FRAME_WIDTH-1: 0] GO_LETTERS = {
        FRAME_WIDTH'(TEX_ANIM_CHARACTER_R), FRAME_WIDTH'(TEX_ANIM_CHARACTER_E), FRAME_WIDTH'(TEX_ANIM_CHARACTER_V),
        FRAME_WIDTH'(TEX_ANIM_CHARACTER_O), FRAME_WIDTH'(0),                    FRAME_WIDTH'(TEX_ANIM_CHARACTER_E),
        FRAME_WIDTH'(TEX_ANIM_CHARACTER_M), FRAME_WIDTH'(TEX_ANIM_CHARACTER_A), FRAME_WIDTH'(TEX_ANIM_CHARACTER_G)
    };
    localparam logic [SLOT_COUNT-1: 0] GO_MASK = 9'b1_1110_1111;   // not slot 4: the space

    localparam logic [SLOT_COUNT-1: 0][FRAME_WIDTH-1: 0] PAUSED_LETTERS = {
        FRAME_WIDTH'(0),                    FRAME_WIDTH'(0),                    FRAME_WIDTH'(0),
        FRAME_WIDTH'(TEX_ANIM_CHARACTER_delayed), FRAME_WIDTH'(TEX_ANIM_CHARACTER_E), FRAME_WIDTH'(TEX_ANIM_CHARACTER_S),
        FRAME_WIDTH'(TEX_ANIM_CHARACTER_U), FRAME_WIDTH'(TEX_ANIM_CHARACTER_A), FRAME_WIDTH'(TEX_ANIM_CHARACTER_P)
    };
    localparam logic [SLOT_COUNT-1: 0] PAUSED_MASK = 9'b0_0011_1111;

    initial begin
        assert (CHAR_STEP >= CHAR_W)
            else $error("CHAR_STEP (%0d) is narrower than the %0dpx letter -- adjacent letters will overlap", CHAR_STEP, CHAR_W);
        assert (GO_LEFT >= NO_RENDER_X_BORDERS && GO_LEFT + (GO_COUNT - 1) * CHAR_STEP + CHAR_W <= SCREEN_WIDTH)
            else $error("The text doesn't fit into the visible area");
    end

    // ----------------------------------------------------------------- //
    // Origin and letter of every slot, depending on the state
    // ----------------------------------------------------------------- //
    logic [SLOT_COUNT-1: 0][COORD_WIDTH-1: 0] mux_txs;
    logic [SLOT_COUNT-1: 0][COORD_WIDTH-1: 0] mux_tys;
    logic [SLOT_COUNT-1: 0][FRAME_WIDTH-1: 0] mux_frames;

    logic [COORD_WIDTH-1: 0] icon_tx;
    logic [COORD_WIDTH-1: 0] icon_ty;
    logic                    icon_frame;

    always_comb begin
        for (int k = 0; k < SLOT_COUNT; k++) begin
            mux_txs[k]    = PARKED_COORD;
            mux_tys[k]    = TEXT_Y_FX;
            mux_frames[k] = '0;
        end

        icon_tx    = PARKED_COORD;
        icon_ty    = ICON_Y_FX;
        icon_frame = 1'(TEX_ANIM_OVERLAY_ICON_LOOP);

        case (i_game_state)
            GAME_GAMEOVER: begin
                for (int k = 0; k < SLOT_COUNT; k++) begin
                    if (GO_MASK[k]) begin
                        mux_txs[k]    = COORD_WIDTH'(GO_LEFT + k * CHAR_STEP) << FRACTIONAL_PART_WIDTH;
                        mux_frames[k] = GO_LETTERS[k];
                    end
                end
                icon_tx    = ICON_X_FX;
                icon_frame = 1'(TEX_ANIM_OVERLAY_ICON_LOOP);
            end
            GAME_PAUSED: begin
                for (int k = 0; k < SLOT_COUNT; k++) begin
                    if (PAUSED_MASK[k]) begin
                        mux_txs[k]    = COORD_WIDTH'(PAUSED_LEFT + k * CHAR_STEP) << FRACTIONAL_PART_WIDTH;
                        mux_frames[k] = PAUSED_LETTERS[k];
                    end
                end
                icon_tx    = ICON_X_FX;
                icon_frame = 1'(TEX_ANIM_OVERLAY_ICON_PAUSE);
            end
            default: ;
        endcase
    end

    // ----------------------------------------------------------------- //
    // Text: pick the letter under the pixel, then draw it
    // ----------------------------------------------------------------- //
    logic [SCREEN_COORD_WIDTH-1: 0] sel_px;
    logic [SCREEN_COORD_WIDTH-1: 0] sel_py;
    logic [COORD_WIDTH-1       : 0] sel_tx;
    logic [COORD_WIDTH-1       : 0] sel_ty;
    logic [FRAME_WIDTH-1       : 0] sel_frame;
    logic                           sel_hit;

    texture_multiplexer #(
        .OBJECT_COUNT   (SLOT_COUNT),
        .TEX_WIDTH      (CHAR_W),
        .TEX_HEIGHT     (CHAR_H),
        .FRAME_WIDTH    (FRAME_WIDTH),
        .INTERSECT_MODE (INTERSECT_HORIZONTAL)
    ) u_mux (
        .i_clk    (i_clk),
        .i_rst    (i_rst),

        .i_px     (i_px),
        .i_py     (i_py),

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

    logic        ch_valid;
    screen_color ch_color;
    logic        ch_trnsp;

    tex_character #(
        .TARGET_COLOR(TARGET_COLOR)
    ) u_char (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_valid('1),

        .i_px(sel_px),
        .i_py(sel_py),

        .i_tx(sel_tx),
        .i_ty(sel_ty),

        .i_frame(sel_frame),

        .o_valid(ch_valid),
        .o_color(ch_color),
        .o_trnsp(ch_trnsp)
    );

    // "a letter is under this pixel" travels next to the texture and masks its output
    logic [TEX_LATENCY-1: 0] sel_hit_delayed;

    always_ff @(posedge i_clk) begin
        if (i_rst)
            sel_hit_delayed <= '0;
        else
            sel_hit_delayed <= {sel_hit_delayed, sel_hit};
    end

    // ----------------------------------------------------------------- //
    // Icon: drawn directly, one clock faster than the text, so it is delayed
    // ----------------------------------------------------------------- //
    logic        ic_valid, ic_valid_delayed;
    screen_color ic_color, ic_color_delayed;
    logic        ic_trnsp, ic_trnsp_delayed;

    tex_overlay_icon #(
        .TARGET_COLOR(TARGET_COLOR)
    ) u_icon (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_valid('1),

        .i_px(i_px),
        .i_py(i_py),

        .i_tx(icon_tx),
        .i_ty(icon_ty),

        .i_frame(icon_frame),

        .o_valid(ic_valid),
        .o_color(ic_color),
        .o_trnsp(ic_trnsp)
    );

    delayer #(
        .CLOCKS     (LATENCY - TEX_LATENCY),
        .WIDTH      (1 + $bits(screen_color)),
        .RESET_DATA ({1'b1, SCREEN_COLOR_NONE})
    ) u_icon_delay (
        .i_clk   (i_clk),
        .i_rst   (i_rst),
        .i_valid (ic_valid),
        .i_data  ({ic_trnsp, ic_color}),
        .o_valid (ic_valid_delayed),
        .o_data  ({ic_trnsp_delayed, ic_color_delayed})
    );

    // ----------------------------------------------------------------- //
    // Combine: the text and the icon never overlap
    // ----------------------------------------------------------------- //
    always_comb begin
        o_color = SCREEN_COLOR_NONE;
        o_trnsp = 1'b1;

        if (sel_hit_delayed[TEX_LATENCY-1] && !ch_trnsp) begin
            o_color = ch_color;
            o_trnsp = 1'b0;
        end else if (!ic_trnsp_delayed) begin
            o_color = ic_color_delayed;
            o_trnsp = 1'b0;
        end
    end

    assign o_valid = ch_valid & ic_valid_delayed;

endmodule

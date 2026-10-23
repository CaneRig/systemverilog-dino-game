import dino_pkg::*;

// =============================================================================
// Draws the "GAME OVER" / "PAUSED" banner in the middle of the screen.
// Depending on the `i_game_state` it draws differenct banners:
// - on `GAME_GAMEOVER` draws the game-over banner
// - on `GAME_PAUSED` draws the paused banner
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
    // Banner sizes, from tex_game_over / tex_paused (keep in sync if the sprites are regenerated).
    localparam int GAME_OVER_W = 191;
    localparam int GAME_OVER_H = 62;
    localparam int PAUSED_W    = 132;
    localparam int PAUSED_H    = 62;

    // The visible area starts after the no-render border.
    localparam int CENTER_X = NO_RENDER_X_BORDERS + (SCREEN_WIDTH - NO_RENDER_X_BORDERS) / 2;
    localparam int CENTER_Y = SCREEN_HEIGH / 2;

    localparam logic [COORD_WIDTH-1: 0] GAME_OVER_X = COORD_WIDTH'(CENTER_X - GAME_OVER_W / 2) << FRACTIONAL_PART_WIDTH;
    localparam logic [COORD_WIDTH-1: 0] GAME_OVER_Y = COORD_WIDTH'(CENTER_Y - GAME_OVER_H / 2) << FRACTIONAL_PART_WIDTH;
    localparam logic [COORD_WIDTH-1: 0] PAUSED_X    = COORD_WIDTH'(CENTER_X - PAUSED_W    / 2) << FRACTIONAL_PART_WIDTH;
    localparam logic [COORD_WIDTH-1: 0] PAUSED_Y    = COORD_WIDTH'(CENTER_Y - PAUSED_H    / 2) << FRACTIONAL_PART_WIDTH;

    // ----------------------------------------------------------------- //
    // Renderers
    // ----------------------------------------------------------------- //
    logic        go_valid, pa_valid;
    screen_color go_color, pa_color;
    logic        go_trnsp, pa_trnsp;

    tex_game_over #(
        .TARGET_COLOR(TARGET_COLOR)
    ) u_game_over (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_valid('1),

        .i_px(i_px),
        .i_py(i_py),

        .i_tx(GAME_OVER_X),
        .i_ty(GAME_OVER_Y),

        .o_valid(go_valid),
        .o_color(go_color),
        .o_trnsp(go_trnsp)
    );

    tex_paused #(
        .TARGET_COLOR(TARGET_COLOR)
    ) u_paused (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_valid('1),

        .i_px(i_px),
        .i_py(i_py),

        .i_tx(PAUSED_X),
        .i_ty(PAUSED_Y),

        .o_valid(pa_valid),
        .o_color(pa_color),
        .o_trnsp(pa_trnsp)
    );

    // ----------------------------------------------------------------- //
    // Selection
    // ----------------------------------------------------------------- //
    always_comb begin
        o_color = SCREEN_COLOR_NONE;
        o_trnsp = 1'b1;

        case (i_game_state)
            GAME_GAMEOVER: begin
                o_color = go_color;
                o_trnsp = go_trnsp;
            end
            GAME_PAUSED: begin
                o_color = pa_color;
                o_trnsp = pa_trnsp;
            end
            default: ;
        endcase
    end

    assign o_valid = go_valid & pa_valid;

endmodule

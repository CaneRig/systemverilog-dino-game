import dino_pkg::*;
import animaiton_keys::*;

// =============================================================================
// `rd_dino.sv`
//
// Renders the dino sprite at the position given by `i_dino_render`, choosing the animation frame from the game state.
//
// - `GAME_IDLE`: standing dino that blinks periodically.
// - `GAME_RUNNING` and `GAME_PAUSED`: running or ducking frames, alternating the legs over time.
// - `GAME_GAMEOVER`: dead dino frame.
//
// Corner cases:
// - the animation timer advances on `i_tick` and freezes in `GAME_PAUSED` and `GAME_GAMEOVER`.
// - an unknown texture id while running or paused shows the dead dino frame.
// - the texture id in `i_dino_render` is ignored in `GAME_IDLE` and `GAME_GAMEOVER`.
// =============================================================================

module rd_dino (
    input i_clk,
    input i_rst,

    input i_tick,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px,
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py,

    input  renderer_t                    i_dino_render, 
    input  game_state_t                  i_game_state,

    output logic        o_valid,
    output screen_color o_color,
    output logic        o_trnsp
);
    // ----------------------------------------------------------------- //
    // Parameters
    // ----------------------------------------------------------------- //
    localparam TIMER_TICK_W = 10;

    // ----------------------------------------------------------------- //
    // Renderer unpack
    // ----------------------------------------------------------------- //
    logic[TEXTURE_WIDTH-1: 0] dino_itex;
    logic[COORD_WIDTH-1: 0]   dino_x;
    logic[COORD_WIDTH-1: 0]   dino_y;

    assign dino_x       = i_dino_render.x;
    assign dino_y       = i_dino_render.y;
    assign dino_itex    = i_dino_render.texture;

    // ----------------------------------------------------------------- //
    // Texture blink
    // ----------------------------------------------------------------- //
    logic[TIMER_TICK_W-1: 0] ttick_count;
    wire blink_tick;
    wire leg_tick;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            ttick_count <= '0;
        end else if(i_tick && i_game_state!=GAME_PAUSED && i_game_state!=GAME_GAMEOVER) begin
            ttick_count <= ttick_count + TIMER_TICK_W'(1);
        end
    end

    assign leg_tick     = ttick_count[5];
    assign blink_tick   = ttick_count[6];

    // ----------------------------------------------------------------- //
    // Texture selection    
    // ----------------------------------------------------------------- //
    TEX_ANIM_DINO dino_tex;

    always_comb begin
        dino_tex = TEX_ANIM_DINO_STAND;

        if(i_game_state == GAME_GAMEOVER) begin
            dino_tex = TEX_ANIM_DINO_AHUI;
        end else if(i_game_state == GAME_IDLE && blink_tick) begin
            dino_tex = TEX_ANIM_DINO_BLINK;
        end else if(i_game_state == GAME_RUNNING || i_game_state == GAME_PAUSED) begin
            case (dino_itex)
                TEX_DINO_RUN: dino_tex = leg_tick? TEX_ANIM_DINO_RUN_1: TEX_ANIM_DINO_RUN_2;
                TEX_DINO_DUCK:dino_tex = leg_tick? TEX_ANIM_DINO_DUCK_1: TEX_ANIM_DINO_DUCK_2;
                default: dino_tex = TEX_ANIM_DINO_AHUI; /// whaat
            endcase
        end
    end

    // ----------------------------------------------------------------- //
    // Renderer
    // ----------------------------------------------------------------- //

    tex_dino#(
        .TARGET_COLOR(SCREEN_COLOR_FG)
    ) u_rdr (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_valid('1),

        .i_px(i_px),
        .i_py(i_py),

        .i_tx(dino_x),
        .i_ty(dino_y),

        .i_frame(dino_tex),

        .o_valid(o_valid),
        .o_color(o_color),
        .o_trnsp(o_trnsp)
    );


endmodule
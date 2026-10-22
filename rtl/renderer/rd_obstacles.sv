import dino_pkg::*;
import animaiton_keys::*;

// =============================================================================
// `rd_obstacles.sv`
//
// Renders all obstacles described by `i_obstacles_render`, one slot per obstacle.
// Each slot is drawn as one of the cactus variants or as a pterodactyl, whose wings flap every 16 ticks of `i_tick`.
//
// Corner cases:
// - a slot with an unrecognised texture id, such as an empty slot, draws nothing.
// - when obstacles overlap, the lowest slot index is drawn on top.
// - `o_valid` follows the first slot only.
// =============================================================================

module rd_obstacles (
    input i_clk,
    input i_rst,

    input i_tick,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px,
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py,

    // One slot per obstacle; inactive slots carry a texture id that matches
    // no cactus/pterodactyl (obsticle_generator uses all-ones) and draw nothing.
    input  wire [OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0] i_obstacles_render,

    output logic        o_valid,
    output screen_color o_color,
    output logic        o_trnsp
);
    // ----------------------------------------------------------------- //
    // Parameters
    // ----------------------------------------------------------------- //
    localparam TIMER_TICK_W = 10;
    localparam WING_TICK_BIT = 4; // pterodactyl flaps every 2**WING_TICK_BIT ticks

    // ----------------------------------------------------------------- //
    // Wing flap
    // ----------------------------------------------------------------- //
    logic[TIMER_TICK_W-1: 0] ttick_count;
    wire wing_tick;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            ttick_count <= '0;
        end else if(i_tick) begin
            ttick_count <= ttick_count + TIMER_TICK_W'(1);
        end
    end

    assign wing_tick = ttick_count[WING_TICK_BIT];

    // ----------------------------------------------------------------- //
    // Per-slot renderer
    // ----------------------------------------------------------------- //
    logic        slot_valid [OBSTICLE_COUNT];
    screen_color slot_color [OBSTICLE_COUNT];
    logic        slot_trnsp [OBSTICLE_COUNT];

    genvar g;
    generate
        for (g = 0; g < OBSTICLE_COUNT; g++) begin : gen_slot
            renderer_t render;
            assign render = renderer_t'(i_obstacles_render[g]);

            // ------------------------------------------------------------- //
            // Texture selection
            // ------------------------------------------------------------- //
            logic         is_cactus;
            logic         is_ptero;
            TEX_ANIM_CACTI cactus_tex;

            always_comb begin
                is_cactus  = 1'b1;
                is_ptero   = 1'b0;
                cactus_tex = TEX_ANIM_CACTI_SMALL_X1;

                case (render.texture)
                    TEX_CACTUS_SMALL_1: cactus_tex = TEX_ANIM_CACTI_SMALL_X1;
                    TEX_CACTUS_SMALL_2: cactus_tex = TEX_ANIM_CACTI_SMALL_X2;
                    TEX_CACTUS_LARGE_1: cactus_tex = TEX_ANIM_CACTI_LARGE_X1;
                    TEX_CACTUS_LARGE_2: cactus_tex = TEX_ANIM_CACTI_LARGE_X2;
                    TEX_CACTUS_LARGE_3: cactus_tex = TEX_ANIM_CACTI_LARGE_X3;
                    TEX_PTERODACTYL: begin
                        is_cactus = 1'b0;
                        is_ptero  = 1'b1;
                    end
                    default: is_cactus = 1'b0; // empty slot
                endcase
            end

            // ------------------------------------------------------------- //
            // Renderers
            // ------------------------------------------------------------- //
            logic        c_valid, p_valid;
            screen_color c_color, p_color;
            logic        c_trnsp, p_trnsp;

            tex_cacti #(
                .TARGET_COLOR(SCREEN_COLOR_FG)
            ) u_cacti (
                .i_clk(i_clk),
                .i_rst(i_rst),

                .i_valid('1),

                .i_px(i_px),
                .i_py(i_py),

                .i_tx(render.x),
                .i_ty(render.y),

                .i_frame(cactus_tex),

                .o_valid(c_valid),
                .o_color(c_color),
                .o_trnsp(c_trnsp)
            );

            tex_ptero #(
                .TARGET_COLOR(SCREEN_COLOR_FG)
            ) u_ptero (
                .i_clk(i_clk),
                .i_rst(i_rst),

                .i_valid('1),

                .i_px(i_px),
                .i_py(i_py),

                .i_tx(render.x),
                .i_ty(render.y),

                .i_frame(wing_tick),

                .o_valid(p_valid),
                .o_color(p_color),
                .o_trnsp(p_trnsp)
            );

            assign slot_valid[g] = c_valid & p_valid;
            assign slot_color[g] = is_cactus ? c_color : p_color;
            assign slot_trnsp[g] = is_cactus ? c_trnsp
                                 : is_ptero  ? p_trnsp
                                 :             1'b1;
        end
    endgenerate

    // ----------------------------------------------------------------- //
    // Combine: first opaque slot wins
    // ----------------------------------------------------------------- //
    always_comb begin
        o_color = SCREEN_COLOR_NONE;
        o_trnsp = 1'b1;
        for (int i = OBSTICLE_COUNT-1; i >= 0; i--) begin
            if (!slot_trnsp[i]) begin
                o_color = slot_color[i];
                o_trnsp = 1'b0;
            end
        end
    end

    assign o_valid = slot_valid[0];

endmodule

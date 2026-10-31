import dino_pkg::*;
import animaiton_keys::*;

// =============================================================================
// Renders all obstacles described by `i_obstacles_render`, one slot per obstacle.
// Each slot is drawn as one of the cactus variants or as a pterodactyl, whose wings flap every 16 ticks of `i_tick`.
//
// Corner cases:
// - a slot with an unrecognised texture id, such as an empty slot, draws nothing.
// - when obstacles overlap, the lowest slot index is drawn on top.
// - `o_valid` is the texture's `i_valid` (always high) delayed by the pipeline.
// - all slots share one `tex_cacti` and one `tex_ptero`: a `texture_multiplexer` picks the slot under the pixel (horizontal test only, the texture bounds the y range itself) and hands its origin and variant to the textures.
// - latency is `MUX_LATENCY + TEX_LATENCY` clocks.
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

    // Horizontal hit window = the widest sprite (tex_cacti 50 px, tex_ptero 42 px); the textures bound the rest themselves.
    localparam int OBSTACLE_PIXEL_WIDTH  = 50;
    localparam int OBSTACLE_PIXEL_HEIGHT = 49; // not used by the horizontal-only hit test

    localparam int INTERSECT_HORIZONTAL = 2;  // texture_multiplexer INTERSECT_MODE
    localparam int TEX_LATENCY          = 2;  // tex_* / texture_controller: i_valid -> o_valid

    // An empty slot is parked on the most negative origin so that no pixel is ever inside of it
    localparam logic [COORD_WIDTH-1: 0] PARKED_COORD = COORD_WIDTH'(1) << (COORD_WIDTH-1);

    // ----------------------------------------------------------------- //
    // Ptero wing flap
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
    // Frame mapping
    // ----------------------------------------------------------------- //
    localparam FRAME_COUNT = int'(TEX_ANIM_CACTI_LARGE_X3) + 1 /*cactus*/;
    localparam FRAME_WIDTH = $clog2(FRAME_COUNT) + 1 /*ptero*/;
    localparam FRAME_PTERO = 1 << (FRAME_WIDTH-1);

    // ----------------------------------------------------------------- //
    // Per-slot renderer
    // ----------------------------------------------------------------- //
    logic[OBSTICLE_COUNT-1: 0][COORD_WIDTH-1: 0] mux_txs;
    logic[OBSTICLE_COUNT-1: 0][COORD_WIDTH-1: 0] mux_tys;
    logic[OBSTICLE_COUNT-1: 0][FRAME_WIDTH-1: 0] mux_frames;

    genvar g;
    generate
        for (g = 0; g < OBSTICLE_COUNT; g++) begin : gen_slot
            renderer_t render;
            assign render = renderer_t'(i_obstacles_render[g]);

            // ------------------------------------------------------------- //
            // Texture selection
            // ------------------------------------------------------------- // 

            always_comb begin
                mux_txs[g] = render.x;
                mux_tys[g] = render.y;

                case (render.texture)
                    TEX_CACTUS_SMALL_1: mux_frames[g] = FRAME_WIDTH'(TEX_ANIM_CACTI_SMALL_X1);
                    TEX_CACTUS_SMALL_2: mux_frames[g] = FRAME_WIDTH'(TEX_ANIM_CACTI_SMALL_X2);
                    TEX_CACTUS_LARGE_1: mux_frames[g] = FRAME_WIDTH'(TEX_ANIM_CACTI_LARGE_X1);
                    TEX_CACTUS_LARGE_2: mux_frames[g] = FRAME_WIDTH'(TEX_ANIM_CACTI_LARGE_X2);
                    TEX_CACTUS_LARGE_3: mux_frames[g] = FRAME_WIDTH'(TEX_ANIM_CACTI_LARGE_X3);
                    TEX_PTERODACTYL:    mux_frames[g] = FRAME_WIDTH'(FRAME_PTERO);
                    default: begin // empty slot: never hit
                        mux_frames[g] = '0;
                        mux_txs[g]    = PARKED_COORD;
                    end
                endcase
            end
        end
    endgenerate

    // ------------------------------------------------------------- //
    // Texture multiplexing
    // ------------------------------------------------------------- //
    logic [SCREEN_COORD_WIDTH-1: 0] sel_px;
    logic [SCREEN_COORD_WIDTH-1: 0] sel_py;
    logic [COORD_WIDTH-1: 0]        sel_tx;
    logic [COORD_WIDTH-1: 0]        sel_ty;
    logic [FRAME_WIDTH-1: 0]        sel_frame;
    logic                           sel_valid;

    logic is_ptero;

    assign is_ptero = (sel_frame == FRAME_WIDTH'(FRAME_PTERO));

    texture_multiplexer #(
        .OBJECT_COUNT   (OBSTICLE_COUNT),
        .TEX_WIDTH      (OBSTACLE_PIXEL_WIDTH),
        .TEX_HEIGHT     (OBSTACLE_PIXEL_HEIGHT),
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
        .o_valid  (sel_valid)
    );


    // ------------------------------------------------------------- //
    // Renderers
    // ------------------------------------------------------------- //
    logic        c_valid, p_valid;
    screen_color c_color, p_color;
    logic        c_trnsp, p_trnsp;

    // tex_* picks the LUT with `i_frame` in its second stage (next to the registered row address `uy`), so the variant
    // has to arrive one clock after the pixel / origin
    logic [FRAME_WIDTH-2: 0] cacti_frame_d;
    logic                    wing_tick_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            cacti_frame_d <= '0;
            wing_tick_d   <= 1'b0;
        end else begin
            cacti_frame_d <= sel_frame[FRAME_WIDTH-2: 0];
            wing_tick_d   <= wing_tick;
        end
    end

    tex_cacti #(
        .TARGET_COLOR(SCREEN_COLOR_FG)
    ) u_cacti (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_valid('1),

        .i_px(sel_px),
        .i_py(sel_py),

        .i_tx(sel_tx),
        .i_ty(sel_ty),

        .i_frame(cacti_frame_d),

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

        .i_px(sel_px),
        .i_py(sel_py),

        .i_tx(sel_tx),
        .i_ty(sel_ty),

        .i_frame(wing_tick_d),

        .o_valid(p_valid),
        .o_color(p_color),
        .o_trnsp(p_trnsp)
    );

    // "slot under this pixel" and "it is a pterodactyl" travel next to the textures and select / mask their outputs
    logic [TEX_LATENCY-1: 0] sel_valid_d;
    logic [TEX_LATENCY-1: 0] is_ptero_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            sel_valid_d <= '0;
            is_ptero_d  <= '0;
        end else begin
            sel_valid_d <= {sel_valid_d, sel_valid};
            is_ptero_d  <= {is_ptero_d,  is_ptero};
        end
    end

    // ----------------------------------------------------------------- //
    // Result of the slot under the pixel
    // ----------------------------------------------------------------- //
    logic        res_trnsp;
    screen_color res_color;

    always_comb begin
        res_trnsp = 1'b1;
        res_color = SCREEN_COLOR_NONE;
        if (sel_valid_d[TEX_LATENCY-1]) begin
            res_trnsp = is_ptero_d[TEX_LATENCY-1] ? p_trnsp : c_trnsp;
            res_color = is_ptero_d[TEX_LATENCY-1] ? p_color : c_color;
        end

        o_trnsp = res_trnsp;
        o_color = res_trnsp ? SCREEN_COLOR_NONE : res_color;
    end

    assign o_valid = c_valid & p_valid;

endmodule

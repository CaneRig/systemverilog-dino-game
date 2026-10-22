import dino_pkg::*;
import animaiton_keys::*;

// =============================================================================
// `rd_horizon_generator.sv`
//
// Renders the scrolling ground line and the bumps of the horizon.
// Everything scrolls left at `i_speed` on every `i_tick`, and horizon tiles that leave the left edge are recycled on the right with a new random shape.
//
// - most recycled tiles are flat, the rest are one of two bump variants.
//
// Corner cases:
// - reset restores all tiles to flat and the ground scroll to zero.
// - the random sequence is deterministic after reset, since the generator uses a fixed seed.
// - an assertion fires at elaboration if `NO_RENDER_X_BORDERS` is not larger than the tile width.
// - `o_valid` follows the first tile only.
// =============================================================================

module rd_horizon_generator(
    input i_clk,
    input i_rst,

    input i_tick,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px,
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py,

    input       [SPEED_WIDTH       -1:0] i_speed,

    output logic        o_valid,
    output screen_color o_color,
    output logic        o_trnsp
);
    localparam screen_color TARGET_COLOR = SCREEN_COLOR_FG;

    localparam int HORIZON_Y      = 30;
    localparam int HORIZON_WIDTH  = 64;

    localparam int GROUND_H = 5;
    localparam int GROUND_W = 1024;
    localparam int GROUND_Y = HORIZON_Y - GROUND_H - 3;
    localparam int GROUND_WRAP = GROUND_W << FRACTIONAL_PART_WIDTH;

    localparam int TEXTURE_COUNT  = (SCREEN_WIDTH - NO_RENDER_X_BORDERS) / HORIZON_WIDTH + 1;
    localparam logic[COORD_WIDTH-1: 0] SAFE_BORDER_COORD = NO_RENDER_X_BORDERS_COORD / 4;
    localparam logic[COORD_WIDTH-1: 0] HORIZONTAL_SHIFT = (SCREEN_WIDTH_PURE + HORIZON_WIDTH) * MANTISSA;
    localparam logic[COORD_WIDTH-1: 0] HORIZON_Y_FX      = COORD_WIDTH'(HORIZON_Y) << FRACTIONAL_PART_WIDTH;
    localparam int VARIATION_WIDTH = $clog2(4);
    localparam int VARIATION_COUNT = 1 << VARIATION_WIDTH; // = 4

    // Probability shift: P(flat) = 1 - 2**-FLAT_BIAS_EXTRA_BITS
    localparam int FLAT_BIAS_EXTRA_BITS = 1;
    localparam int VARIATION_RAW_WIDTH  = VARIATION_WIDTH + FLAT_BIAS_EXTRA_BITS;

    // ----------------------------------------------------------------- //
    // Ground
    // ----------------------------------------------------------------- //
    logic[SCREEN_COORD_WIDTH-1: 0] ground_shift;
    logic[SCREEN_COORD_WIDTH-1: 0] ground_shift_next;
    logic[SCREEN_COORD_WIDTH-1: 0] g_px;

    always_comb begin
        ground_shift_next = ground_shift + SCREEN_COORD_WIDTH'(i_speed);
        g_px = (i_px - ground_shift) % GROUND_WRAP;
    end

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            ground_shift <= '0;
        end else if (i_tick) begin
            ground_shift <= ground_shift_next;     
        end
    end

    logic           g_valid;
    screen_color    g_color;
    logic           g_trnsp;

    tex_ground#(
        .TARGET_COLOR(TARGET_COLOR)
    ) u_ground (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_valid('1),

        .i_px(g_px),
        .i_py(i_py),

        .i_tx('0),
        .i_ty(GROUND_Y),

        .o_valid(g_valid),
        .o_color(g_color),
        .o_trnsp(g_trnsp)
    );

    // ----------------------------------------------------------------- //
    /// Image sliding logic
    // ----------------------------------------------------------------- //
    initial assert (NO_RENDER_X_BORDERS > HORIZON_WIDTH)
        else $error("Safe zone should be bigger than `HORIZON_WIDTH`");

    logic [COORD_WIDTH-1: 0] texture_x      [TEXTURE_COUNT];
    logic [COORD_WIDTH-1: 0] texture_x_next [TEXTURE_COUNT];
    logic [TEXTURE_COUNT-1: 0] wrapped;

    logic [COORD_WIDTH-1: 0] speed_fx;
    assign speed_fx = COORD_WIDTH'(i_speed); // i_speed is always >= 0

    always_comb begin
        for (int i = 0; i < TEXTURE_COUNT; i++) begin
            texture_x_next[i] = texture_x[i];
            wrapped[i]        = texture_x[i] < SAFE_BORDER_COORD;
            if (wrapped[i]) begin
                texture_x_next[i] = texture_x_next[i] + HORIZONTAL_SHIFT;
            end
            texture_x_next[i] = texture_x_next[i] - speed_fx;
        end
    end

    // ----------------------------------------------------------------- //
    /// Random generation 
    // ----------------------------------------------------------------- //

    // likely flat is than any single bump.
    function automatic logic[VARIATION_WIDTH-1: 0] rnd_mapping(input logic[VARIATION_RAW_WIDTH-1: 0] rnd_raw);
        case (rnd_raw)
            VARIATION_RAW_WIDTH'(1): rnd_mapping = VARIATION_WIDTH'(1);
            VARIATION_RAW_WIDTH'(2): rnd_mapping = VARIATION_WIDTH'(2);
            default:                     rnd_mapping = '0;
        endcase
    endfunction

    TEX_ANIM_HORIZON tex_ids [TEXTURE_COUNT];

    // Free-running LCG
    logic [31: 0] rnd_raw;
    lcg_rand #(
        .INIT(32'hC0FF_EE01)
    ) u_rng_variation (
        .i_clk   (i_clk),
        .i_rst   (i_rst),
        .i_next  (|wrapped),
        .o_value (rnd_raw)
    );

    // ----------------------------------------------------------------- //
    /// State update
    // ----------------------------------------------------------------- //
    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            for (int i = 0; i < TEXTURE_COUNT; i++) begin
                texture_x[i] <= COORD_WIDTH'(HORIZON_WIDTH * i) << FRACTIONAL_PART_WIDTH;
                tex_ids[i]   <= TEX_ANIM_HORIZON_FLAT;
            end
        end else if (i_tick) begin
            texture_x <= texture_x_next;
            for (int i = 0; i < TEXTURE_COUNT; i++) begin
                if (wrapped[i]) begin
                    tex_ids[i] <= TEX_ANIM_HORIZON'(rnd_mapping(rnd_raw[31 -: VARIATION_RAW_WIDTH]));
                end
            end
        end
    end

    // ----------------------------------------------------------------- //
    /// Rendering 
    // tiles never overlap so the first (only) opaque one wins
    // ----------------------------------------------------------------- //
    logic        m_valid [TEXTURE_COUNT];
    screen_color m_color [TEXTURE_COUNT];
    logic        m_trnsp [TEXTURE_COUNT];

    genvar I;
    generate
        for (I = 0; I < TEXTURE_COUNT; I++) begin : gen_tile
            tex_horizon#(
                .TARGET_COLOR(TARGET_COLOR)
            ) u_tex_h (
                .i_clk   (i_clk),
                .i_rst   (i_rst),
                .i_valid (1'b1),

                .i_px(i_px),
                .i_py(i_py),

                .i_tx(texture_x[I]),
                .i_ty(HORIZON_Y_FX),

                .i_frame(tex_ids[I]),

                .o_valid (m_valid[I]),
                .o_color (m_color[I]),
                .o_trnsp (m_trnsp[I])
            );
        end
    endgenerate

    always_comb begin
        o_color = SCREEN_COLOR_NONE;
        o_trnsp = 1'b1;
        for (int i = 0; i < TEXTURE_COUNT; i++) begin
            if (!m_trnsp[i]) begin
                o_color = m_color[i];
                o_trnsp = 1'b0;
            end
        end

        if(!g_trnsp) begin
            o_color = g_color;
            o_trnsp = '1;
        end
    end

    assign o_valid = m_valid[0]; 

endmodule

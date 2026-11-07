import dino_pkg::*;

// =============================================================================
// Cheap sibling of `texture_multiplexer` for objects that live in separate horizontal bands.
//
//    - object `i` owns the rows `[BAND_LO + i*BAND_H, BAND_LO + (i+1)*BAND_H)` of the screen
//      and its sprite never leaves them (`<i_txs[i], i_tys[i]>` is the lower corner of the sprite,
//      `TEX_WIDTH` its width).
//    - the band of `i_py` is found with constant comparisons, no subtractor: it tells which
//      object may be under the pixel.
//    - only that object is tested, and only horizontally: ONE subtractor and ONE range check
//      for all objects, instead of the two subtractors and four comparators per object of the
//      full AABB test.
//
// Same ports and one clock of latency as `texture_multiplexer`. `o_valid` means "the pixel is in
// the band and in the horizontal range of its object"; the texture still bounds the vertical
// range of the sprite itself. The other outputs are meaningless without `o_valid`.
// Because the bands are disjoint, at most one object can be selected: there is no priority.
// =============================================================================

module texture_band_multiplexer #(
    parameter int OBJECT_COUNT = 1,
    parameter int BAND_LO      = 0,
    parameter int BAND_H       = 8,
    parameter int TEX_WIDTH    = 8,
    parameter int FRAME_WIDTH  = 1
) (
    input wire i_clk,
    input wire i_rst,

    input wire [SCREEN_COORD_WIDTH-1: 0] i_px,
    input wire [SCREEN_COORD_WIDTH-1: 0] i_py,

    input wire [OBJECT_COUNT-1: 0][COORD_WIDTH-1: 0] i_txs,
    input wire [OBJECT_COUNT-1: 0][COORD_WIDTH-1: 0] i_tys,
    input wire [OBJECT_COUNT-1: 0][FRAME_WIDTH-1: 0] i_frames,

    output logic [SCREEN_COORD_WIDTH-1: 0] o_px,
    output logic [SCREEN_COORD_WIDTH-1: 0] o_py,
    output logic [COORD_WIDTH-1       : 0] o_tx,
    output logic [COORD_WIDTH-1       : 0] o_ty,
    output logic [FRAME_WIDTH-1       : 0] o_frame,
    output logic                           o_valid
);
    // Signed work width, same as in texture_controller: a negative origin must not wrap
    localparam int TX_INT_WIDTH = COORD_WIDTH - FRACTIONAL_PART_WIDTH;
    localparam int DELTA_WIDHT  = ((SCREEN_COORD_WIDTH > TX_INT_WIDTH) ? SCREEN_COORD_WIDTH
                                                               : TX_INT_WIDTH) + 2;

    // ----------------------------------------------------------------- //
    // Round 1: the band of the pixel (constant comparisons only)
    // ----------------------------------------------------------------- //
    logic [OBJECT_COUNT-1: 0] in_band;

    always_comb begin
        for (int i = 0; i < OBJECT_COUNT; i++)
            in_band[i] = (int'(i_py) >= BAND_LO + i * BAND_H)
                      && (int'(i_py) <  BAND_LO + (i + 1) * BAND_H);
    end

    // ----------------------------------------------------------------- //
    // Round 2: the object of that band, one horizontal test
    // ----------------------------------------------------------------- //
    logic [COORD_WIDTH-1: 0] sel_tx;
    logic [COORD_WIDTH-1: 0] sel_ty;
    logic [FRAME_WIDTH-1: 0] sel_frame;

    always_comb begin
        // in_band is one-hot (or zero): AND-OR instead of a priority chain
        sel_tx    = '0;
        sel_ty    = '0;
        sel_frame = '0;
        for (int i = 0; i < OBJECT_COUNT; i++) begin
            if (in_band[i]) begin
                sel_tx    |= i_txs[i];
                sel_ty    |= i_tys[i];
                sel_frame |= i_frames[i];
            end
        end
    end

    logic signed [DELTA_WIDHT-1: 0] dx;
    logic                           hit;

    always_comb begin
        // pixel position inside of the rect (pixel - origin)
        dx  = DELTA_WIDHT'(signed'({1'b0, i_px})) - DELTA_WIDHT'($signed(sel_tx) >>> FRACTIONAL_PART_WIDTH);
        hit = (|in_band) && (dx >= 0) && (dx < DELTA_WIDHT'(TEX_WIDTH));
    end

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            o_px    <= '0;
            o_py    <= '0;
            o_tx    <= '0;
            o_ty    <= '0;
            o_frame <= '0;
            o_valid <= 1'b0;
        end else begin
            o_px    <= i_px;
            o_py    <= i_py;
            o_tx    <= sel_tx;
            o_ty    <= sel_ty;
            o_frame <= sel_frame;
            o_valid <= hit;
        end
    end

endmodule

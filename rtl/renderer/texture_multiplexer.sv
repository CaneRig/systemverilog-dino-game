import dino_pkg::*;

// =============================================================================
// This module will iterate through rectangles with:
//    - `<i_txs[i], t_tys[i]>`    is the lower corner of the rect
//    - `<TEX_WIDTH, TEX_HEIGHT>` is size of the rect
//    - `i_frames[i]`             is the animaiton frame of the rect
// and then select the first one containing input points: `i_px`, `i_py`
//
// The `INTERSECT_MODE` determines which part of the rect is tested against the pixel:
//    - INTERSECT_AABB:       full test, `i_px` and `i_py` both inside of the rect
//    - INTERSECT_VERTICAL:   only the vertical range (`i_py`), `i_px` is ignored
//    - INTERSECT_HORIZONTAL: only the horizontal range (`i_px`), `i_py` is ignored
// =============================================================================

module texture_multiplexer #(
    parameter int OBJECT_COUNT = 1,
    parameter int TEX_WIDTH    = 8,
    parameter int TEX_HEIGHT   = 8,
    parameter int FRAME_WIDTH  = 1,
    parameter int INTERSECT_MODE = 0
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
    localparam int INTERSECT_AABB       = 0;
    localparam int INTERSECT_VERTICAL   = 1;
    localparam int INTERSECT_HORIZONTAL = 2;

    // Signed work width, same as in texture_controller: a negative origin must not wrap
    localparam int TX_INT_WIDTH = COORD_WIDTH - FRACTIONAL_PART_WIDTH;
    localparam int DELTA_WIDTH  = ((SCREEN_COORD_WIDTH > TX_INT_WIDTH) ? SCREEN_COORD_WIDTH
                                                               : TX_INT_WIDTH) + 2;

    // ----------------------------------------------------------------- //
    // Compute intersections
    // ----------------------------------------------------------------- //
    // The mode is resolved at elaboration time: only the logic of the chosen test is generated,
    // the other axis (its subtractor and comparators) does not exist at all.
    logic [OBJECT_COUNT-1: 0] intersected;
	 
    genvar i;
    generate
        for (i = 0; i < OBJECT_COUNT; i++) begin: gen
            logic hit_x;
            logic hit_y;

            if (INTERSECT_MODE != INTERSECT_VERTICAL) begin
                // pixel position inside of the rect (pixel - origin)
                logic signed [DELTA_WIDTH-1: 0] dx;
                assign dx    = DELTA_WIDTH'(signed'({1'b0, i_px})) - DELTA_WIDTH'($signed(i_txs[i]) >>> FRACTIONAL_PART_WIDTH);
                assign hit_x = (dx >= 0) && (dx < DELTA_WIDTH'(TEX_WIDTH));
            end else begin
                assign hit_x = 1'b1;
            end

            if (INTERSECT_MODE != INTERSECT_HORIZONTAL) begin
                logic signed [DELTA_WIDTH-1: 0] dy;
                assign dy    = DELTA_WIDTH'(signed'({1'b0, i_py})) - DELTA_WIDTH'($signed(i_tys[i]) >>> FRACTIONAL_PART_WIDTH);
                assign hit_y = (dy >= 0) && (dy < DELTA_WIDTH'(TEX_HEIGHT));
            end else begin
                assign hit_y = 1'b1;
            end

            assign intersected[i] = hit_x && hit_y;
        end
    endgenerate


    // ----------------------------------------------------------------- //
    // Select the rectangle
    // ----------------------------------------------------------------- //
    logic [COORD_WIDTH-1: 0] tx_next;
    logic [COORD_WIDTH-1: 0] ty_next;
    logic [FRAME_WIDTH-1: 0] frame_next;
    logic                    valid_next;

    always_comb begin
        valid_next = |intersected;

        tx_next    = '0;
        ty_next    = '0;
        frame_next = '0;

        // Walk down so the lowest index is assigned last, i.e. the first rect wins
        for(int i = OBJECT_COUNT - 1; i >= 0; i--) begin
            if(intersected[i]) begin
                tx_next     = i_txs[i];
                ty_next     = i_tys[i];
                frame_next  = i_frames[i];
            end
        end
    end


    always_ff@(posedge i_clk) begin
        if(i_rst) begin
            o_px    <= '0;
            o_py    <= '0;
            o_tx    <= '0;
            o_ty    <= '0;
            o_frame <= '0;
            o_valid <= '0;
        end else begin
            o_px    <= i_px;
            o_py    <= i_py;
            o_tx    <= tx_next;
            o_ty    <= ty_next;
            o_frame <= frame_next;
            o_valid <= valid_next;
        end
    end

endmodule

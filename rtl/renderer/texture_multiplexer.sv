import dino_pkg::*;

// =============================================================================
// This module will iterate through rectangles with:
//    - `<i_txs[i], t_tys[i]>`    is the lower corner of the rect
//    - `<TEX_WIDTH, TEX_HEIGHT>` is size of the rect
//    - `i_frames[i]`             is the animaiton frame of the rect
// and then select the first one containing input points: `i_px`, `i_py`
// =============================================================================

module texture_multiplexer #(
    parameter   OBJECT_COUNT,
                TEX_WIDTH,
                TEX_HEIGHT,
                FRAME_WIDTH,
                OBJECT_COUNT_WIDTH = $clog2(OBJECT_COUNT)
) (
    input i_clk,
    input i_rst,

    input [SCREEN_COORD_WIDTH-1: 0] i_px,
    input [SCREEN_COORD_WIDTH-1: 0] i_py,

    input [OBJECT_COUNT_WIDTH-1: 0][COORD_WIDTH-1: 0] i_txs,
    input [OBJECT_COUNT_WIDTH-1: 0][COORD_WIDTH-1: 0] i_tys,
    input [OBJECT_COUNT_WIDTH-1: 0][FRAME_WIDTH-1: 0] i_frames,

    output logic [SCREEN_COORD_WIDTH-1: 0] o_px,
    output logic [SCREEN_COORD_WIDTH-1: 0] o_py,
    output logic [COORD_WIDTH-1       : 0] o_tx,
    output logic [COORD_WIDTH-1       : 0] o_ty,
    output logic [SCREEN_COORD_WIDTH-1: 0] o_frame,
    output logic                           o_valid
);
    localparam logic[SCREEN_COORD_WIDTH: 0] IMG_WIDTH  = (SCREEN_COORD_WIDTH+1)'(TEX_WIDTH );
    localparam logic[SCREEN_COORD_WIDTH: 0] IMG_HEIGHT = (SCREEN_COORD_WIDTH+1)'(TEX_HEIGHT);

    // ----------------------------------------------------------------- //
    // Compute intersections
    // ----------------------------------------------------------------- //
    logic[SCREEN_COORD_WIDTH: 0] px_wide;
    logic[SCREEN_COORD_WIDTH: 0] py_wide;
    

    logic[OBJECT_COUNT_WIDTH-1: 0][SCREEN_COORD_WIDTH: 0] tx; 
    logic[OBJECT_COUNT_WIDTH-1: 0][SCREEN_COORD_WIDTH: 0] ty; 

    logic[OBJECT_COUNT_WIDTH-1: 0] intersected;

    always_comb begin
        px_wide = {i_px, 1'b0};
        py_wide = {i_py, 1'b0};

        for (int i = 0; i < OBJECT_COUNT; i++) begin
            tx[i] = {SCREEN_COORD_WIDTH'($signed(i_txs[i]) >>> FRACTIONAL_PART_WIDTH), 1'b0} - px_wide;
            ty[i] = {SCREEN_COORD_WIDTH'($signed(i_tys[i]) >>> FRACTIONAL_PART_WIDTH), 1'b0} - py_wide;


            intersected[i] = 
                    (tx[i] >= '0) && (tx[i] < IMG_WIDTH) &&
                    (ty[i] >= '0) && (ty[i] < IMG_HEIGHT);
        end
    end 

    
    // ----------------------------------------------------------------- //
    // Select the rectangle
    // ----------------------------------------------------------------- //
    logic [SCREEN_COORD_WIDTH-1: 0] px_next;
    logic [SCREEN_COORD_WIDTH-1: 0] py_next;
    logic [COORD_WIDTH-1       : 0] tx_next;
    logic [COORD_WIDTH-1       : 0] ty_next;
    logic [SCREEN_COORD_WIDTH-1: 0] frame_next;
    logic                           valid_next;

    always_comb begin
        valid_next = |intersected;

        px_next    = i_px; 
        py_next    = i_px;

        tx_next    = '0; 
        ty_next    = '0; 
        frame_next = '0;     

        for(int i = 0; i < OBJECT_COUNT; i++) begin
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
            o_px    <= px_next;
            o_py    <= py_next;
            o_tx    <= tx_next;
            o_ty    <= ty_next;
            o_frame <= frame_next;
            o_valid <= valid_next;
        end
    end

endmodule
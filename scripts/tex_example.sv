// =============================================================================
// tex_example.sv  --  sprite sampler template
//
// Placeholders filled by the sprite generator:
//   IMG_W        integer literal, sprite width in texels
//   IMG_H        integer literal, sprite height in texels
//   COLOR_ROWS   comma-separated row literals, TOP row first
//   TRNSP_ROWS   comma-separated row literals, TOP row first
//
// Row literal format: IMAGE_WIDTH'b<bits>, written LEFT-to-RIGHT exactly as the
// sprite looks on screen (leftmost texel is the MSB). texture_controller flips the
// index internally, so what you type is what you see.
// =============================================================================
import dino_pkg::*;

module tex_example #(
    parameter screen_color TARGET_COLOR = SCREEN_COLOR_FG
) (
    input  wire                          i_clk,
    input  wire                          i_rst,

    input  wire                          i_valid,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px,
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py,

    input  wire [COORD_WIDTH-1:0]        i_tx,
    input  wire [COORD_WIDTH-1:0]        i_ty,

    output logic                         o_valid,
    output screen_color                  o_color,
    output logic                         o_trnsp
);

// ---- Geometry ---------------------------------------------------------------
    localparam int IMAGE_WIDTH  = <IMG_W>;
    localparam int IMAGE_HEIGHT = <IMG_H>;

    localparam int UY_W = (IMAGE_HEIGHT > 1) ? $clog2(IMAGE_HEIGHT) : 1;

// ---- Texture ROM ------------------------------------------------------------
// Ascending index range [0:H-1] so the assignment pattern below reads
// top-to-bottom, matching the sprite. COLOR_LUT[r][c]: 1 = TARGET_COLOR.
// TRNSP_LUT[r][c]: 1 = transparent.
    /* verilator lint_off ASCRANGE */
    localparam logic [0:IMAGE_HEIGHT-1][IMAGE_WIDTH-1:0] COLOR_LUT = '{
<COLOR_ROWS>
    };

    localparam logic [0:IMAGE_HEIGHT-1][IMAGE_WIDTH-1:0] TRNSP_LUT = '{
<TRNSP_ROWS>
    };
    /* verilator lint_on ASCRANGE */

// ---- Row fetch --------------------------------------------------------------
    logic [IMAGE_WIDTH-1:0] hline_color;
    logic [IMAGE_WIDTH-1:0] hline_trnsp;
    logic [UY_W-1:0]        uy;

    // uy is guaranteed in range by texture_controller (it forces 0 when the pixel
    // is outside the sprite), so a direct index is safe here.
    always_comb begin
        hline_color = COLOR_LUT[uy];
        hline_trnsp = TRNSP_LUT[uy];
    end

// ---- Controller -------------------------------------------------------------
    texture_controller #(
        .IMAGE_WIDTH  (IMAGE_WIDTH),
        .IMAGE_HEIGHT (IMAGE_HEIGHT),
        .TARGET_COLOR (TARGET_COLOR)
    ) u_ctrl (
        .i_clk        (i_clk),
        .i_rst        (i_rst),
        .i_valid      (i_valid),
        .i_px         (i_px),
        .i_py         (i_py),
        .i_tx         (i_tx),
        .i_ty         (i_ty),
        .hline_color  (hline_color),
        .hline_trnsp  (hline_trnsp),
        .uy           (uy),
        .o_valid      (o_valid),
        .o_color      (o_color),
        .o_trnsp      (o_trnsp)
    );

endmodule
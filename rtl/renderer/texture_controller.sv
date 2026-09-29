import dino_pkg::*;

// =============================================================================
// texture_controller.sv
// An controller for texture sampling that manages the 
// - positioning
// - out-of bounds scenario
//// =============================================================================

module texture_controller #(
    parameter  int          IMAGE_WIDTH  = 8,
    parameter  int          IMAGE_HEIGHT = 8,
    parameter  screen_color TARGET_COLOR = SCREEN_COLOR_FG,
    // Index widths, derived. Declared here so they can size the ports.
    localparam int          UX_W         = (IMAGE_WIDTH  > 1) ? $clog2(IMAGE_WIDTH)  : 1,
    localparam int          UY_W         = (IMAGE_HEIGHT > 1) ? $clog2(IMAGE_HEIGHT) : 1
) (
    input  wire                          i_clk,
    input  wire                          i_rst,

    input  wire                          i_valid,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px, // Pixel position
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py, // Pixel position

    input  wire [COORD_WIDTH-1:0]        i_tx, // Texture position 
    input  wire [COORD_WIDTH-1:0]        i_ty, // Texture posiiton

    // Texture row supplied by the parent LUT, selected by uy.
    input  wire [IMAGE_WIDTH-1:0]        hline_color,
    input  wire [IMAGE_WIDTH-1:0]        hline_trnsp,

    output logic [UY_W-1:0]              uy,

    output logic                         o_valid,
    output screen_color                  o_color,
    output logic                         o_trnsp
);

    localparam int TX_INT_W = COORD_WIDTH - FRACTIONAL_PART_WIDTH;
    localparam int DW       = ((SCREEN_COORD_WIDTH > TX_INT_W) ? SCREEN_COORD_WIDTH
                                                               : TX_INT_W) + 2;

    logic signed [DW-1:0] tx_int, ty_int;
    logic signed [DW-1:0] dx, dy;

    logic [UX_W-1:0]      ux;
    logic                 in_bounds;

    screen_color          color_next;
    logic                 trnsp_next;

    always_comb begin
        tx_int    = DW'($signed(i_tx) >>> FRACTIONAL_PART_WIDTH);
        ty_int    = DW'($signed(i_ty) >>> FRACTIONAL_PART_WIDTH);

        dx        = DW'(signed'({1'b0, i_px})) - tx_int;
        dy        = DW'(signed'({1'b0, i_py})) - ty_int;

        in_bounds = (dx >= 0) && (dx < DW'(IMAGE_WIDTH))
                 && (dy >= 0) && (dy < DW'(IMAGE_HEIGHT));

        ux        = in_bounds ? UX_W'(dx) : '0;
        uy        = in_bounds ? UY_W'(dy) : '0;
    end

    // Sample the row the parent returned.
    always_comb begin
        if (!in_bounds) begin
            color_next = SCREEN_COLOR_NONE;
            trnsp_next = 1'b1;
        end else begin
            color_next = hline_color[UX_W'(IMAGE_WIDTH-1) - ux] ? TARGET_COLOR
                                                                : SCREEN_COLOR_NONE;
            trnsp_next = hline_trnsp[UX_W'(IMAGE_WIDTH-1) - ux];
        end
    end

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            o_valid <= 1'b0;
            o_color <= SCREEN_COLOR_NONE;
            o_trnsp <= 1'b1;
        end else begin
            o_valid <= i_valid;
            if (i_valid) begin
                o_color <= color_next;
                o_trnsp <= trnsp_next;
            end
        end
    end

endmodule
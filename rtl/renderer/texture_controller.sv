import dino_pkg::*;

// =============================================================================
// Pixel sampler of one texture: tells whether the screen pixel `(i_px, i_py)` is an opaque pixel of a texture placed at `(i_tx, i_ty)`.
// The pixel rows live in the parent ROM: this module outputs the row index `uy` and samples the row `hline_trnsp` the parent returns for it, one clock later (a synchronous ROM).
//
// - the texture origin is its bottom-left corner, `(0, 0)` of the screen is bottom-left and y grows upwards.
// - `i_tx` / `i_ty` are fixed point (`FRACTIONAL_PART_WIDTH` fractional bits), the fraction is dropped (floor).
// - `hline_trnsp` bit `IMAGE_WIDTH-1` is the left-most pixel, a set bit is a transparent pixel.
// - an opaque pixel is output as `TARGET_COLOR`, the texture carries no color of its own.
// - two pipeline stages (two clocks of latency): stage 1 registers the column / bounds flag while the parent's ROM reads the row asked by `uy`, stage 2 samples the row `hline_trnsp` (registered by the ROM, so it is in step with stage 1) and registers the result. `o_valid` is `i_valid` delayed by two clocks.
//
// Corner cases:
// - a pixel outside of the `IMAGE_WIDTH x IMAGE_HEIGHT` rectangle is transparent with color `SCREEN_COLOR_NONE`, `uy` is 0.
// - `uy` is combinational (it belongs to the pixel presented now) and `hline_trnsp` has to be the row of `uy` of the previous clock: it is a registered output of the parent's ROM.
// - the origin is a signed number, so the integer part of `i_tx` / `i_ty` is limited to `COORD_WIDTH - FRACTIONAL_PART_WIDTH` bits: an origin right of that range wraps to a negative one and the texture disappears.
// - `o_color` / `o_trnsp` hold their values while `i_valid` is low.
// - reset sets the output to transparent and not valid.
// =============================================================================

module texture_controller #(
    parameter  int          IMAGE_WIDTH  = 8,
    parameter  int          IMAGE_HEIGHT = 8,
    parameter  screen_color TARGET_COLOR = SCREEN_COLOR_FG,
               int          UX_WIDTH        = (IMAGE_WIDTH  > 1) ? $clog2(IMAGE_WIDTH)  : 1,
               int          UY_WIDTH        = (IMAGE_HEIGHT > 1) ? $clog2(IMAGE_HEIGHT) : 1
) (
    input  wire                          i_clk,
    input  wire                          i_rst,

    input  wire                          i_valid,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px, // Pixel position
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py, // Pixel position

    input  wire [COORD_WIDTH-1:0]        i_tx, // Texture position 
    input  wire [COORD_WIDTH-1:0]        i_ty, // Texture posiiton

    // Texture row from the parent's synchronous ROM, read at `uy` one clock ago.
    input  wire [IMAGE_WIDTH-1:0]        hline_trnsp,

    output logic [UY_WIDTH-1:0]          uy,

    output logic                         o_valid,
    output screen_color                  o_color,
    output logic                         o_trnsp
);
    localparam int TX_INT_WIDTH = COORD_WIDTH - FRACTIONAL_PART_WIDTH;
    localparam int DELTA_WIDTH  = ((SCREEN_COORD_WIDTH > TX_INT_WIDTH) ? SCREEN_COORD_WIDTH
                                                               : TX_INT_WIDTH) + 2;

    logic signed [DELTA_WIDTH-1:0] tx_int, ty_int;
    logic signed [DELTA_WIDTH-1:0] dx, dy;

    // Stage 1 (coordinates -> row address), registered
    logic [UX_WIDTH-1:0]  ux, ux_q;
    logic [UY_WIDTH-1:0]  uy_next;
    logic                 in_bounds, in_bounds_q;
    logic                 valid_q;

    // Stage 2 (row -> pixel), registered
    logic [IMAGE_WIDTH-1:0] hline_rev;
    logic                   pix_trnsp;

    always_comb begin
        tx_int    = DELTA_WIDTH'($signed(i_tx) >>> FRACTIONAL_PART_WIDTH);
        ty_int    = DELTA_WIDTH'($signed(i_ty) >>> FRACTIONAL_PART_WIDTH);

        dx        = DELTA_WIDTH'(signed'({1'b0, i_px})) - tx_int;
        dy        = DELTA_WIDTH'(signed'({1'b0, i_py})) - ty_int;

        in_bounds = (dx >= 0) && (dx < DELTA_WIDTH'(IMAGE_WIDTH))
                 && (dy >= 0) && (dy < DELTA_WIDTH'(IMAGE_HEIGHT));

        ux        = in_bounds ? UX_WIDTH'(dx) : '0;
        uy_next   = in_bounds ? UY_WIDTH'(dy) : '0;
    end

    // The row address goes to the parent's synchronous ROM: it reads the row at the same clock edge as stage 1 registers.
    assign uy = uy_next;

    // Stage 1
    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            valid_q     <= 1'b0;
            in_bounds_q <= 1'b0;
            ux_q        <= '0;
        end else begin
            valid_q     <= i_valid;
            if (i_valid) begin
                in_bounds_q <= in_bounds;
                ux_q        <= ux;
            end
        end
    end

    // Left-most pixel is the MSB: reverse by wiring so the pixel select is a plain mux, with no `W-1-ux` subtract.
    always_comb begin
        for (int i = 0; i < IMAGE_WIDTH; i++)
            hline_rev[i] = hline_trnsp[IMAGE_WIDTH-1-i];
        pix_trnsp = !in_bounds_q || hline_rev[ux_q];
    end

    // Stage 2: LUT read + pixel select.
    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            o_valid <= 1'b0;
            o_color <= SCREEN_COLOR_NONE;
            o_trnsp <= 1'b1;
        end else begin
            o_valid <= valid_q;
            if (valid_q) begin
                o_color <= pix_trnsp ? SCREEN_COLOR_NONE : TARGET_COLOR;
                o_trnsp <= pix_trnsp;
            end
        end
    end

endmodule
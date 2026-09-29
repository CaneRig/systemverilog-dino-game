// Deliberately broken texture, used only to prove the testbench's checks
// actually catch a bug instead of passing vacuously. Never part of the real
// texture set: it lives outside rtl/renderer/textures and is only pulled in
// by `gen_dut.py --with-canary` (see test_canary_catches_bad_bounds).
//
// Unlike every real tex_* module, this one does NOT go through
// texture_controller's bounds check -- it reports opaque everywhere,
// regardless of i_px/i_py. check_out_of_bounds must fail on it.
import dino_pkg::*;

module tex_canary_bad_bounds #(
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

    localparam int IMAGE_WIDTH  = 8;
    localparam int IMAGE_HEIGHT = 8;

    // Silence unused-input warnings; a real texture would use these to
    // compute in-bounds/out-of-bounds, this one just ignores them.
    wire unused = &{i_px, i_py, i_tx, i_ty};

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            o_valid <= 1'b0;
            o_color <= SCREEN_COLOR_NONE;
            o_trnsp <= 1'b1;
        end else begin
            o_valid <= i_valid;
            if (i_valid) begin
                o_color <= TARGET_COLOR;
                o_trnsp <= 1'b0;  // always opaque -- the bug
            end
        end
    end

endmodule

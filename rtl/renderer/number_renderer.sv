import dino_pkg::*;

module number_renderer #(
    parameter int           INPUT_VALUE_MAX = 1000,
              int           DIGIT_COUNT     = 3,
              screen_color  TARGET_COLOR    = SCREEN_COLOR_FG,
              int           ANCHOR_X        = 1,
              int           ANCHOR_Y        = 1,
              int           DIGIT_SPACING   = 8, // 6(width)+2(space), TODO: extract to separate parameter
    localparam int          INPUT_VALUE_W   = $clog2(INPUT_VALUE_MAX)
) (
    input                            i_clk,
    input                            i_rst,
    input                            i_valid,

    input  [SCREEN_COORD_WIDTH-1:0]  i_x,
    input  [SCREEN_COORD_WIDTH-1:0]  i_y,
    input  [INPUT_VALUE_W-1:0]       i_number,

    output screen_color              o_pixel,
    output logic                     o_trnsp,
    output logic                     o_valid
);

    if (INPUT_VALUE_MAX > 10**DIGIT_COUNT)
        $error("INPUT_VALUE_MAX doesn't fit in DIGIT_COUNT digits");

    screen_color local_color [DIGIT_COUNT];
    logic        [DIGIT_COUNT-1:0] valids;
    logic        [DIGIT_COUNT-1:0] trnsps;

    genvar i;
    generate
        for (i = 0; i < DIGIT_COUNT; i++) begin : gen
            // Independent per-digit divide (not chained) -- flat critical path
            // regardless of DIGIT_COUNT, at the cost of one divider per digit.
            localparam int LOCAL_POWER = 10**(DIGIT_COUNT - 1 - i);

            logic [3:0] local_digit;
            assign local_digit = (i_number / LOCAL_POWER) % 10;

            localparam LOCAL_ANCHOR_X = (ANCHOR_X + i*DIGIT_SPACING) <<< FRACTIONAL_PART_WIDTH;
            localparam LOCAL_ANCHOR_Y = (ANCHOR_Y                  ) <<< FRACTIONAL_PART_WIDTH;

            tex_number #(.TARGET_COLOR(TARGET_COLOR)) u_chr_smplr (
                .i_clk   (i_clk),
                .i_rst   (i_rst),
                .i_valid (i_valid),
                .i_px    (i_x),
                .i_py    (i_y),
                .i_tx    (LOCAL_ANCHOR_X),
                .i_ty    (LOCAL_ANCHOR_Y),
                .i_frame (local_digit),
                .o_color (local_color[i]),
                .o_valid (valids[i]),
                .o_trnsp (trnsps[i])
            );
        end
    endgenerate

    // Digits never overlap on screen, so at most one is opaque per pixel (same rule as tex_number.sv)
    always_comb begin
        o_pixel = SCREEN_COLOR_NONE;
        o_valid = |valids;
        o_trnsp = 1'b1;
        for (int i = 0; i < DIGIT_COUNT; i++) begin
            if (valids[i] && !trnsps[i]) begin
                o_pixel = local_color[i];
                o_trnsp = 1'b0;
            end
        end
    end

endmodule
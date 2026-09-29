import dino_pkg::*;

module number_renderer #(
    parameter int           INPUT_VALUE_MAX = 1000,
              int           DIGIT_COUNT     = 3,
              screen_color  TARGET_COLOR    = SCREEN_COLOR_FG,
              int           ANCHOR_X        = 1,
              int           ANCHOR_Y        = 1,
              int           DIGIT_SPACING   = 11, // 9(width)+2(space)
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

    localparam int DIGIT_WIDTH_PX = 9;

    initial begin
        assert (INPUT_VALUE_MAX <= 10**DIGIT_COUNT)
            else $error("INPUT_VALUE_MAX (%0d) doesn't fit in DIGIT_COUNT (%0d) digits",
                        INPUT_VALUE_MAX, DIGIT_COUNT);
        assert (DIGIT_SPACING >= DIGIT_WIDTH_PX)
            else $error("DIGIT_SPACING (%0d) is narrower than the %0dpx glyph -- adjacent digits will overlap and fuse together",
                        DIGIT_SPACING, DIGIT_WIDTH_PX);
    end

    screen_color local_color [DIGIT_COUNT];
    logic        [DIGIT_COUNT-1:0] valids;
    logic        [DIGIT_COUNT-1:0] trnsps;

    genvar i;
    generate
        for (i = 0; i < DIGIT_COUNT; i++) begin : gen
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

    // i_number's port is INPUT_VALUE_W bits wide, which is only guaranteed to
    // *hold* values up to INPUT_VALUE_MAX-1, not to reject anything wider
    // (e.g. INPUT_VALUE_MAX=1000 needs 10 bits, which also fits up to 1023).
    // A caller driving something out of range would silently show a
    // wrong/truncated number instead of an obviously broken one, so check it.
    always_ff @(posedge i_clk) begin
        if (i_valid) begin
            assert (i_number < INPUT_VALUE_MAX)
                else $error("i_number=%0d is out of range for INPUT_VALUE_MAX=%0d, displayed digits will be wrong",
                            i_number, INPUT_VALUE_MAX);
        end
    end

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
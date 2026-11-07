import dino_pkg::*;

// =============================================================================
// Board test for the VGA output on the Altera DE10-Lite (MAX10). Nothing but the VGA is used.
// Set it as the top-level entity instead of `board_specific_top` (same ports and pins) to check the timing
// of `vga_signal_generator` (640x480 @ 60 Hz) and the position of the game picture on a real monitor.
// The clock comes from the same PLL as in `game_top.sv` (CLOCK_HS), the reset is held until it locks.
//
// vga_signal_generator gives, for every pixel, the game coordinate (x, y) and whether it is inside of the picture
// (SCREEN_WIDTH_PURE x SCREEN_HEIGH, centered). The test colors the pixels from these alone:
//   inside the picture   the pattern selected with the switches
//   outside of it        dark blue, so the position and the size of the picture are seen on the monitor
// The color is registered, so hs and vs are delayed by one clock to stay aligned with it.
//
// Switches:
//   SW[2:0]  pattern:  0 - 8 color bars (white, yellow, cyan, green, magenta, red, blue, black)
//                      1 - gradient: red grows with x, green with y (up), blue is half
//                      2 - checkerboard of 16x16 pixels
//                      3 - one pixel frame on the very edge of the picture (all four sides must be seen)
//                      4 - grid every 32 pixels
//                      5 - solid white
//                      6 - solid black
//                      7 - diagonal stripes of 16 pixels
//
// LEDs:
//   LEDR[2:0]  the pattern switches
//   LEDR[8]    blinks (toggles every 30 frames), so a frame rate of about 60 Hz means 1 s per blink
//   LEDR[9]    the PLL is locked
//   the rest is off
//
// The keyboard and the audio are not used.
// =============================================================================

module top_vga_test (
    input         MAX10_CLK1_50,

    input  [1 :0] i_KEY,
    input  [9 :0] i_SW,
    output [9 :0] o_LEDR,

    output        o_VGA_HS,
    output        o_VGA_VS,
    output [3 :0] o_VGA_R,
    output [3 :0] o_VGA_G,
    output [3 :0] o_VGA_B,

    inout  [35:0] io_GPIO
);
    // ----------------------------------------------------------------- //
    // Key bindings
    // ----------------------------------------------------------------- //

    localparam KEY_RST = 0;

    localparam SW_PATTERN = 0;  // 3 bits

    localparam PAT_BARS     = 3'd0;
    localparam PAT_GRADIENT = 3'd1;
    localparam PAT_CHECKER  = 3'd2;
    localparam PAT_FRAME    = 3'd3;
    localparam PAT_GRID     = 3'd4;
    localparam PAT_WHITE    = 3'd5;
    localparam PAT_BLACK    = 3'd6;
    localparam PAT_STRIPES  = 3'd7;

    localparam COLOR_WIDTH      = 4;    // bits per color channel of the board
    localparam BLINK_FRAMES = 30;

    // ----------------------------------------------------------------- //
    // Clock and reset
    // ----------------------------------------------------------------- //

    logic pll_clk, pll_locked;
    logic rst;

    pll u_pll (
        .inclk0 ( MAX10_CLK1_50 ),
        .areset ( 1'b0          ),

        .c0     ( pll_clk       )
    );

    assign rst = ~i_KEY[KEY_RST] | ~pll_locked; // keys are inverted

    // ----------------------------------------------------------------- //
    // VGA timing
    // ----------------------------------------------------------------- //

    logic[SCREEN_COORD_WIDTH-1: 0] x, y;
    logic                          new_frame, in_render;
    logic                          hs, vs;

    vga_signal_generator u_vga (
        .i_clk          ( pll_clk   ),
        .i_rst          ( rst       ),
        .i_tick         ( 1'b0      ),

        .o_x            ( x         ),
        .o_y            ( y         ),
        .o_new_frame    ( new_frame ),
        .o_in_render    ( in_render ),
        .o_hs           ( hs        ),
        .o_vs           ( vs        )
    );

    // ----------------------------------------------------------------- //
    // Patterns: x_rel is the column of the picture, 0 .. SCREEN_WIDTH_PURE - 1
    // ----------------------------------------------------------------- //

    logic[SCREEN_COORD_WIDTH-1: 0] x_rel;
    logic[2: 0]                    bar;
    logic[2: 0]                    bar_rgb;     // one bit per channel
    logic[3*COLOR_WIDTH-1: 0]          pixel;       // {r, g, b}

    assign x_rel = x - SCREEN_COORD_WIDTH'(NO_RENDER_X_BORDERS);
    assign bar   = 3'(x_rel >> $clog2(SCREEN_WIDTH_PURE / 8));

    always_comb begin
        case(bar)
            3'd0:    bar_rgb = 3'b111;
            3'd1:    bar_rgb = 3'b110;
            3'd2:    bar_rgb = 3'b011;
            3'd3:    bar_rgb = 3'b010;
            3'd4:    bar_rgb = 3'b101;
            3'd5:    bar_rgb = 3'b100;
            3'd6:    bar_rgb = 3'b001;
            default: bar_rgb = 3'b000;
        endcase
    end

    always_comb begin
        case(i_SW[SW_PATTERN +: 3])
            PAT_BARS:     pixel = {{COLOR_WIDTH{bar_rgb[2]}}, {COLOR_WIDTH{bar_rgb[1]}}, {COLOR_WIDTH{bar_rgb[0]}}};
            PAT_GRADIENT: pixel = {x_rel[$clog2(SCREEN_WIDTH_PURE)-1 -: COLOR_WIDTH],
                                   y[$clog2(SCREEN_HEIGH)-1 -: COLOR_WIDTH],
                                   1'b1, {(COLOR_WIDTH-1){1'b0}}};
            PAT_CHECKER:  pixel = {3*COLOR_WIDTH{x_rel[4] ^ y[4]}};
            PAT_FRAME:    pixel = {3*COLOR_WIDTH{
                                        x == SCREEN_COORD_WIDTH'(NO_RENDER_X_BORDERS) ||
                                        x == SCREEN_COORD_WIDTH'(SCREEN_WIDTH - 1)    ||
                                        y == '0                                       ||
                                        y == SCREEN_COORD_WIDTH'(SCREEN_HEIGH - 1)    }};
            PAT_GRID:     pixel = {3*COLOR_WIDTH{x_rel[4: 0] == '0 || y[4: 0] == '0}};
            PAT_WHITE:    pixel = '1;
            PAT_BLACK:    pixel = '0;
            default:      pixel = {3*COLOR_WIDTH{x_rel[4] ^ y[4] ^ (x_rel[3: 0] + y[3: 0] > 4'd15)}};
        endcase
    end

    // ----------------------------------------------------------------- //
    // Output: registered color, hs & vs delayed to match
    // ----------------------------------------------------------------- //

    localparam logic[3*COLOR_WIDTH-1: 0] BACKGROUND = {{COLOR_WIDTH{1'b0}}, {COLOR_WIDTH{1'b0}}, 1'b0, {(COLOR_WIDTH-1){1'b1}}}; // dark blue

    logic[3*COLOR_WIDTH-1: 0] color;
    logic                 hs_out, vs_out;

    always_ff @(posedge pll_clk) begin
        if(rst)
            color <= '0;
        else
            color <= in_render ? pixel : BACKGROUND;
    end

    delayer #(
        .CLOCKS     ( 1         ),
        .WIDTH      ( 2         ),
        .RESET_DATA ( 2'b11     )
    ) u_sync_delay (
        .i_clk      ( pll_clk   ),
        .i_rst      ( rst       ),
        .i_valid    ( 1'b1      ),
        .i_data     ( {hs, vs}  ),

        .o_valid    (           ),
        .o_data     ( {hs_out, vs_out} )
    );

    assign {o_VGA_R, o_VGA_G, o_VGA_B} = color;
    assign o_VGA_HS = hs_out;
    assign o_VGA_VS = vs_out;

    // ----------------------------------------------------------------- //
    // LEDs: a frame counter blinks about once per second
    // ----------------------------------------------------------------- //

    logic[$clog2(BLINK_FRAMES)-1: 0] frame_counter;
    logic                            blink;

    always_ff @(posedge pll_clk) begin
        if(rst) begin
            frame_counter <= '0;
            blink         <= 1'b0;
        end else if(new_frame) begin
            if(frame_counter == BLINK_FRAMES - 1) begin
                frame_counter <= '0;
                blink         <= ~blink;
            end else begin
                frame_counter <= frame_counter + 1'b1;
            end
        end
    end

    assign o_LEDR = {pll_locked, blink, 5'b0, i_SW[SW_PATTERN +: 3]};

endmodule

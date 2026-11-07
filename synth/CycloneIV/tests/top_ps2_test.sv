import dino_pkg::*;

// =============================================================================
// Board test for the PS/2 keyboard on the Altera DE10-Lite (MAX10). Nothing but the keyboard is used.
// Use it instead of `topmodule.sv` (same top name `board_specific_top`, same pins) to check the
// keyboard and the scan code tables on real hardware.
//
// Wiring:
//   io_GPIO[0]   PS/2 clock
//   io_GPIO[1]   PS/2 data
//   MAX10_CLK1_50  the 50 MHz board clock is used as is (no PLL), the PS/2 modules get it as CLOCK_FREQ
//   KEY[0]         reset (the keys are inverted)
//
// Two receivers see the same PS/2 lines:
//   u_raw   ps2_keyboard_driver, the bytes of the correct frames, no decoding
//   u_proc  ps2_keyboard, the decoded keys (jump, duck, pause)
//
// Switches:
//   SW[0]   LEDs show:  0 - decoded keys,  1 - raw driver output
//   SW[1]   scan code set of the decoder: 0 - set 2 (as sent by the keyboard), 1 - set 1
//
// LEDs:
//   SW[0] = 0   LEDR[0] jump, LEDR[1] duck, LEDR[2] pause (lit while the key is held), the rest is off
//   SW[0] = 1   LEDR[7:0] last received byte, LEDR[9:8] frame counter (wraps), changes on every correct frame
//
// VGA is not used, its outputs are tied to 0.
// =============================================================================

module top_ps2_test (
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

    localparam GPIO_PS2_CLK  = 0;
    localparam GPIO_PS2_DATA = 1;

    localparam SW_RAW    = 0;
    localparam SW_KEYSET = 1;

    localparam CLK_FREQ = 50_000_000;

    // ----------------------------------------------------------------- //
    // Setup clock divider
    // The initial clock of the DE10MaxLite is 50MHz, while game requires `CLOCK_HS`=25.125MHz
    // ----------------------------------------------------------------- //

    logic pll_clk;
	 
    pll u_pll(
        .inclk0 (  MAX10_CLK1_50 ),
        .areset (  1'b0          ),
    
        .c0     ( pll_clk        )
    );

    // ----------------------------------------------------------------- //
    // Wires
    // ----------------------------------------------------------------- //

    logic rst;
    logic ps2_clk, ps2_data;

    logic[9: 0] raw_data;
    logic[9: 0] proc_data;

    assign rst      = ~i_KEY[KEY_RST]; // keys are inverted
    assign ps2_clk  = io_GPIO[GPIO_PS2_CLK];
    assign ps2_data = io_GPIO[GPIO_PS2_DATA];

    assign o_LEDR   = i_SW[SW_RAW] ? raw_data : proc_data;

    // VGA is not used
    assign o_VGA_HS = 1'b0;
    assign o_VGA_VS = 1'b0;
    assign o_VGA_R  = '0;
    assign o_VGA_G  = '0;
    assign o_VGA_B  = '0;

    // ----------------------------------------------------------------- //
    // Raw PS/2 receiver
    // ----------------------------------------------------------------- //

    ps2_keyboard_driver #(
        .CLOCK_FREQ     ( CLK_FREQ            )
    ) u_raw (
        .i_clk          ( pll_clk                 ),
        .i_rst          ( rst                 ),

        .i_ps2_clk      ( ps2_clk             ),
        .i_ps2_data     ( ps2_data            ),

        .o_ps2_data     ( raw_data[7: 0]      ),
        .o_ps2_id       ( raw_data[9: 8]      )
    );

    // ----------------------------------------------------------------- //
    // PS/2 keyboard
    // ----------------------------------------------------------------- //

    ps2_keyboard #(
        .CLOCK_FREQ     ( CLK_FREQ            )
    ) u_proc (
        .i_clk          ( pll_clk                 ),
        .i_rst          ( rst                 ),

        .i_ps2_clk      ( ps2_clk             ),
        .i_ps2_data     ( ps2_data            ),
        .i_scan_code    ( i_SW[SW_KEYSET]     ),

        .o_key_jump     ( proc_data[0]        ),
        .o_key_duck     ( proc_data[1]        ),
        .o_key_pause    ( proc_data[2]        )
    );

    assign proc_data[9: 3] = '0;

endmodule

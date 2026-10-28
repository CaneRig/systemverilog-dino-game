module board_specific_top (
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
    localparam GPIO_AU_PWM   = 10;

    // ----------------------------------------------------------------- //
    // Clock and reset
    // ----------------------------------------------------------------- //

    logic pll_clk;

    pll u_pll (
        .inclk0 ( MAX10_CLK1_50 ),
        .areset ( 1'b0          ),

        .c0     ( pll_clk       ),
        .locked ( pll_locked    )
    );

    // ----------------------------------------------------------------- //
    // Topmodule instantiation
    // ----------------------------------------------------------------- //

    game_top u_top (
        .i_clk          ( pll_clk                 ),
        .i_rst          ( ~i_KEY[KEY_RST]         ), // keys are inverted
        .i_ps2_clk      ( io_GPIO[GPIO_PS2_CLK  ] ),
        .i_ps2_data     ( io_GPIO[GPIO_PS2_DATA ] ),
        .o_vga_r        ( o_VGA_R                 ),
        .o_vga_g        ( o_VGA_G                 ),
        .o_vga_b        ( o_VGA_B                 ),
        .o_vga_hs       ( o_VGA_HS                ),
        .o_vga_vs       ( o_vga_vs                ),
        .o_au_sample    ( io_GPIO[GPIO_AU_PWM]    )
    );

endmodule
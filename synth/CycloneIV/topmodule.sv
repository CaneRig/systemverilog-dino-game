module topmodule (
    input         i_CLK,

    input  [1 :0] i_KEY,
    output [9 :0] o_LEDR,

    output        o_VGA_HS,
    output        o_VGA_VS,
    output        o_VGA_R,
    output        o_VGA_G,
    output        o_VGA_B,

    inout  [13:0] io_GPIO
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
        .inclk0 ( i_CLK			),
        .areset ( 1'b0          ),

        .c0     ( pll_clk       )
    );

    // ----------------------------------------------------------------- //
    // Topmodule instantiation
    // ----------------------------------------------------------------- //
	 
    logic[3 :0] vga_r;
    logic[3 :0] vga_g;
    logic[3 :0] vga_b;
	 
	 assign o_VGA_R = |(vga_r[3:2]);
	 assign o_VGA_G = |(vga_g[3:2]);
	 assign o_VGA_B = |(vga_b[3:2]);

    game_top u_top (
        .i_clk          ( pll_clk                 ),
        .i_rst          ( ~i_KEY[KEY_RST]         ), // keys are inverted
        .i_ps2_clk      ( io_GPIO[GPIO_PS2_CLK  ] ),
        .i_ps2_data     ( io_GPIO[GPIO_PS2_DATA ] ),
        .o_vga_r        ( vga_r                   ),
        .o_vga_g        ( vga_g                   ),
        .o_vga_b        ( vga_b                   ),
        .o_vga_hs       ( o_VGA_HS                ),
        .o_vga_vs       ( o_vga_vs                ),
        .o_au_sample    ( io_GPIO[GPIO_AU_PWM]    )
    );

endmodule
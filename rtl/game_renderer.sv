//`include "enumerations.sv"
    
module game_renderer #(
    parameter   RENDER_WIDTH,
                OBSTICLE_COUNT,
                COLOR_DEPTH,
                COORD_WIDTH,
                DECOR_COUNT,
                SCORE_DX,
                SCORE_DY,
                HISCORE_DX,
                HISCORE_DY
) (
    input i_clk,
    input i_rst,
    input[RENDER_WIDTH-1: 0] i_dino,
    input[RENDER_WIDTH-1: 0][OBSTICLE_COUNT-1: 0] i_obsticles,
    input e_daytime i_daytime,
    input[15: 0] i_score,
    input[15: 0] i_hiscore,

    output[COLOR_DEPTH-1: 0] o_r,
    output[COLOR_DEPTH-1: 0] o_g,
    output[COLOR_DEPTH-1: 0] o_b,
    output o_hs,
    output o_vs
);

    // Vga signal generator
    logic[COORD_WIDTH-1: 0] x;
    logic[COORD_WIDTH-1: 0] y;

    vga_signal_generator#(
		  .COORD_WIDTH(COORD_WIDTH)
	 ) ins_vga_sgen (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .o_x(x),
        .o_y(y),
        .o_hs(o_hs),
        .o_vs(o_vs)
    );


    // Background generator
    logic[1: 0] background;
    logic[RENDER_WIDTH-1: 0][DECOR_COUNT-1: 0] decorations;

    background_generator#(
        .COORD_WIDTH(COORD_WIDTH),
        .RENDER_WIDTH(RENDER_WIDTH),
        .DECOR_COUNT(DECOR_COUNT)
    ) ins_bg_gen (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_x(x),
        .i_y(y),
        .i_daytime(i_daytime),

        .o_background(background),
        .o_decor(decorations)
    );

    
    // Screen overlayer
    logic[1: 0] overlay_pixel;
    logic overlay_valid;

    screen_overlay#(
        .RENDER_WIDTH(RENDER_WIDTH),
        .DECOR_COUNT(DECOR_COUNT),
        .OBSTICLE_COUNT(OBSTICLE_COUNT),
        .COORD_WIDTH(COORD_WIDTH)
    ) ins_scr_ovrl (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_x(x),
        .i_y(y),

        .i_background(background),
        .i_decor(decorations),
        .i_dino(i_dino),
        .i_obsticles(i_obsticles),

        .o_pixel(overlay_pixel),
        .o_valid(overlay_valid)
    );


    // Score renderer
    logic[1: 0] score_pixel;
    logic score_valid;

    number_renderer#(
        .DX(SCORE_DX),
        .DY(SCORE_DY),
        .COORD_WIDTH(COORD_WIDTH)
    ) ins_score_rndr (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_x(x),
        .i_y(y),
        .i_pixel(overlay_pixel),
        .i_valid(overlay_valid),
        .i_text(i_score),

        .o_pixel(score_pixel),
        .o_valid(score_pixel)
    );

    // Score renderer
    logic[1: 0] hiscore_pixel;
    logic hiscore_valid;

    number_renderer#(
        .DX(HISCORE_DX),
        .DY(HISCORE_DY),
        .COORD_WIDTH(COORD_WIDTH)
    ) ins_hiscore_rndr (
        .i_clk(clk),
        .i_rst(i_rst),
        .i_x(x),
        .i_y(y),
        .i_pixel(score_pixel),
        .i_valid(score_valid),
        .i_text(i_score),

        .o_pixel(hiscore_pixel),
        .o_valid(hiscore_valid)
    );

    // Color picker
    logic[COLOR_DEPTH-1: 0] r;
    logic[COLOR_DEPTH-1: 0] g;
    logic[COLOR_DEPTH-1: 0] b;

    color_picker#(
        .COLOR_DEPTH(COLOR_DEPTH)
    ) ins_color_pckr (
        .i_clk(i_clk),
        .i_rst(i_rst),
        .i_color(hiscore_pixel),
        .i_valid(hiscore_valid),
        .i_theme(i_daytime),
        
        .o_r(r),
        .o_g(g),
        .o_b(b)
    );


    // Output assignment
    assign o_r = r;
    assign o_g = g;
    assign o_b = b;

    
endmodule
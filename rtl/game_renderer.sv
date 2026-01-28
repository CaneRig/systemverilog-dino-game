module game_renderer (
    input i_clk,
    input i_rst,
    input[dino_config::RENDER_WIDTH-1: 0] i_dino,
    input[dino_config::OBSTICLE_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0] i_obsticles,
    input daytime_t i_daytime,
    input[15: 0] i_score,
    input[15: 0] i_hiscore,

    output[dino_config::COLOR_DEPTH-1: 0] o_r,
    output[dino_config::COLOR_DEPTH-1: 0] o_g,
    output[dino_config::COLOR_DEPTH-1: 0] o_b,
    output o_hs,
    output o_vs
);

    // Vga signal generator
    logic[dino_config::COORD_WIDTH-1: 0] x;
    logic[dino_config::COORD_WIDTH-1: 0] y;

    vga_signal_generator ins_vga_sgen (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .o_x(x),
        .o_y(y),
        .o_hs(o_hs),
        .o_vs(o_vs)
    );


    // Background generator
    logic[1: 0] background;
    logic[dino_config::DECOR_COUNT-1: 0][dino_config::RENDER_WIDTH-1: 0] decorations;

    background_generator ins_bg_gen (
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

    screen_overlay ins_scr_ovrl (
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

    number_renderer ins_score_rndr (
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

    number_renderer ins_hiscore_rndr (
        .i_clk(i_clk),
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
    logic[dino_config::COLOR_DEPTH-1: 0] r;
    logic[dino_config::COLOR_DEPTH-1: 0] g;
    logic[dino_config::COLOR_DEPTH-1: 0] b;

    color_picker ins_color_pckr (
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
import dino_pkg::*;

// =============================================================================
// VGA timing generator for 640x480 @ 60 Hz (800x525 total, 25 MHz pixel clock = `i_clk`) that scans the game screen
// over the visible area: it counts the VGA pixels and outputs, for each of them, the game coordinate `(o_x, o_y)` to draw,
// whether the pixel is inside the game picture and the sync signals.
//
// - game coordinates: `(0, 0)` is the bottom-left, y grows upwards. The picture is `SCREEN_WIDTH_PURE x SCREEN_HEIGH`,
//   centered on the visible area, its x runs from `NO_RENDER_X_BORDERS` to `SCREEN_WIDTH - 1` (the first `NO_RENDER_X_BORDERS` columns are never shown).
// - the pixels are scanned left to right, top to bottom, so `o_y` counts down from `SCREEN_HEIGH - 1` to 0.
// - `o_in_render` is high while `(o_x, o_y)` is a pixel of the picture, outside of it (border, blanking) `o_x` / `o_y` are 0.
// - `o_new_frame` is a one clock pulse on the first VGA pixel of every frame.
// - `o_hs` / `o_vs` are active low, like the 640x480 standard: low for 96 pixels of every line / 2 lines of every frame.
// - every output is registered, all of them belong to the same pixel (one clock after the internal counters).
//
// Corner cases:
// - the counters run freely from reset on, nothing resynchronises them.
// - an assertion fires at elaboration if the picture does not fit into the visible area.
// =============================================================================

module vga_signal_generator 
(
    input i_clk,
    input i_rst,

    input i_tick,

    output logic [SCREEN_COORD_WIDTH-1: 0] o_x,
    output logic [SCREEN_COORD_WIDTH-1: 0] o_y,

    output logic o_new_frame,
    output logic o_in_render,

    output logic o_hs,
    output logic o_vs
);
    // ----------------------------------------------------------------- //
    // Parameters
    // ----------------------------------------------------------------- //

    localparam VGA_REGION_WIDTH = 800;
    localparam VGA_REGION_HEIGH = 525;
    
    localparam SCR_COORD_WIDTH = $clog2(VGA_REGION_HEIGH + VGA_REGION_WIDTH);

    localparam VGA_VISIBLE_WIDTH = 640;
    localparam VGA_VISIBLE_HEIGH = 480;

    localparam H_PORCH = 16;
    localparam V_PORCH = 10;

    localparam H_PULSE_HOLD = 96;
    localparam V_PULSE_HOLD = 2;

    localparam logic[SCR_COORD_WIDTH-1: 0] H_SYNC_BEGIN = VGA_VISIBLE_WIDTH + H_PORCH;
    localparam logic[SCR_COORD_WIDTH-1: 0] V_SYNC_BEGIN = VGA_VISIBLE_HEIGH + V_PORCH;
    localparam logic[SCR_COORD_WIDTH-1: 0] H_SYNC_END   = H_SYNC_BEGIN + H_PULSE_HOLD;
    localparam logic[SCR_COORD_WIDTH-1: 0] V_SYNC_END   = V_SYNC_BEGIN + V_PULSE_HOLD;

    // margins around the picture; the NO_RENDER_X_BORDERS columns on the left of the game screen are not shown
    localparam VGA_SPACING_WIDTH = (VGA_VISIBLE_WIDTH - SCREEN_WIDTH_PURE) / 2;
    localparam VGA_SPACING_HEIGH = (VGA_VISIBLE_HEIGH - SCREEN_HEIGH) / 2;

    initial assert (VGA_SPACING_HEIGH >= 0 && VGA_SPACING_WIDTH >= 0)
        else $error("Resolution mismatch! Game screen does not into onto vga: %d x %d vs %d x %d", VGA_VISIBLE_WIDTH, VGA_VISIBLE_HEIGH, SCREEN_WIDTH_PURE, SCREEN_HEIGH);
    
    // ----------------------------------------------------------------- //
    // Compute signals and others
    // ----------------------------------------------------------------- //
    logic[SCR_COORD_WIDTH-1: 0 ] scr_x; 
    logic[SCR_COORD_WIDTH-1: 0 ] scr_y;

    logic next_pixel = '1;

    always_ff @(posedge i_clk) begin
        if(i_rst | i_tick) begin
            scr_x <= '0;
            scr_y <= '0;
        end else if(next_pixel) begin
            if(scr_x == SCR_COORD_WIDTH'(VGA_REGION_WIDTH-1)) begin
                scr_x <= '0;

                if(scr_y == SCR_COORD_WIDTH'(VGA_REGION_HEIGH-1))
                    scr_y <= '0;
                else
                    scr_y <= scr_y + 1'b1;
            end else begin
                scr_x <= scr_x + 1'b1;
            end
        end
    end

    // ----------------------------------------------------------------- //
    // Compute outputs
    // ----------------------------------------------------------------- //
    // game_x = scr_x - VGA_SPACING_WIDTH + NO_RENDER_X_BORDERS: the first picture column is game column NO_RENDER_X_BORDERS
    // game_y = (SCREEN_HEIGH - 1) - (scr_y - VGA_SPACING_HEIGH): the first picture line is the top one
    localparam logic[SCREEN_COORD_WIDTH-1: 0] S2G_SHIFT_X = SCREEN_COORD_WIDTH'(NO_RENDER_X_BORDERS) - SCREEN_COORD_WIDTH'(VGA_SPACING_WIDTH);
    localparam logic[SCREEN_COORD_WIDTH-1: 0] S2G_SHIFT_Y = SCREEN_COORD_WIDTH'(SCREEN_HEIGH) + SCREEN_COORD_WIDTH'(VGA_SPACING_HEIGH) - 1'b1;

    logic hs_next, vs_next, new_frame_next, in_render_next;
    logic[SCREEN_COORD_WIDTH-1: 0] game_x_next;
    logic[SCREEN_COORD_WIDTH-1: 0] game_y_next;

    always_comb begin
        // active low pulses of exactly H_PULSE_HOLD pixels / V_PULSE_HOLD lines
        hs_next         = ~((H_SYNC_BEGIN <= scr_x) && (scr_x < H_SYNC_END));
        vs_next         = ~((V_SYNC_BEGIN <= scr_y) && (scr_y < V_SYNC_END));
        new_frame_next  = (scr_x == '0) && (scr_y == '0);   // the first pixel of the frame
        in_render_next  = 
                    (SCR_COORD_WIDTH'(VGA_SPACING_WIDTH) <= scr_x)                      && 
                    (scr_x < SCR_COORD_WIDTH'(VGA_VISIBLE_WIDTH - VGA_SPACING_WIDTH))  &&
                    (SCR_COORD_WIDTH'(VGA_SPACING_HEIGH) <= scr_y)                      && 
                    (scr_y < SCR_COORD_WIDTH'(VGA_VISIBLE_HEIGH - VGA_SPACING_HEIGH))  ;
        
        game_x_next = '0;
        game_y_next = '0;
        if(in_render_next) begin
            game_x_next = S2G_SHIFT_X + SCREEN_COORD_WIDTH'(scr_x);
            game_y_next = S2G_SHIFT_Y - SCREEN_COORD_WIDTH'(scr_y); // we flip y
        end
    end

    always_ff@(posedge i_clk) begin
        if(i_rst) begin
            o_x         <= '0;
            o_y         <= '0;
            o_hs        <= '1;      // idle level (active low)
            o_vs        <= '1;
            o_new_frame <= '0;
            o_in_render <= '0;
        end else if(next_pixel) begin
            o_x         <= game_x_next;
            o_y         <= game_y_next;
            o_hs        <= hs_next;
            o_vs        <= vs_next;
            o_new_frame <= new_frame_next;
            o_in_render <= in_render_next;
        end
    end

endmodule
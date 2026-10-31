import dino_pkg::*;
import animaiton_keys::*;

// =============================================================================
// Sky: day-night cycle, moon, drifting clouds and twinkling stars.
//
// The cycle is DAY -> DUSK -> NIGHT -> DAWN. During DUSK/DAWN `o_night_level` ramps one step at a time, 
// so a palette blended with it fades smoothly instead of switching:
//
//     o_night_level = 0      full day palette
//     o_night_level = 2**NIGHT_LEVEL_WIDTH-1   full night palette
//
// `o_daytime` is the same cycle collapsed to the two discrete themes (it flips at the middle of the ramp).
//
// Area: all clouds share ONE `tex_cloud` and all stars ONE `tex_star`. A `texture_multiplexer` (full AABB test, the
// elements sit at different heights) picks the element under the current pixel and hands its origin (and star frame) to
// the texture. Where two elements of one kind overlap, the lower index wins instead of the union being drawn.
// Latency is `MUX_LATENCY + TEX_LATENCY` clocks; the moon (no multiplexer) is delayed by `MUX_LATENCY` to match.
// =============================================================================

module rd_sky #(
    // Phase lengths, in i_tick pulses (the day/night lengths must fit TIMER_W)
    parameter int DAY_TICKS      = 1800,
    parameter int NIGHT_TICKS    = 1200,
    // Ticks per night-level step: a full fade takes 255 * STEP_TICKS ticks
    parameter int STEP_TICKS     = 4,
    // Moon and stars appear once the sky is at least this dark
    parameter int SHOW_LEVEL     = 64,

    parameter int CLOUD_COUNT    = 3,
    parameter int STAR_COUNT     = 5,

    parameter screen_color CLOUD_COLOR = SCREEN_COLOR_FG,
    parameter screen_color MOON_COLOR  = SCREEN_COLOR_FG,
    parameter screen_color STAR_COLOR  = SCREEN_COLOR_STAR
) (
    input i_clk,
    input i_rst,

    input i_tick,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px,
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py,

    input       [SPEED_WIDTH       -1:0] i_speed,

    // Theme, for color_picker
    output logic [NIGHT_LEVEL_WIDTH-1:0] o_night_level,
    output daytime_t                     o_daytime,

    output logic        o_valid,
    output screen_color o_color,
    output logic        o_trnsp
);
    // ----------------------------------------------------------------- //
    // Parameters
    // ----------------------------------------------------------------- //
    // TODO: TWEAK
    localparam T_GROUND_Y       = 5;
    localparam T_HORIZON_Y      = 30;
    localparam T_SUN_Y          = 100;
    localparam T_SKY_ELEM_MIN_Y = 40;
    localparam T_SKY_ELEM_MAX_Y = T_SKY_ELEM_MIN_Y + 128;
    localparam T_STAR_MAX_Y     = T_SKY_ELEM_MIN_Y + 128;

    localparam int TIMER_W      = 16;
    localparam int LEVEL_MAX    = (1 << NIGHT_LEVEL_WIDTH) - 1;

    localparam int MOON_X       = 400;
    localparam int MOON_Y       = T_SUN_Y;

    localparam int CLOUD_W      = 45;
    localparam int CLOUD_SPEED_SHIFT = 2; // clouds move at 1/4 of the ground speed
    localparam int STAR_SPEED_SHIFT  = 4; // stars move at 1/16
    localparam int STAR_TWINKLE_BIT  = 4; // star frame changes every 2**bit ticks
    localparam int STAR_W       = 9;

    // Elements re-enter just past the right edge, spread over this many px
    localparam int SPAWN_X      = SCREEN_WIDTH;
    localparam int SPAWN_JITTER = 128;

    localparam int CLOUD_H      = 13;
    localparam int STAR_H       = 9;

    localparam int INTERSECT_AABB = 0;  // texture_multiplexer INTERSECT_MODE
    localparam int TEX_LATENCY    = 2;  // tex_* / texture_controller: i_valid -> o_valid

    localparam logic [COORD_WIDTH-1: 0] BORDER_FX = NO_RENDER_X_BORDERS_COORD;

    initial begin
        assert (DAY_TICKS >= 1 && DAY_TICKS < (1 << TIMER_W))
            else $error("DAY_TICKS (%0d) must be in [1, %0d)", DAY_TICKS, 1 << TIMER_W);
        assert (NIGHT_TICKS >= 1 && NIGHT_TICKS < (1 << TIMER_W))
            else $error("NIGHT_TICKS (%0d) must be in [1, %0d)", NIGHT_TICKS, 1 << TIMER_W);
        assert (STEP_TICKS >= 1 && STEP_TICKS < (1 << TIMER_W))
            else $error("STEP_TICKS (%0d) must be in [1, %0d)", STEP_TICKS, 1 << TIMER_W);
        assert (SHOW_LEVEL <= LEVEL_MAX)
            else $error("SHOW_LEVEL (%0d) is above the max night level (%0d)", SHOW_LEVEL, LEVEL_MAX);
        assert (T_SKY_ELEM_MAX_Y > T_SKY_ELEM_MIN_Y && T_STAR_MAX_Y > T_SKY_ELEM_MIN_Y)
            else $error("sky element y ranges are empty");
    end

    // ----------------------------------------------------------------- //
    // Day-night cycle
    // ----------------------------------------------------------------- //
    typedef enum logic[1: 0] { PH_DAY, PH_DUSK, PH_NIGHT, PH_DAWN } phase_t;

    phase_t                          phase;
    logic [TIMER_W-1: 0]             timer;
    logic [NIGHT_LEVEL_WIDTH-1: 0]   level;
    logic [2: 0]                     moon_phase;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            phase      <= PH_DAY;
            timer      <= '0;
            level      <= '0;
            moon_phase <= '0;
        end else if (i_tick) begin
            case (phase)
                PH_DAY: begin
                    if (int'(timer) == DAY_TICKS - 1) begin
                        phase      <= PH_DUSK;
                        timer      <= '0;
                        moon_phase <= moon_phase + 3'd1; // a new moon for each night
                    end else begin
                        timer <= timer + TIMER_W'(1);
                    end
                end

                PH_DUSK: begin
                    if (int'(timer) == STEP_TICKS - 1) begin
                        timer <= '0;
                        level <= level + NIGHT_LEVEL_WIDTH'(1);
                        if (int'(level) == LEVEL_MAX - 1) phase <= PH_NIGHT;
                    end else begin
                        timer <= timer + TIMER_W'(1);
                    end
                end

                PH_NIGHT: begin
                    if (int'(timer) == NIGHT_TICKS - 1) begin
                        phase <= PH_DAWN;
                        timer <= '0;
                    end else begin
                        timer <= timer + TIMER_W'(1);
                    end
                end

                PH_DAWN: begin
                    if (int'(timer) == STEP_TICKS - 1) begin
                        timer <= '0;
                        level <= level - NIGHT_LEVEL_WIDTH'(1);
                        if (int'(level) == 1) phase <= PH_DAY;
                    end else begin
                        timer <= timer + TIMER_W'(1);
                    end
                end
            endcase
        end
    end

    assign o_night_level = level;
    assign o_daytime     = (level >= NIGHT_LEVEL_WIDTH'(1 << (NIGHT_LEVEL_WIDTH - 1))) ? DAYTIME_NIGHT
                                                                                      : DAYTIME_DAY;

    // Moon and stars only exist while it is dark enough
    logic show_night;
    assign show_night = int'(level) >= SHOW_LEVEL;

    // ----------------------------------------------------------------- //
    // Random numbers (for drift respawn)
    // ----------------------------------------------------------------- //
    logic [31: 0] rnd_raw;
    lcg_rand #(
        .INIT(32'h5CA1_AB1E)
    ) u_rng (
        .i_clk   (i_clk),
        .i_rst   (i_rst),
        .i_next  (i_tick),
        .o_value (rnd_raw)
    );

    // y in [lo, lo + range), spread by element index so elements that respawn
    // on the same tick don't land on the same row
    function automatic logic [COORD_WIDTH-1: 0] rand_y(input logic [7: 0] r, input int idx,
                                                       input int lo, input int range);
        rand_y = COORD_WIDTH'(lo + int'((int'(r) + idx * 53) % range)) << FRACTIONAL_PART_WIDTH;
    endfunction

    function automatic logic [COORD_WIDTH-1: 0] rand_x(input logic [7: 0] r, input int idx);
        rand_x = COORD_WIDTH'(SPAWN_X + int'((int'(r) + idx * 29) % SPAWN_JITTER)) << FRACTIONAL_PART_WIDTH;
    endfunction

    // Timing: the generator's seed only changes on a tick, but the respawn positions are
    // modulo / add logic on that seed. They are registered here (one clock after the seed
    // moves), so the drift update below starts from flip-flops instead of from the seed through
    // the modulo. The same is done for the "fully left of the border" tests further down. The
    // next i_tick must therefore come at least 2 clocks after the previous one (a held-high
    // i_tick is not supported); a game tick is ~60 Hz.
    logic [COORD_WIDTH-1: 0] rnd_x  [STAR_COUNT];        // respawn x of element i
    logic [COORD_WIDTH-1: 0] rnd_cy [CLOUD_COUNT];       // respawn y of cloud i
    logic [COORD_WIDTH-1: 0] rnd_sy [STAR_COUNT];        // respawn y of star i

    always_ff @(posedge i_clk) begin
        for (int i = 0; i < STAR_COUNT; i++) begin
            rnd_x[i]  <= rand_x(rnd_raw[23 -: 8], i);
            rnd_sy[i] <= rand_y(rnd_raw[31 -: 8], i, T_SKY_ELEM_MIN_Y, T_STAR_MAX_Y - T_SKY_ELEM_MIN_Y);
        end
        for (int i = 0; i < CLOUD_COUNT; i++) begin
            rnd_cy[i] <= rand_y(rnd_raw[31 -: 8], i, T_SKY_ELEM_MIN_Y, T_SKY_ELEM_MAX_Y - T_SKY_ELEM_MIN_Y);
        end
    end

    // ----------------------------------------------------------------- //
    // Moon cycle and render
    // ----------------------------------------------------------------- //
    localparam logic [COORD_WIDTH-1: 0] MOON_X_FX = COORD_WIDTH'(MOON_X) << FRACTIONAL_PART_WIDTH;
    localparam logic [COORD_WIDTH-1: 0] MOON_Y_FX = COORD_WIDTH'(MOON_Y) << FRACTIONAL_PART_WIDTH;

    logic        moon_valid, moon_trnsp;
    screen_color moon_color;

    tex_moon #(
        .TARGET_COLOR(MOON_COLOR)
    ) u_moon (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_valid('1),

        .i_px(i_px),
        .i_py(i_py),

        .i_tx(MOON_X_FX),
        .i_ty(MOON_Y_FX),

        .i_frame(moon_phase),

        .o_valid(moon_valid),
        .o_color(moon_color),
        .o_trnsp(moon_trnsp)
    );

    // the clouds / stars go through the multiplexer first (1 clock): the moon waits for them
    logic moon_trnsp_d, moon_valid_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            moon_trnsp_d <= 1'b1;
            moon_valid_d <= 1'b0;
        end else begin
            moon_trnsp_d <= moon_trnsp;
            moon_valid_d <= moon_valid;
        end
    end

    // ----------------------------------------------------------------- //
    // Clouds drift and render
    // ----------------------------------------------------------------- //
    logic [COORD_WIDTH-1: 0] cloud_x [CLOUD_COUNT];
    logic [COORD_WIDTH-1: 0] cloud_y [CLOUD_COUNT];
    logic [COORD_WIDTH-1: 0] cloud_dx;

    assign cloud_dx = COORD_WIDTH'(i_speed >> CLOUD_SPEED_SHIFT);

    // fully inside the hidden left border (registered, see the timing note above)
    logic [CLOUD_COUNT-1: 0] cloud_gone;
    always_ff @(posedge i_clk) begin
        for (int i = 0; i < CLOUD_COUNT; i++)
            cloud_gone[i] <= (cloud_x[i] + COORD_WIDTH'(CLOUD_W << FRACTIONAL_PART_WIDTH) <= BORDER_FX);
    end

    localparam CLOUD_X_SPACING = 512 / CLOUD_COUNT;
    localparam CLOUD_Y_SPACING = (T_SKY_ELEM_MAX_Y - T_SKY_ELEM_MIN_Y) / CLOUD_COUNT;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            for (int i = 0; i < CLOUD_COUNT; i++) begin
                cloud_x[i] <= COORD_WIDTH'(NO_RENDER_X_BORDERS + 60 + i * CLOUD_X_SPACING) << FRACTIONAL_PART_WIDTH;
                cloud_y[i] <= COORD_WIDTH'(T_SKY_ELEM_MIN_Y + i * CLOUD_Y_SPACING) << FRACTIONAL_PART_WIDTH;
            end
        end else if (i_tick) begin
            for (int i = 0; i < CLOUD_COUNT; i++) begin
                // fully inside the hidden left border: send it back to the right
                if (cloud_gone[i]) begin
                    cloud_x[i] <= rnd_x[i];
                    cloud_y[i] <= rnd_cy[i];
                end else begin
                    cloud_x[i] <= cloud_x[i] - cloud_dx;
                end
            end
        end
    end

    logic [CLOUD_COUNT-1: 0][COORD_WIDTH-1: 0] cloud_txs;
    logic [CLOUD_COUNT-1: 0][COORD_WIDTH-1: 0] cloud_tys;
    logic [CLOUD_COUNT-1: 0][0: 0]             cloud_frames;   // single frame, the multiplexer wants a width

    always_comb begin
        for (int i = 0; i < CLOUD_COUNT; i++) begin
            cloud_txs[i]    = cloud_x[i];
            cloud_tys[i]    = cloud_y[i];
            cloud_frames[i] = 1'b0;
        end
    end

    logic [SCREEN_COORD_WIDTH-1: 0] cloud_sel_px, cloud_sel_py;
    logic [COORD_WIDTH-1: 0]        cloud_sel_tx, cloud_sel_ty;
    logic [0: 0]                    cloud_sel_frame;
    logic                           cloud_sel_valid;

    texture_multiplexer #(
        .OBJECT_COUNT   (CLOUD_COUNT),
        .TEX_WIDTH      (CLOUD_W),
        .TEX_HEIGHT     (CLOUD_H),
        .FRAME_WIDTH    (1),
        .INTERSECT_MODE (INTERSECT_AABB)
    ) u_cloud_mux (
        .i_clk    (i_clk),
        .i_rst    (i_rst),

        .i_px     (i_px),
        .i_py     (i_py),

        .i_txs    (cloud_txs),
        .i_tys    (cloud_tys),
        .i_frames (cloud_frames),

        .o_px     (cloud_sel_px),
        .o_py     (cloud_sel_py),
        .o_tx     (cloud_sel_tx),
        .o_ty     (cloud_sel_ty),
        .o_frame  (cloud_sel_frame),
        .o_valid  (cloud_sel_valid)
    );

    logic        cloud_valid;
    screen_color cloud_color;
    logic        cloud_trnsp;

    tex_cloud #(
        .TARGET_COLOR(CLOUD_COLOR)
    ) u_cloud (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_valid('1),

        .i_px(cloud_sel_px),
        .i_py(cloud_sel_py),

        .i_tx(cloud_sel_tx),
        .i_ty(cloud_sel_ty),

        .o_valid(cloud_valid),
        .o_color(cloud_color),
        .o_trnsp(cloud_trnsp)
    );

    // "a cloud is under this pixel" travels next to the texture and masks its output
    logic [TEX_LATENCY-1: 0] cloud_hit_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) cloud_hit_d <= '0;
        else       cloud_hit_d <= {cloud_hit_d, cloud_sel_valid};
    end

    // ----------------------------------------------------------------- //
    // Stars drift and render
    // ----------------------------------------------------------------- //
    logic [COORD_WIDTH-1: 0] star_x [STAR_COUNT];
    logic [COORD_WIDTH-1: 0] star_y [STAR_COUNT];
    logic [COORD_WIDTH-1: 0] star_dx;
    logic [STAR_TWINKLE_BIT+1: 0] star_anim;

    assign star_dx = COORD_WIDTH'(i_speed >> STAR_SPEED_SHIFT);

    logic [STAR_COUNT-1: 0] star_gone;
    always_ff @(posedge i_clk) begin
        for (int i = 0; i < STAR_COUNT; i++)
            star_gone[i] <= (star_x[i] + COORD_WIDTH'(STAR_W << FRACTIONAL_PART_WIDTH) <= BORDER_FX);
    end

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            star_anim <= '0;
            for (int i = 0; i < STAR_COUNT; i++) begin
                star_x[i] <= COORD_WIDTH'(NO_RENDER_X_BORDERS + 20 + i * (512 / STAR_COUNT)) << FRACTIONAL_PART_WIDTH;
                star_y[i] <= rand_y(8'(i * 41), i, T_SKY_ELEM_MIN_Y, T_STAR_MAX_Y - T_SKY_ELEM_MIN_Y);
            end
        end else if (i_tick) begin
            star_anim <= star_anim + 1'b1;
            for (int i = 0; i < STAR_COUNT; i++) begin
                if (star_gone[i]) begin
                    star_x[i] <= rnd_x[i];
                    star_y[i] <= rnd_sy[i];
                end else begin
                    star_x[i] <= star_x[i] - star_dx;
                end
            end
        end
    end

    logic [STAR_COUNT-1: 0][COORD_WIDTH-1: 0] star_txs;
    logic [STAR_COUNT-1: 0][COORD_WIDTH-1: 0] star_tys;
    logic [STAR_COUNT-1: 0][1: 0]             star_frames;

    always_comb begin
        for (int i = 0; i < STAR_COUNT; i++) begin
            star_txs[i]    = star_x[i];
            star_tys[i]    = star_y[i];
            // every star twinkles out of step with its neighbours
            star_frames[i] = star_anim[STAR_TWINKLE_BIT +: 2] + 2'(i);
        end
    end

    logic [SCREEN_COORD_WIDTH-1: 0] star_sel_px, star_sel_py;
    logic [COORD_WIDTH-1: 0]        star_sel_tx, star_sel_ty;
    logic [1: 0]                    star_sel_frame;
    logic                           star_sel_valid;

    texture_multiplexer #(
        .OBJECT_COUNT   (STAR_COUNT),
        .TEX_WIDTH      (STAR_W),
        .TEX_HEIGHT     (STAR_H),
        .FRAME_WIDTH    (2),
        .INTERSECT_MODE (INTERSECT_AABB)
    ) u_star_mux (
        .i_clk    (i_clk),
        .i_rst    (i_rst),

        .i_px     (i_px),
        .i_py     (i_py),

        .i_txs    (star_txs),
        .i_tys    (star_tys),
        .i_frames (star_frames),

        .o_px     (star_sel_px),
        .o_py     (star_sel_py),
        .o_tx     (star_sel_tx),
        .o_ty     (star_sel_ty),
        .o_frame  (star_sel_frame),
        .o_valid  (star_sel_valid)
    );

    // tex_* picks the LUT with `i_frame` in its second stage (next to the registered row address `uy`), so the frame
    // has to arrive one clock after the pixel / origin
    logic [1: 0] star_frame_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) star_frame_d <= '0;
        else       star_frame_d <= star_sel_frame;
    end

    logic        star_valid;
    screen_color star_color;
    logic        star_trnsp;

    tex_star #(
        .TARGET_COLOR(STAR_COLOR)
    ) u_star (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_valid('1),

        .i_px(star_sel_px),
        .i_py(star_sel_py),

        .i_tx(star_sel_tx),
        .i_ty(star_sel_ty),

        .i_frame(star_frame_d),

        .o_valid(star_valid),
        .o_color(star_color),
        .o_trnsp(star_trnsp)
    );

    logic [TEX_LATENCY-1: 0] star_hit_d;

    always_ff @(posedge i_clk) begin
        if (i_rst) star_hit_d <= '0;
        else       star_hit_d <= {star_hit_d, star_sel_valid};
    end

    // ----------------------------------------------------------------- //
    // Combine all and render
    // ----------------------------------------------------------------- //


    always_comb begin
        o_color = SCREEN_COLOR_NONE;
        o_trnsp = 1'b1;

        if (show_night && star_hit_d[TEX_LATENCY-1] && !star_trnsp) begin
            o_color = STAR_COLOR;
            o_trnsp = 1'b0;
        end

        if (cloud_hit_d[TEX_LATENCY-1] && !cloud_trnsp) begin
            o_color = CLOUD_COLOR;
            o_trnsp = 1'b0;
        end

        if (show_night && !moon_trnsp_d) begin
            o_color = MOON_COLOR;
            o_trnsp = 1'b0;
        end
    end

    assign o_valid = moon_valid_d & cloud_valid & star_valid;
endmodule

import dino_pkg::*;

// =============================================================================
// `sound_generator.sv`
//
// Generates the game sound effects as a stream of signed samples at `TARGET_FS`.
// Each `i_play_*` pulse starts one effect, and the active effects are summed into `o_sample`.
// `o_next` pulses once per output sample.
//
// - `i_play_press`: short triangle beep.
// - `i_play_hit`: low square tone with a short silent gap in the middle.
// - `i_play_reached`: two-tone square jingle that switches from a mid to a high pitch.
// - `i_play_pause`: short blend of triangle and low square tones.
//
// Corner cases:
// - a new pulse restarts its effect from the beginning, even if it is still playing.
// - overlapping effects are added together without saturation.
// - reset silences all effects.
// =============================================================================

module sound_generator #(
    parameter int TARGET_FS   = AU_SAMPLE_RATE
) (
    input i_clk,
    input i_rst,

    input i_play_press,
    input i_play_hit,
    input i_play_reached,
    input i_play_pause,

    output logic signed[AU_SAMPLE_WIDTH-1: 0]    o_sample,
    output logic                                 o_next
);
    localparam HI_SQ_FREQ   = 777;
    localparam MD_SQ_FREQ   = 512;
    localparam LO_SQ_FREQ   = 64;
    localparam TRI_FREQ     = 512;

    localparam VOLUME       = 1 << AU_SAMPLE_FRACT_WIDTH; 

    // ----------------------------------------------------------------- //
    // Sample generator
    // ----------------------------------------------------------------- //
    localparam SAMPLE_RATE_TARGET = CLOCK_HS / TARGET_FS;           // clocks per sample
    localparam SAMPLE_RATE_WIDTH  = $clog2(SAMPLE_RATE_TARGET);

    logic[SAMPLE_RATE_WIDTH-1: 0] sample_rate_timer;
    logic next_sample;

    always_ff @(posedge i_clk) begin
        if(i_rst | next_sample) begin
            sample_rate_timer <= '0;
        end else begin
            sample_rate_timer <= sample_rate_timer + SAMPLE_RATE_WIDTH'(1);
        end
    end

    // one clock pulse every SAMPLE_RATE_TARGET clocks (the timer counts 0 .. TARGET-1)
    assign next_sample = sample_rate_timer == SAMPLE_RATE_WIDTH'(SAMPLE_RATE_TARGET - 1);

    always_ff @(posedge i_clk) begin
        if(i_rst) o_next <= 1'b0;
        else      o_next <= next_sample;
    end

    // ----------------------------------------------------------------- //
    // Sound channels
    // ----------------------------------------------------------------- //
    logic signed[AU_SAMPLE_WIDTH-1: 0] au_reached;
    logic signed[AU_SAMPLE_WIDTH-1: 0] au_press;
    logic signed[AU_SAMPLE_WIDTH-1: 0] au_pause;
    logic signed[AU_SAMPLE_WIDTH-1: 0] au_hit;

    assign o_sample = au_reached + au_press + au_hit + au_pause;
    // ----------------------------------------------------------------- //
    // Signal generation
    // ----------------------------------------------------------------- //
    logic signed[AU_SAMPLE_WIDTH-1: 0] signal_hsquare; // high frequency square wave
    logic signed[AU_SAMPLE_WIDTH-1: 0] signal_msquare; // mid  frequency square wave
    logic signed[AU_SAMPLE_WIDTH-1: 0] signal_lsquare; // low  frequency square wave
    logic signed[AU_SAMPLE_WIDTH-1: 0] signal_triangle; 

    signal_square_generator#(
        .TARGET_FS  (TARGET_FS),
        .FREQ       (HI_SQ_FREQ),
        .VOLUME     (VOLUME)
    ) u_sq_hi (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_next(next_sample),

        .o_sample(signal_hsquare)
    );

    signal_square_generator#(
        .TARGET_FS  (TARGET_FS),
        .FREQ       (MD_SQ_FREQ),
        .VOLUME     (VOLUME)
    ) u_sq_md (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_next(next_sample),

        .o_sample(signal_msquare)
    );

    signal_square_generator#(
        .TARGET_FS  (TARGET_FS),
        .FREQ       (LO_SQ_FREQ),
        .VOLUME     (VOLUME)
    ) u_sq_lo (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_next(next_sample),

        .o_sample(signal_lsquare)
    );

    signal_triangle_generator #(
        .TARGET_FS  (TARGET_FS),
        .FREQ       (TRI_FREQ),
        .VOLUME     (VOLUME)
    ) u_tri (
        .i_clk(i_clk),
        .i_rst(i_rst),

        .i_next(next_sample),

        .o_sample(signal_triangle)
    );

    // ----------------------------------------------------------------- //
    // `Reached` sound 
    // ----------------------------------------------------------------- //
    localparam RE_DURATION  = CLOCK_HS * 35 / 100; // 0.35 s
    localparam RE_SWITCH_DUR= CLOCK_HS / 10; // 0.1 s

    localparam RE_TIMER_WIDTH = $clog2(RE_DURATION + 1);

    logic[RE_TIMER_WIDTH-1: 0] re_timer;
    logic re_active;

    logic re_freq_selection;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            re_timer <= '0;
            re_active <= '0;
        end else begin
            if(i_play_reached) begin
                re_timer <= '0;
                re_active <= '1;
            end else if(re_active) begin
                if(re_timer == RE_DURATION) begin
                    re_timer <= '0;
                    re_active <= '0;
                end else begin
                    re_timer <= re_timer + RE_TIMER_WIDTH'(1);
                end
            end
        end
    end

    always_comb begin
            au_reached = '0;
            re_freq_selection = re_timer > RE_TIMER_WIDTH'(RE_SWITCH_DUR);

            if(re_active) begin
                au_reached = (re_freq_selection)? signal_hsquare: signal_msquare;
            end
    end

    // ----------------------------------------------------------------- //
    // `Press` sound 
    // ----------------------------------------------------------------- //
    localparam PR_DURATION  = CLOCK_HS * 4 / 100; // 0.04 s

    localparam PR_TIMER_WIDTH = $clog2(PR_DURATION + 1);

    logic[PR_TIMER_WIDTH-1: 0] pr_timer;
    logic pr_active;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            pr_active <= '0;
            pr_timer <= '0;
        end else begin
            if(i_play_press) begin
                pr_timer <= '0;
                pr_active <= '1;
            end else if(pr_active) begin
                if(pr_timer == PR_DURATION) begin
                    pr_timer <= '0;
                    pr_active <= '0;
                end else begin
                    pr_timer <= pr_timer + PR_TIMER_WIDTH'(1);
                end
            end
        end
    end

    always_comb begin
        au_press = '0;

        if(pr_active) begin
            au_press = signal_triangle;
        end
    end

    // ----------------------------------------------------------------- //
    // `Hit` sound 
    // ----------------------------------------------------------------- //
    localparam HT_DURATION      = CLOCK_HS * 15 / 100; // 0.15 s
    localparam HT_SILENCE_BEGIN = CLOCK_HS * 35 / 1000; // 0.035
    localparam HT_SILENCE_END   = CLOCK_HS * 68 / 1000; // 0.068

    localparam HT_TIMER_WIDTH = $clog2(HT_DURATION + 1);

    logic[HT_TIMER_WIDTH-1: 0] ht_timer;
    logic ht_active;
    logic ht_silence;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            ht_active <= '0;
            ht_timer <= '0;
        end else begin
            if(i_play_hit) begin
                ht_timer <= '0;
                ht_active <= '1;
            end else if(ht_active) begin
                if(ht_timer == HT_DURATION) begin
                    ht_timer <= '0;
                    ht_active <= '0;
                end else begin
                    ht_timer <= ht_timer + HT_TIMER_WIDTH'(1);
                end
            end
        end
    end

    always_comb begin
        au_hit = '0;
        ht_silence = HT_SILENCE_BEGIN <= ht_timer && ht_timer <= HT_SILENCE_END;

        if(ht_active & ~ht_silence) begin
            au_hit = signal_lsquare;
        end
    end

    // ----------------------------------------------------------------- //
    // `Pause` sound 
    // ----------------------------------------------------------------- //
    localparam PA_DURATION  = CLOCK_HS / 10; // 0.1 s

    localparam PA_TIMER_WIDTH = $clog2(PA_DURATION + 1);

    logic[PA_TIMER_WIDTH-1: 0] pa_timer;
    logic pa_active;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            pa_active <= '0;
            pa_timer <= '0;
        end else begin
            if(i_play_pause) begin
                pa_timer <= '0;
                pa_active <= '1;
            end else if(pa_active) begin
                if(pa_timer == PA_DURATION) begin
                    pa_timer <= '0;
                    pa_active <= '0;
                end else begin
                    pa_timer <= pa_timer + PA_TIMER_WIDTH'(1);
                end
            end
        end
    end

    always_comb begin
        au_pause = '0;

        if(pa_active) begin
            au_pause = (signal_triangle + signal_lsquare) / 2;
        end
    end


endmodule
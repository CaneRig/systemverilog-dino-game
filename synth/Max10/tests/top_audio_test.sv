import dino_pkg::*;

// =============================================================================
// Board test for the audio output on the Altera DE10-Lite (MAX10). Nothing but the audio is used.
// Use it instead of `topmodule.sv` (same top name `board_specific_top`, same pins) to listen to the
// path of `game_top.sv`: samples at AU_SAMPLE_RATE -> audio_pwm_output -> pin -> RC low pass -> speaker.
// The samples are not made by the game but by a test generator here, so the PWM and the filter can be
// checked on their own.
//
// Wiring:
//   io_GPIO[10]  audio PWM out (to the RC filter, as in `topmodule.sv`)
//   KEY[0]       reset (the keys are inverted)
//   The clock comes from the same PLL as in `game_top.sv` (CLOCK_HS), the reset is held until it locks.
//
// The generator is a phase accumulator, one new sample every SAMPLE_DIV clocks (about AU_SAMPLE_RATE).
// The phase increment is calculated at elaboration from the frequency, so no divider is synthesized.
//
// Switches:
//   SW[1:0]  wave:       0 - triangle,  1 - sine like (a parabola per half period, ~5 % distortion),
//                        2 - square (50 % / 50 %),  3 - mute (sample 0, the PWM must stay at 50 % duty)
//   SW[3:2]  frequency:  0 - 220 Hz,  1 - 440 Hz,  2 - 880 Hz,  3 - 1760 Hz
//   SW[4]    volume:     0 - full scale (+-1.0),  1 - a quarter of it
//
// LEDs:
//   LEDR[4:0]  the switches above
//   LEDR[9]    the PLL is locked
//   the rest is off
//
// VGA and the keyboard are not used, the VGA outputs are tied to 0.
// =============================================================================

module top_audio_test (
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

    localparam GPIO_AU_PWM = 10;

    localparam SW_WAVE  = 0;    // 2 bits
    localparam SW_FREQ  = 2;    // 2 bits
    localparam SW_QUIET = 4;

    localparam WAVE_TRIANGLE = 2'd0;
    localparam WAVE_SINE     = 2'd1;
    localparam WAVE_SQUARE   = 2'd2;
    localparam WAVE_MUTE     = 2'd3;

    // ----------------------------------------------------------------- //
    // Clock and reset
    // ----------------------------------------------------------------- //

    logic pll_clk, pll_locked;
    logic rst;

    pll u_pll (
        .inclk0 ( MAX10_CLK1_50 ),
        .areset ( 1'b0          ),

        .c0     ( pll_clk       ),
        .locked ( pll_locked    )
    );

    assign rst = ~i_KEY[KEY_RST] | ~pll_locked; // keys are inverted

    // VGA is not used
    assign o_VGA_HS = 1'b0;
    assign o_VGA_VS = 1'b0;
    assign o_VGA_R  = '0;
    assign o_VGA_G  = '0;
    assign o_VGA_B  = '0;

    assign o_LEDR   = {pll_locked, 4'b0, i_SW[4: 0]};

    // ----------------------------------------------------------------- //
    // Sample clock: one tick per sample
    // ----------------------------------------------------------------- //

    localparam SAMPLE_DIV = CLOCK_HS / AU_SAMPLE_RATE;

    logic[$clog2(SAMPLE_DIV)-1: 0] div_counter;
    logic                          sample_tick;

    assign sample_tick = div_counter == SAMPLE_DIV - 1;

    always_ff @(posedge pll_clk) begin
        if(rst || sample_tick)
            div_counter <= '0;
        else
            div_counter <= div_counter + 1'b1;
    end

    // ----------------------------------------------------------------- //
    // Phase accumulator: the phase makes a whole turn (2**PHASE_WIDTH) per period of the wave
    // ----------------------------------------------------------------- //

    localparam PHASE_WIDTH = 32;

    // phase step per sample of a wave of `freq` Hz; a sample comes every SAMPLE_DIV / CLOCK_HS seconds
    function automatic logic[PHASE_WIDTH-1: 0] phase_step(input int freq);
        phase_step = PHASE_WIDTH'((longint'(freq) * SAMPLE_DIV << PHASE_WIDTH) / CLOCK_HS);
    endfunction

    localparam logic[PHASE_WIDTH-1: 0] STEP_220  = phase_step(220);
    localparam logic[PHASE_WIDTH-1: 0] STEP_440  = phase_step(440);
    localparam logic[PHASE_WIDTH-1: 0] STEP_880  = phase_step(880);
    localparam logic[PHASE_WIDTH-1: 0] STEP_1760 = phase_step(1760);

    logic[PHASE_WIDTH-1: 0] phase;
    logic[PHASE_WIDTH-1: 0] step;

    always_comb begin
        case(i_SW[SW_FREQ +: 2])
            2'd0:    step = STEP_220;
            2'd1:    step = STEP_440;
            2'd2:    step = STEP_880;
            default: step = STEP_1760;
        endcase
    end

    always_ff @(posedge pll_clk) begin
        if(rst)
            phase <= '0;
        else if(sample_tick)
            phase <= phase + step;
    end

    // ----------------------------------------------------------------- //
    // Waves, +-1.0 (= 1 << AU_SAMPLE_FRACT_WIDTH) is the full scale.
    // `ph` is the top PH_WIDTH bits of the phase: the sign is the top bit, `x` is the position in the half period
    // ----------------------------------------------------------------- //

    localparam PH_WIDTH  = 12;
    localparam X_WIDTH   = PH_WIDTH - 1;
    localparam ONE   = 1 << AU_SAMPLE_FRACT_WIDTH;

    localparam TRI_SHIFT  = AU_SAMPLE_FRACT_WIDTH - (X_WIDTH - 1);   // the triangle spans +-2**(X_WIDTH-1)
    localparam SINE_SHIFT = 2 * (X_WIDTH - 1) - AU_SAMPLE_FRACT_WIDTH;  // x*(2**X_WIDTH - x) peaks at 2**(2*(X_WIDTH-1))

    initial begin
        assert (TRI_SHIFT >= 0 && SINE_SHIFT >= 0)
            else $error("top_audio_test: AU_SAMPLE_FRACT_WIDTH (%0d) is out of range for PH_WIDTH (%0d)", AU_SAMPLE_FRACT_WIDTH, PH_WIDTH);
    end

    typedef logic signed[AU_SAMPLE_WIDTH-1: 0] sample_t;

    logic[PH_WIDTH-1: 0] ph;
    logic            neg;
    logic[X_WIDTH-1: 0]  x;

    sample_t wave_triangle, wave_sine, wave_square;

    logic[2*X_WIDTH-1: 0] parabola;
    sample_t          sine_abs;

    assign ph  = phase[PHASE_WIDTH-1 -: PH_WIDTH];
    assign neg = ph[PH_WIDTH-1];
    assign x   = ph[X_WIDTH-1: 0];

    // up and down: x rises in the first half period, falls in the second, then centered around 0
    assign wave_triangle = (sample_t'({1'b0, neg ? ~x : x}) - sample_t'(1 << (X_WIDTH - 1))) <<< TRI_SHIFT;

    // 4 * t * (1 - t) per half period: a parabola that is close to sine, mirrored for the second half
    assign parabola      = x * (2*X_WIDTH)'((1 << X_WIDTH) - x);
    assign sine_abs      = sample_t'(parabola >> SINE_SHIFT);
    assign wave_sine     = neg ? -sine_abs : sine_abs;

    assign wave_square   = neg ? -(sample_t'(ONE)) : sample_t'(ONE);

    // ----------------------------------------------------------------- //
    // Sample register: changes only on the sample tick
    // ----------------------------------------------------------------- //

    sample_t sample_next;
    sample_t sample;

    always_comb begin
        case(i_SW[SW_WAVE +: 2])
            WAVE_TRIANGLE: sample_next = wave_triangle;
            WAVE_SINE:     sample_next = wave_sine;
            WAVE_SQUARE:   sample_next = wave_square;
            default:       sample_next = '0;
        endcase

        if(i_SW[SW_QUIET])
            sample_next = sample_next >>> 2;
    end

    always_ff @(posedge pll_clk) begin
        if(rst)
            sample <= '0;
        else if(sample_tick)
            sample <= sample_next;
    end

    // ----------------------------------------------------------------- //
    // Audio PWM output, the same module and the same pin as in the game
    // ----------------------------------------------------------------- //

    audio_pwm_output u_au_pwm (
        .i_clk      ( pll_clk                ),
        .i_rst      ( rst                    ),
        .i_sample   ( sample                 ),
        .o_sample   ( io_GPIO[GPIO_AU_PWM]   )
    );

endmodule

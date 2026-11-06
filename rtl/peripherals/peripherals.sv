import dino_pkg::*;

// =============================================================================
// A package that will combine all peripherals into one module
// =============================================================================

module peripherals#(
    parameter  int KEYBOARD_SCAN_CODE = 1'b1,
               int SAMPLE_WIDTH       = AU_SAMPLE_WIDTH
) (
    input i_clk,
    input i_rst,

    // PS/2 keyboard
    input i_ps2_clk,
    input i_ps2_data,

    output o_key_jump,
    output o_key_duck,
    output o_key_pause,

    // Audio IO
    input logic signed[SAMPLE_WIDTH-1: 0] i_au_sample,
    output logic                          o_au_sample
);

    // ----------------------------------------------------------------- //
    // Keyboard parsing
    // ----------------------------------------------------------------- //

    ps2_keyboard u_keyboard (
        .i_clk          (i_clk              ),
        .i_rst          (i_rst              ),
        .i_ps2_clk      (i_ps2_clk          ),
        .i_ps2_data     (i_ps2_data         ),
        .o_key_jump     (o_key_jump         ),
        .o_key_duck     (o_key_duck         ),
        .o_key_pause    (o_key_pause        ),
        
        .i_scan_code    (KEYBOARD_SCAN_CODE )
    );


    // ----------------------------------------------------------------- //
    // Audio io
    // ----------------------------------------------------------------- //

    audio_pwm_output u_au_pwm (
        .i_clk      (i_clk        ),
        .i_rst      (i_rst        ),
        .i_sample   (i_au_sample  ),
        .o_sample   (o_au_sample  )    
    );
endmodule
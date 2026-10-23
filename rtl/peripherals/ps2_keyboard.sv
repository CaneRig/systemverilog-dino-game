import dino_pkg::*;

// =============================================================================
// PS/2 key parser: instances `ps2_keyboard_driver` (bytes) and turns the key codes into the three
// game buttons.
//
// |      Key      | Scan Code 1 <down> | Scan Code 1 <up> | Scan Code 2 <down> | Scan Code 2 <up> |
// |:-------------:|:------------------:|:----------------:|:------------------:|:----------------:|
// | `space`       |       `0x39`       |      `0xB9`      |       `0x29`       |    `0xF0 0x29`   |
// | `w`           |       `0x11`       |      `0x91`      |       `0x1D`       |    `0xF0 0x1D`   |
// | `s`           |       `0x1F`       |      `0x9F`      |       `0x1B`       |    `0xF0 0x1B`   |
// | `escape`      |       `0x01`       |      `0x81`      |       `0x76`       |    `0xF0 0x76`   |
// | `p`           |       `0x19`       |      `0x99`      |       `0x4D`       |    `0xF0 0x4D`   |
// | `cursor up`   |     `0xE0 0x48`    |    `0xE0 0xC8`   |     `0xE0 0x75`    | `0xE0 0xF0 0x75` |
// | `cursor down` |     `0xE0 0x50`    |    `0xE0 0xD0`   |     `0xE0 0x72`    | `0xE0 0xF0 0x72` |
//
// Key bindings (every button is high while any of its keys is held):
//      * [JUMP]:    `cursor up`   |   `w`   | `space`
//      * [DUCK]:    `cursor down` |   `s`
//      * [PAUS]:    `escape`      |   `p`
//
// Two scan code sets are supported, selected by `i_scan_code`: it selects scan code 1 when it is
// SCAN_CODE_1_LEVEL, scan code 2 otherwise. Changing it releases every key.
//
// The bytes are decoded as a stream, not matched by their last bytes, so a code of another key that
// ends in a byte of a bound key (`0xE0 0x4D`, "next track", ends in the code of `p`) is not mistaken
// for it:
//      0xE0           the next key code is an extended one
//      0xF0           (scan code 2) the next key code is a release
//      0xE1           the `pause` key: the rest of its sequence (5 / 7 bytes) is skipped
//      any other      a key code; in scan code 1 bit 7 means release, in scan code 2 a code with
//                     bit 7 set is not a bound key
// The key state is kept per key (7 flags), so `w` and `space` can overlap: JUMP drops only when
// both are released.
// =============================================================================

module ps2_keyboard #(
    parameter int TRCN_ID_WIDTH     = 2,
    parameter int CLOCK_FREQ        = CLOCK_HS,     // i_clk, Hz
    parameter int DEBOUNCE_US       = 2,
    parameter int TIMEOUT_US        = 200,
    parameter bit SCAN_CODE_1_LEVEL = 1'b1          // level of i_scan_code that selects scan code 1
) (
    input i_clk,
    input i_rst,

    input i_ps2_clk,
    input i_ps2_data,

    input i_scan_code,

    output o_key_jump,
    output o_key_duck,
    output o_key_pause
);
    // the bound keys, one flag each
    localparam int K_SPACE = 0;
    localparam int K_W     = 1;
    localparam int K_S     = 2;
    localparam int K_ESC   = 3;
    localparam int K_P     = 4;
    localparam int K_UP    = 5;
    localparam int K_DOWN  = 6;
    localparam int K_COUNT = 7;

    localparam logic [7: 0] PREFIX_EXT   = 8'hE0;
    localparam logic [7: 0] PREFIX_BREAK = 8'hF0;   // scan code 2 only
    localparam logic [7: 0] PREFIX_PAUSE = 8'hE1;

    // bytes that follow 0xE1 in the `pause` key sequence
    localparam logic [2: 0] PAUSE_REST_SET1 = 3'd5;     // 1D 45 E1 9D C5
    localparam logic [2: 0] PAUSE_REST_SET2 = 3'd7;     // 14 77 E1 F0 14 F0 77

    // ----------------------------------------------------------------- //
    // Keyboard driver
    // ----------------------------------------------------------------- //
    logic                     ps2_trcn_done;
    logic                     ps2_valid;        // one clock per correctly received byte
    logic[TRCN_ID_WIDTH-1: 0] ps2_id;
    logic[7              : 0] ps2_data;

    ps2_keyboard_driver #(
        .TRCN_ID_WIDTH (TRCN_ID_WIDTH),
        .CLOCK_FREQ    (CLOCK_FREQ   ),
        .DEBOUNCE_US   (DEBOUNCE_US  ),
        .TIMEOUT_US    (TIMEOUT_US   )
    ) u_driver (
        .i_clk          (i_clk),
        .i_rst          (i_rst),
        .i_ps2_clk      (i_ps2_clk),
        .i_ps2_data     (i_ps2_data),
        .o_ps2_trcn_done(ps2_trcn_done),
        .o_ps2_valid    (ps2_valid),
        .o_ps2_id       (ps2_id),
        .o_ps2_data     (ps2_data)
    );

    // ----------------------------------------------------------------- //
    // Scan code selection
    // ----------------------------------------------------------------- //
    logic set1;
    logic set1_prev;
    logic set_changed;

    assign set1 = (i_scan_code == SCAN_CODE_1_LEVEL);

    always_ff @(posedge i_clk) begin
        set1_prev <= set1;
    end

    assign set_changed = (set1 != set1_prev);

    // ----------------------------------------------------------------- //
    // Key code -> bound key (one-hot, 0 for any other key)
    // ----------------------------------------------------------------- //
    function automatic logic [K_COUNT-1: 0] bound_key(
        input logic        scan_set1,
        input logic        ext,
        input logic [6: 0] code            // without the release bit
    );
        bound_key = '0;
        if (scan_set1) begin
            if (!ext) begin
                case (code)
                    7'h39:   bound_key[K_SPACE] = 1'b1;
                    7'h11:   bound_key[K_W]     = 1'b1;
                    7'h1F:   bound_key[K_S]     = 1'b1;
                    7'h01:   bound_key[K_ESC]   = 1'b1;
                    7'h19:   bound_key[K_P]     = 1'b1;
                    default: ;
                endcase
            end else begin
                case (code)
                    7'h48:   bound_key[K_UP]    = 1'b1;
                    7'h50:   bound_key[K_DOWN]  = 1'b1;
                    default: ;
                endcase
            end
        end else begin
            if (!ext) begin
                case (code)
                    7'h29:   bound_key[K_SPACE] = 1'b1;
                    7'h1D:   bound_key[K_W]     = 1'b1;
                    7'h1B:   bound_key[K_S]     = 1'b1;
                    7'h76:   bound_key[K_ESC]   = 1'b1;
                    7'h4D:   bound_key[K_P]     = 1'b1;
                    default: ;
                endcase
            end else begin
                case (code)
                    7'h75:   bound_key[K_UP]    = 1'b1;
                    7'h72:   bound_key[K_DOWN]  = 1'b1;
                    default: ;
                endcase
            end
        end
    endfunction

    // ----------------------------------------------------------------- //
    // Byte stream parser
    // ----------------------------------------------------------------- //
    logic                ext;               // 0xE0 seen
    logic                brk;               // 0xF0 seen (scan code 2)
    logic [2: 0]         skip;              // bytes of a `pause` sequence still to ignore
    logic [K_COUNT-1: 0] keys;              // which bound keys are held

    logic                is_prefix;         // this byte is a prefix, not a key code
    logic                release_key;
    logic [K_COUNT-1: 0] hit;

    always_comb begin
        is_prefix   = (skip != '0)
                    | (ps2_data == PREFIX_EXT)
                    | (ps2_data == PREFIX_PAUSE)
                    | (!set1 & (ps2_data == PREFIX_BREAK));
        release_key = set1 ? ps2_data[7] : brk;

        // scan code 2 codes of the bound keys are below 0x80
        hit = bound_key(set1, ext, ps2_data[6: 0]);
        if (!set1 && ps2_data[7]) hit = '0;
        if (is_prefix)            hit = '0;
    end

    always_ff @(posedge i_clk) begin
        if (i_rst | set_changed) begin
            ext  <= 1'b0;
            brk  <= 1'b0;
            skip <= '0;
            keys <= '0;
        end else if (ps2_valid) begin
            if (skip != '0) begin
                skip <= skip - 1'b1;
                ext  <= 1'b0;
                brk  <= 1'b0;
            end else if (ps2_data == PREFIX_PAUSE) begin
                skip <= set1 ? PAUSE_REST_SET1 : PAUSE_REST_SET2;
                ext  <= 1'b0;
                brk  <= 1'b0;
            end else if (ps2_data == PREFIX_EXT) begin
                ext  <= 1'b1;
            end else if (!set1 && ps2_data == PREFIX_BREAK) begin
                brk  <= 1'b1;
            end else begin
                if (release_key) keys <= keys & ~hit;
                else             keys <= keys |  hit;
                ext  <= 1'b0;
                brk  <= 1'b0;
            end
        end
    end

    // ----------------------------------------------------------------- //
    // Buttons
    // ----------------------------------------------------------------- //
    assign o_key_jump  = keys[K_SPACE] | keys[K_W]   | keys[K_UP];
    assign o_key_duck  = keys[K_S]     | keys[K_DOWN];
    assign o_key_pause = keys[K_ESC]   | keys[K_P];
endmodule

// =============================================================================
// color_picker.sv
// Turns a screen_color into RGB. Each colour has a day and a night value and the
// result is blended by `i_night_level` (0 = day, max = night), so the theme
// fades instead of switching. One clock of latency; blank (black) while
// `i_valid` is low.
// =============================================================================
module color_picker
    import dino_pkg::*;
(
    input i_clk,
    input i_rst,
    input [1: 0] i_color,
    input i_valid,
    input [NIGHT_LEVEL_WIDTH-1: 0] i_night_level,

    output logic[COLOR_DEPTH-1: 0] o_r,
    output logic[COLOR_DEPTH-1: 0] o_g,
    output logic[COLOR_DEPTH-1: 0] o_b
);
    localparam int MAXV = (1 << COLOR_DEPTH) - 1;

    typedef logic [COLOR_DEPTH-1: 0] chan_t;
    typedef struct packed { chan_t r; chan_t g; chan_t b; } rgb_t;

    // palette levels are written 0..3 and scaled to COLOR_DEPTH bits
    function automatic chan_t lvl(input int v);
        lvl = chan_t'(v * MAXV / 3);
    endfunction

    function automatic rgb_t day(input screen_color c);
        case (c)
            SCREEN_COLOR_FG:   day = '{r: lvl(1), g: lvl(1), b: lvl(1)};
            SCREEN_COLOR_SKY:  day = '{r: lvl(2), g: lvl(3), b: lvl(3)};
            SCREEN_COLOR_STAR: day = '{r: lvl(3), g: lvl(3), b: lvl(3)};   // invisible on the day background
            default:           day = '{r: lvl(3), g: lvl(3), b: lvl(3)};   // background
        endcase
    endfunction

    function automatic rgb_t night(input screen_color c);
        case (c)
            SCREEN_COLOR_FG:   night = '{r: lvl(2), g: lvl(2), b: lvl(2)};
            SCREEN_COLOR_SKY:  night = '{r: lvl(0), g: lvl(0), b: lvl(1)};
            SCREEN_COLOR_STAR: night = '{r: lvl(3), g: lvl(3), b: lvl(3)};
            default:           night = '{r: lvl(0), g: lvl(0), b: lvl(0)};
        endcase
    endfunction

    // (day * (2^W - level) + night * level + half) >> W
    function automatic chan_t blend(input chan_t d, input chan_t n, input logic [NIGHT_LEVEL_WIDTH-1: 0] level);
        int acc;
        acc   = int'(d) * ((1 << NIGHT_LEVEL_WIDTH) - int'(level))
              + int'(n) * int'(level)
              + (1 << (NIGHT_LEVEL_WIDTH - 1));
        blend = chan_t'(acc >> NIGHT_LEVEL_WIDTH);
    endfunction

    screen_color color;
    rgb_t        d, n;

    always_comb begin
        color = screen_color'(i_color);
        d     = day(color);
        n     = night(color);
    end

    always_ff @(posedge i_clk) begin
        if (i_rst || !i_valid) begin
            o_r <= '0;
            o_g <= '0;
            o_b <= '0;
        end else begin
            o_r <= blend(d.r, n.r, i_night_level);
            o_g <= blend(d.g, n.g, i_night_level);
            o_b <= blend(d.b, n.b, i_night_level);
        end
    end

endmodule

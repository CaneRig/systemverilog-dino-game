`timescale 1ns / 1ps

// Fake renderers, test fixtures for the pipeline checker of rd_pipeline/testbench.py: one correct
// pipeline and three broken ones. They have the interface of an rd_* renderer, and every one of them
// is meant to draw the same picture, fake_pixel(x, y), so the checker's verdict is the only thing that
// differs between them.
package fake_rd_pkg;
    import dino_pkg::*;

    // {trnsp, color}: a quarter of the pixels is opaque, with a color that depends on the position
    function automatic logic [2: 0] fake_pixel(input logic [SCREEN_COORD_WIDTH-1: 0] x,
                                               input logic [SCREEN_COORD_WIDTH-1: 0] y);
        logic [15: 0] h;
        h = 16'(x) * 16'd7 + 16'(y) * 16'd13 + 16'(x ^ y);
        fake_pixel = {(h[1: 0] != 2'b00), h[4: 3]};
    endfunction
endpackage

// ---------------------------------------------------------------------------
// Correct: a fully pipelined renderer, one pixel per clock, LATENCY clocks from (x, y) to the output
// ---------------------------------------------------------------------------
module fake_rd_pipelined #(
    parameter int LATENCY = 3
) (
    input i_clk,
    input i_rst,

    input  wire [dino_pkg::SCREEN_COORD_WIDTH-1: 0] i_px,
    input  wire [dino_pkg::SCREEN_COORD_WIDTH-1: 0] i_py,

    output logic                  o_valid,
    output dino_pkg::screen_color o_color,
    output logic                  o_trnsp
);
    import fake_rd_pkg::*;

    logic [LATENCY-1: 0][3: 0] pipe;            // {valid, trnsp, color}

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            pipe <= '0;
        end else begin
            pipe[0] <= {1'b1, fake_pixel(i_px, i_py)};
            for (int i = 1; i < LATENCY; i++) pipe[i] <= pipe[i-1];
        end
    end

    assign {o_valid, o_trnsp, o_color} = pipe[LATENCY-1];
endmodule

// ---------------------------------------------------------------------------
// Broken: the output of a pixel depends on the previous pixel (the color is mixed with the previous
// transparency), so a stream gives other results than the same pixels one by one
// ---------------------------------------------------------------------------
module fake_rd_broken_state (
    input i_clk,
    input i_rst,

    input  wire [dino_pkg::SCREEN_COORD_WIDTH-1: 0] i_px,
    input  wire [dino_pkg::SCREEN_COORD_WIDTH-1: 0] i_py,

    output logic                  o_valid,
    output dino_pkg::screen_color o_color,
    output logic                  o_trnsp
);
    import fake_rd_pkg::*;

    logic [2: 0] pix;
    assign pix = fake_pixel(i_px, i_py);

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            o_valid <= 1'b0;
            o_color <= dino_pkg::screen_color'(0);
            o_trnsp <= 1'b1;
        end else begin
            o_valid <= 1'b1;
            o_trnsp <= pix[2];
            o_color <= dino_pkg::screen_color'(pix[1: 0] ^ {1'b0, o_trnsp});   // o_trnsp: the previous pixel's
        end
    end
endmodule

// ---------------------------------------------------------------------------
// Broken: a stall every 4th clock, the input pixel of that clock is lost and the previous result
// is repeated, so it cannot take a pixel on every clock
// ---------------------------------------------------------------------------
module fake_rd_broken_stall (
    input i_clk,
    input i_rst,

    input  wire [dino_pkg::SCREEN_COORD_WIDTH-1: 0] i_px,
    input  wire [dino_pkg::SCREEN_COORD_WIDTH-1: 0] i_py,

    output logic                  o_valid,
    output dino_pkg::screen_color o_color,
    output logic                  o_trnsp
);
    import fake_rd_pkg::*;

    logic [1: 0] cnt;
    logic [3: 0] s1;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            cnt     <= '0;
            s1      <= '0;
            o_valid <= 1'b0;
            o_color <= dino_pkg::screen_color'(0);
            o_trnsp <= 1'b1;
        end else begin
            cnt <= cnt + 1'b1;
            if (cnt != 2'd3)                      // the stall: nothing is taken on every 4th clock
                s1 <= {1'b1, fake_pixel(i_px, i_py)};
            {o_valid, o_trnsp, o_color} <= s1;
        end
    end
endmodule

// ---------------------------------------------------------------------------
// Broken: the latency depends on the pixel, 2 clocks for a transparent one, an opaque one comes
// out of the older register
// ---------------------------------------------------------------------------
module fake_rd_broken_latency (
    input i_clk,
    input i_rst,

    input  wire [dino_pkg::SCREEN_COORD_WIDTH-1: 0] i_px,
    input  wire [dino_pkg::SCREEN_COORD_WIDTH-1: 0] i_py,

    output logic                  o_valid,
    output dino_pkg::screen_color o_color,
    output logic                  o_trnsp
);
    import fake_rd_pkg::*;

    logic [3: 0] s1, s2;

    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            s1 <= '0;
            s2 <= '0;
            o_valid <= 1'b0;
            o_color <= dino_pkg::screen_color'(0);
            o_trnsp <= 1'b1;
        end else begin
            s1 <= {1'b1, fake_pixel(i_px, i_py)};
            s2 <= s1;
            {o_valid, o_trnsp, o_color} <= s1[2] ? s1 : s2;        // s1[2]: transparent
        end
    end
endmodule

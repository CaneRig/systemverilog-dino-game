// idea from https://kishimotostudios.com/articles/aabb_collision/
import dino_pkg::*;

// =============================================================================
// Axis-aligned bounding-box collision test for two packed `rect_t` inputs.
// `i_first` and `i_second` are decoded into `rect_t` and checked for separation on each axis.
// `o_collide` is registered and updates only when `i_valid` is high.
// Touching edges count as a collision because separation uses strict `>` and `<` comparisons.
// =============================================================================

module aabb_test
(
    input i_clk,
    input i_rst,
    input i_valid,

    input[COLLIDER_WIDTH-1: 0] i_first,
    input[COLLIDER_WIDTH-1: 0] i_second,

    output logic o_collide
);
    rect_t first;
    rect_t second;

    assign first = i_first;
    assign second = i_second;

    // register
    logic is_collide;

    always_ff @(posedge i_clk) begin
        if(i_rst)
            o_collide <= '0;
        else if(i_valid)
            o_collide <= is_collide;
    end

    // collision determining
    logic right, left, above, below;

    always_comb begin
        right   = first.min_x > second.max_x;
        left    = first.max_x < second.min_x;
        above   = first.min_y > second.max_y;
        below   = first.max_y < second.min_y;

        is_collide = ~(right | left | above | below);
    end

endmodule
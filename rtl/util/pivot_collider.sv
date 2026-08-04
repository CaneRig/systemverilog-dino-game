// Turns a bottom-left pivot plus a size into an AABB rectangle
module pivot_collider
    import dino_pkg::*;
(
    input [COORD_WIDTH-1: 0] i_x, // Bottom-left x coordinate of the collision box
    input [COORD_WIDTH-1: 0] i_y, // Bottom-left y coordinate of the collidion box
    input [COORD_WIDTH-1: 0] i_w, // Width of the collider
    input [COORD_WIDTH-1: 0] i_h, // Height of the collider

    output[COLLIDER_WIDTH-1: 0] o_collision
);

// Types
    rect_t collision;

    assign o_collision = collision;

    localparam logic [COORD_WIDTH-1:0] COORD_MAX = '1;

    // One extra bit so the sums cannot wrap before they are clamped.
    logic [COORD_WIDTH:0] max_x_full, max_y_full;

    always_comb begin
        max_x_full = {1'b0, i_x} + {1'b0, i_w};
        max_y_full = {1'b0, i_y} + {1'b0, i_h};

        collision.min_x = i_x;
        collision.min_y = i_y;

        collision.max_x = max_x_full[COORD_WIDTH] ? COORD_MAX
                                                  : max_x_full[COORD_WIDTH-1:0];
        collision.max_y = max_y_full[COORD_WIDTH] ? COORD_MAX
                                                  : max_y_full[COORD_WIDTH-1:0];
    end

endmodule
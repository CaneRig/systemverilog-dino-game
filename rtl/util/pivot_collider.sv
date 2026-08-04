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

    always_comb begin
        collision.min_x = i_x;
        collision.min_y = i_y;

        collision.max_x = i_x + i_w;
        collision.max_y = i_y + i_h;
    end

endmodule
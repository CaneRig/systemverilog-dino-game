module pivot_collider#(
    parameter   COORD_WIDTH,    
                COLLIDER_WIDTH
) (
    input [COORD_WIDTH-1: 0] i_x, // Bottom-left x coordinate of the collision box
    input [COORD_WIDTH-1: 0] i_y, // Bottom-left y coordinate of the collidion box
    input [COORD_WIDTH-1: 0] i_w, // Width of the collider
    input [COORD_WIDTH-1: 0] i_h, // Height of the collider

    output[COLLIDER_WIDTH-1: 0] o_collision
)

// Types
    typedef struct packed {
        logic[COORD_WIDTH-1: 0] min_x;
        logic[COORD_WIDTH-1: 0] max_x;
        logic[COORD_WIDTH-1: 0] min_y;
        logic[COORD_WIDTH-1: 0] max_y;
    } collider_t;


    collider_t collision;

    assign o_collision = collidion;

    always_comb begin
        collidion.min_x = i_x;
        collidion.min_y = i_y;

        collidion.max_x = i_x + i_w;
        collidion.max_y = i_y + i_h;
    end

endmodule
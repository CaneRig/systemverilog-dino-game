// idea from https://kishimotostudios.com/articles/aabb_collision/
module aabb_test#(
    parameter   COLLIDER_WIDTH,
                COORD_WIDTH
) (
    input i_clk,
    input i_rst,

    input[COLLIDER_WIDTH-1: 0] i_first,
    input[COLLIDER_WIDTH-1: 0] i_second,

    output logic o_collide
);
    // unpacking
    typedef struct packed {
        logic[COORD_WIDTH-1: 0] min_x;
        logic[COORD_WIDTH-1: 0] max_x;
        logic[COORD_WIDTH-1: 0] min_y;
        logic[COORD_WIDTH-1: 0] max_y;
    } collider_t;

    collider_t first;
    collider_t second;

    assign first = i_first;
    assign second = i_second;

    // register
    logic is_collide;

    always_ff @(posedge i_clk) begin 
        if(i_rst)
            o_collide <= '0;
        else
            o_collide <= is_collide;
    end

    // collision determinig
    wire right, left, above, below;

    always_comb begin
        right   = first.min_x > second.max_x;
        left    = first.max_x < second.min_x;
        above   = first.min_y > second.max_y;
        below   = first.max_y < second.min_y;

        is_collide = ~(right | left | above | below);
    end 

endmodule
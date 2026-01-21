// idea from https://kishimotostudios.com/articles/aabb_collision/
module aabb_test(
    input i_clk,
    input i_rst,

    input[dino_config::COLLIDER_WIDTH-1: 0] i_first,
    input[dino_config::COLLIDER_WIDTH-1: 0] i_second,

    output logic o_collide
);
    dino_config::collider_t first;
    dino_config::collider_t second;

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
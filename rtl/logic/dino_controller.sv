module dino_controller#(
    parameter   COORD_WIDTH,    
                SPEED_WIDTH,    
                RENDER_WIDTH,   
                COLLIDER_WIDTH
) (
    input i_clk,
    input i_rst,
    input i_jump,
    input i_crouch,
    input i_paused,

    output [COORD_WIDTH-1: 0]    o_ypos,
    output [SPEED_WIDTH-1: 0]    o_speed,
    output [RENDER_WIDTH-1: 0]   o_render,
    output [COLLIDER_WIDTH-1:0]  o_collision
);

/// TODO: IMPLEMENT
    logic [COORD_WIDTH-1: 0] dino_y;
    logic [SPEED_WIDTH-1: 0] speed;

endmodule
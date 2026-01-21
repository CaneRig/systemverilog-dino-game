module dino_controller(
    input i_clk,
    input i_rst,
    input i_jump,
	 input i_tick,
    input i_crouch,
    input i_paused,
    input i_gametick,

    output [dino_config::COORD_WIDTH-1: 0]    o_ypos,
    output [dino_config::SPEED_WIDTH-1: 0]    o_speed,
    output [dino_config::RENDER_WIDTH-1: 0]   o_render,
    output [dino_config::COLLIDER_WIDTH-1:0]  o_collision
);

/// TODO: SET CONSTANTS
    localparam logic[dino_config::SPEED_WIDTH-1: 0] ACCELETAION = 3;
    localparam logic[dino_config::SPEED_WIDTH-1: 0] MAX_VELOCITY = 10;

    localparam logic[dino_config::COORD_WIDTH-1: 0] INIITAL_JUMP_VELOCITY = 1;
// localparam logic[dino_config::COORD_WIDTH-1: 0] 

/// TODO: IMPLEMENT
    logic [dino_config::COORD_WIDTH-1: 0] dino_y;
    logic [dino_config::SPEED_WIDTH-1: 0] speed;

    logic [dino_config::COORD_WIDTH-1: 0] jump_velocity;

    logic is_jumping;
    logic is_croutch;
    logic speed_drop;

    // registers
    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            dino_y <= '0;
            speed <= '0;

            is_jumping <= '0;
            is_croutch <= '0;
            speed_drop <= '0;

            jump_velocity <= '0;
        end else if (i_paused | ~i_tick) begin // if paused or out-of-tick
            dino_y <= dino_y;
            speed <= speed;

            is_jumping <= is_jumping;
            is_croutch <= is_croutch;

            jump_velocity <= jump_velocity;
        end
        else begin
            dino_y <= dino_y_next;
            speed <= speed_next;

            is_jumping <= is_jumping_next;
            is_croutch <= is_croutch_next;

            jump_velocity <= jump_velocity_next;
        end
    end

    // speed logic
    logic [dino_config::SPEED_WIDTH-1: 0] speed_next;

    always_comb begin 
        if(speed < MAX_VELOCITY)
            speed_next = speed + ACCELETAION;
        else
            speed_next = speed;
    end

    // jump logic
    logic is_jumping_next;
    logic speed_drop_next;
    logic [dino_config::COORD_WIDTH-1: 0] jump_velocity_next;
    logic [dino_config::COORD_WIDTH-1: 0] dino_y_next;

    always_comb begin
        if(is_jumping) begin
            dino_y_next = dino_y + jump_velocity;

            // if(speed_drop_next) begin
        end else begin
            if(i_jump) begin
                is_jumping_next = '1;

                jump_velocity_next = INIITAL_JUMP_VELOCITY;
            end else begin
                is_jumping_next = '0;
            end
        end
    end

    // croutch logic
    logic is_croutch_next;


    // collider packing
    //pivot_collider#(
        
    //)


endmodule
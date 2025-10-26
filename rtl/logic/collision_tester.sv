//`include "enumerations.sv"

module collision_tester #(
    parameter   COLLIDER_WIDTH,
                OBSTICLE_COUNT,
                COORD_WIDTH
) (
    input i_clk,
    input i_rst,
    input[OBSTICLE_COUNT-1: 0][COLLIDER_WIDTH-1: 0] i_obsticles,
    input[COLLIDER_WIDTH-1: 0] i_dino_collider,
    input e_game_state i_state,

    output logic o_gameover
);


    // Registers
    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            o_gameover <= '0;
        end
        else begin
            o_gameover <= is_collided; 
        end 
    end

    // Colliding
    logic is_collided;
    logic[OBSTICLE_COUNT-1: 0] collided;

    assign is_collided = |collided;

    genvar i;
    generate
        for (i = 0; i < OBSTICLE_COUNT; ++i) begin : gen
            

            aabb_test#(
                .COLLIDER_WIDTH(COLLIDER_WIDTH),
                .COORD_WIDTH(COORD_WIDTH)
            ) ins_aabb (
                .i_clk(i_clk),
                .i_rst(i_rst),

                .i_first(i_dino_collider),
                .i_second(i_obsticles[i]),

                .o_collide(collided[i])
            );
        end
    endgenerate

endmodule
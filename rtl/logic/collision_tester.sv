module collision_tester (
    input i_clk,
    input i_rst,
    
    input[dino_config::OBSTICLE_COUNT-1: 0][dino_config::COLLIDER_WIDTH-1: 0] i_obsticles,
    input[dino_config::OBSTICLE_COUNT-1: 0] i_valid_collider, 
    input[dino_config::COLLIDER_WIDTH-1: 0] i_dino_collider,

    input game_state_t i_state,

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
    logic[dino_config::OBSTICLE_COUNT-1: 0] collided;

    assign is_collided = |(collided&i_valid_collider);

    // Test collision with every block
    genvar i;
    generate
        for (i = 0; i < dino_config::OBSTICLE_COUNT; ++i) begin : gen
            
            aabb_test ins_aabb (
                .i_clk(i_clk),
                .i_rst(i_rst),

                .i_first(i_dino_collider),
                .i_second(i_obsticles[i]),

                .o_collide(collided[i])
            );
        end
    endgenerate

endmodule
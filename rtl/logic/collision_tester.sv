import dino_pkg::*;

// =============================================================================
// Instantiates `OBJECT_COUNT AABB` comparators to check the dino collider against valid obstacle colliders,
// asserts collision only while the game is GAME_RUNNING, and registers o_collide (suppressed by `DEBUG_IMMORTAL`).
// =============================================================================

module collision_tester#(
    parameter int OBJECT_COUNT
) (
        input i_clk,
        input i_rst,
        
        input[OBJECT_COUNT-1: 0][COLLIDER_WIDTH-1: 0] i_obsticles,
        input[OBJECT_COUNT-1: 0] i_valid_collider, 
        input[COLLIDER_WIDTH-1: 0] i_dino_collider,

        input game_state_t i_state,

        output logic o_collide
);
    // ----------------------------------------------------------------- //
    // Colliding
    // ----------------------------------------------------------------- //
    logic is_collided;
    logic[OBJECT_COUNT-1: 0] collided;

    // Collisions only end the run while the game is actually running.
    assign is_collided = (i_state == GAME_RUNNING)
                       & (|(collided & i_valid_collider));

    // ----------------------------------------------------------------- //
    // Registers
    // ----------------------------------------------------------------- //
    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            o_collide <= '0;
        end
        else begin
            o_collide <= is_collided & ~DEBUG_IMMORTAL; 
        end 
    end

    // ----------------------------------------------------------------- //
    // Test collision with every block
    // ----------------------------------------------------------------- //
    genvar i;
    generate
        for (i = 0; i < OBJECT_COUNT; i = i + 1) begin : gen
            
            aabb_test u_aabb (
                .i_clk(i_clk),
                .i_rst(i_rst),

                .i_valid(i_valid_collider[i]),

                .i_first(i_dino_collider),
                .i_second(i_obsticles[i]),

                .o_collide(collided[i])
            );
        end
    endgenerate

endmodule
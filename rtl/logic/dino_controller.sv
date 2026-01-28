module dino_controller(
    input i_clk,
    input i_rst,
    input i_jump,
    input i_duck,
    input i_tick, // Game tick

    output [dino_config::COORD_WIDTH-1: 0]    o_ypos,
    output [dino_config::SPEED_WIDTH-1: 0]    o_speed,
    output [dino_config::COLLIDER_WIDTH-1:0]  o_collision,
    output [dino_config::RENDER_WIDTH-1:0]    o_render
);

    /// Types
    typedef enum logic[1:0] { DINO_RUN, DINO_JUMP, DINO_DUCK, DINO_DROP } dino_state_t;
    
    /// Declaration
    // Registers
    logic[dino_config::SPEED_WIDTH-1: 0]    speed;
    logic[dino_config::COORD_WIDTH-1: 0]    y; // y positions
    logic[dino_config::COORD_WIDTH-1: 0]    v; // vertical velocity
    dino_state_t                            current_state;
    logic                                   reached_min_height;
    logic                                   ducking;

    always_ff @( posedge i_clk ) begin : blockName
        if(rst) begin // reset
            speed <= dino_constants::INITIAL_SPEED;
            y <= '0;
            v <= '0;
            current_state <= DINO_RUN;
            reached_min_height <= '0;
            ducking <= '0;
        end else if (i_tick) begin // update values by tick
            speed               <= speed_next;
            y                   <= y_next;
            v                   <= v_next;
            current_state       <= state_next;
            reached_min_height  <= reached_min_height_next;
            ducking             <= ducking_next;
        end
    end

    // Output assiciated with registers
    assign o_ypos = y;
    assign o_speed = speed;

    // Register next values
    logic[dino_config::SPEED_WIDTH-1: 0]    speed_next;
    logic[dino_config::COORD_WIDTH-1: 0]    y_next; // y positions
    logic[dino_config::COORD_WIDTH-1: 0]    v_next; // vertical velocity
    dino_state_t                            state_next;
    logic                                   reached_min_height_next;
    logic                                   ducking_next;

    /// FSM LOGIC
    always_comb begin
        state_next = current_state;
        v_next = v;
        ducking_next = ducking;

        case(current_state)
            DINO_RUN: begin
                    if(i_jump) begin // goto jump state & set initial jump velocity
                        v_next = dino_constants::INITIAL_JUMP_VELOCITY - speed/10;
                        state_next = DINO_JUMP;
                    end
                    if(i_duck) begin // goto ducking state
                        state_next = DINO_DROP;
                    end
                end
            DINO_JUMP:begin
                    // update varrables
                    y_next = y + v;
                    v_next = v + dino_constants::GRAVITY;

                    // Test if we reached min jump height
                    if(y >= dino_constants::MIN_JUMP_HEIGHT) begin // TEST: COMPARISON SYNTHSIS CORRECTNESS
                        reached_min_height_next = '1;
                    end

                    // We stopped jumping or reached maximum height
                    if(~i_jump || y > dino_constants::MAX_JUMP_HEIGHT) begin // TEST: COMPARISON SYNTHSIS CORRECTNESS
                        // stop jumping
                        if(reached_min_height && (v > dino_constants::DROP_VELOCITY)) begin
                            v = dino_constants::DROP_VELOCITY;
                        end
                    end
                    
                    if(i_duck) begin // goto droping state
                        state_next = DINO_DROP;
                        v_next = '0;
                    end

                    // Test if we landed
                    if(y <= 0) begin // TEST: COMPARISON SYNTHSIS CORRECTNESS
                        // Forget everything about last jump
                        y_next = '0;
                        v_next = '0;
                        reached_min_height_next = '0;

                        if(i_duck) begin
                            state_next = DINO_DUCK;
                        end else begin
                            state_next = DINO_RUN;
                        end 
                    end
                end
            DINO_DUCK:begin
                    ducking_next = i_duck;
                    if(~i_duck) begin // Stopped ducking
                        state_next = DINO_RUN;
                    end
                end
            DINO_DROP:begin
                    // Update metrics
                    y_next = y + v;
                    v_next = v + dino_constants::GRAVITY;

                    // We assume that minimum height is reached
                    reached_min_height_next = '1;

                    // Test if landed
                    if(y <= 0) begin // TEST: COMPARISON SYNTHSIS CORRECTNESS
                        // Forget everything about last jump
                        y_next = '0;
                        v_next = '0;
                        reached_min_height_next = '0;

                        if(i_duck) begin
                            state_next = DINO_DUCK;
                        end else begin
                            state_next = DINO_RUN;
                        end 
                    end
                end
        endcase
    end

    // Speed increace logic
    add_saturation#(
        .WIDTH(dino_config::SPEED_WIDTH),
        .MIN_VALUE(0),
        .MAX_VALUE(dino_constants::MAX_SPEED)
    ) ins_speed_adder (
        .i_a(speed),
        .i_b(dino_constants::ACCELERATION),
        .o_sum(speed_next)
    );

    /// TODO: output: render, 

    /// Dimention output
    logic[COORD_WIDTH-1: 0] dino_height;
    localparam dino_width = dino_constants::DINO_STANDING.width;
    texture_t dino_texture;

    always_ff @( posedge i_clk ) begin
        if(i_rst | ~ducking) begin
            dino_height <= dino_constants::DINO_STANDING.height;
            dino_texture <= dino_constants::TEX_DINO_RUN;
        end else begin
            dino_height <= dino_constants::DINO_DUCK.height;
            dino_texture <= dino_constants::TEX_DINO_DUCK;
        end
    end

    // Setup collision
    pivot_collider ins_coll_gen (
        .i_x(dino_constants::DINO_X_POS),
        .i_y(y),
        .i_w(dino_width),
        .i_h(dino_height),

        .o_collision(o_collision)
    );

    // Setup renderer
    renderer_t output_renderer;

    always_comb begin
        output_renderer.texture = dino_texture;
        output_renderer.x = dino_constants::DINO_X_POS;
        output_renderer.y = y;

        o_render = output_renderer;
    end

endmodule
import dino_pkg::*;

// =============================================================================
// Dino state machine with run, jump, duck and forced drop, plus speed ramp, collision box, renderer payload and jump sound pulse.
//
// - FSM: `DINO_RUN` -> `DINO_JUMP` on `i_jump`, or -> `DINO_DUCK` on `i_duck`
// - `DINO_JUMP` -> `DINO_DROP` on `i_duck`, -> `DINO_RUN` / `DINO_DUCK` on landing
// - `DINO_DUCK` -> `DINO_RUN` when `i_duck` clears
// - `DINO_DROP` -> `DINO_RUN` / `DINO_DUCK` on landing
// - speed rises every `TICKS_PER_ACCELERATION` ticks and saturates at `MAX_SPEED`
// - `o_au_jump` pulses when entering `DINO_JUMP` on a tick
//
// Corner cases:
// - reset sets `speed = INITIAL_SPEED`, `y = 0`, `v = 0`, state `DINO_RUN`
// - landing clamps `y` / `v` to zero
// - the max corner of `o_collision` saturates at `COORD_MAX` instead of wrapping
// =============================================================================

module dino_controller
(
    input i_clk,
    input i_rst,
    input i_jump,
    input i_duck,
    input i_tick, // Game tick

    output o_au_jump,
    output logic[COORD_WIDTH-1: 0]    o_ypos,
    output logic[SPEED_WIDTH-1: 0]    o_speed,
    output logic[COLLIDER_WIDTH-1:0]  o_collision,
    output logic[RENDER_WIDTH-1:0]    o_render
);

    // ----------------------------------------------------------------- //
    // Types
    // ----------------------------------------------------------------- //
    typedef enum logic[1:0] { DINO_RUN, DINO_JUMP, DINO_DUCK, DINO_DROP } dino_state_t;

    // ----------------------------------------------------------------- //
    // Declaration
    // ----------------------------------------------------------------- //
    // Registers
    logic signed[COORD_WIDTH-1: 0]    y; // y positions
    logic signed[COORD_WIDTH-1: 0]    v; // vertical velocity
    logic[SPEED_WIDTH-1: 0]           speed;
    dino_state_t                      current_state;
    logic                             reached_min_height;
    logic                             ducking;

    // ----------------------------------------------------------------- //
    // Register next values 
    // ----------------------------------------------------------------- //
    logic[SPEED_WIDTH-1: 0]    speed_next;
    logic signed[COORD_WIDTH-1: 0]    y_next; // y positions
    logic signed[COORD_WIDTH-1: 0]    v_next; // vertical velocity
    dino_state_t               state_next;
    logic                      reached_min_height_next;
    logic                      ducking_next;

    always_ff @( posedge i_clk ) begin
        if(i_rst) begin // reset
            speed <= INITIAL_SPEED;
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

    // ----------------------------------------------------------------- //
    // Output assiciated with registers
    // ----------------------------------------------------------------- //
    assign o_ypos = y;
    assign o_speed = speed;

    // Widened product for the drop-step calculation. Doing this inline as
    // `(v * SPEED_DROP_COEFFICIENT) >> FRACTIONAL_PART_WIDTH` silently truncates
    // the product to COORD_WIDTH bits *before* the shift, which throws away the
    // integer part of the result.
    localparam int PROD_WIDTH = COORD_WIDTH + SPEED_WIDTH;
    logic signed [PROD_WIDTH-1:0] drop_step;
    assign drop_step = (PROD_WIDTH'($signed(v)) * PROD_WIDTH'($signed(SPEED_DROP_COEFFICIENT))) >>> FRACTIONAL_PART_WIDTH;   // arithmetic shift

    // ----------------------------------------------------------------- //
    // FSM LOGIC
    // ----------------------------------------------------------------- //
    always_comb begin
        state_next = current_state;
        v_next = v;
        y_next = y;
        reached_min_height_next = reached_min_height;
        ducking_next = ducking;

        case(current_state)
            DINO_RUN: begin
                    if(i_jump) begin // goto jump state & set initial jump velocity
                        v_next = INTIAL_JUMP_VELOCITY - (speed/8);
                        state_next = DINO_JUMP;
                    end
                    if(i_duck) begin // goto ducking state
                        state_next = DINO_DUCK;
                    end
                end
            DINO_JUMP:begin
                    // update varrables
                    y_next = y + v;
                    v_next = v + GRAVITY;

                    // Test if we reached min jump height
                    if(y_next >= MIN_JUMP_HEIGHT) begin // TEST: COMPARISON SYNTHSIS CORRECTNESS
                        reached_min_height_next = '1;
                    end

                    // We stopped jumping or reached maximum height
                    if(~i_jump || y_next >= MAX_JUMP_HEIGHT) begin // TEST: COMPARISON SYNTHSIS CORRECTNESS
                        // stop jumping
                        if(reached_min_height_next && (v_next > DROP_VELOCITY)) begin
                            v_next = DROP_VELOCITY;
                        end
                    end

                    if(i_duck) begin // goto droping state
                        state_next = DINO_DROP;
                        v_next = '0;
                    end

                    // Test if we landed
                    if(y_next <= 0) begin // TEST: COMPARISON SYNTHSIS CORRECTNESS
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
                    y_next = y + COORD_WIDTH'(drop_step);
                    v_next = v + GRAVITY;

                    // We assume that minimum height is reached
                    reached_min_height_next = '1;

                    // Test if landed
                    if(y_next <= 0) begin // TEST: COMPARISON SYNTHSIS CORRECTNESS
                        // Forget everything about last jump
                        y_next = '0;
                        v_next = '0;
                        reached_min_height_next = '0;

                        if(i_duck) begin // start ducking
                            state_next = DINO_DUCK;
                        end else begin // stop ducking
                            state_next = DINO_RUN;
                        end
                    end
                end
            default: ; // all outputs already hold their default assignments
        endcase
    end

    // ----------------------------------------------------------------- //
    // Speed increace logic
    // ----------------------------------------------------------------- //
    localparam ACCELERATION_COUNTER_WIDTH   = $clog2(TICKS_PER_ACCELERATION) + 1;
    localparam ACCELERATION_COUNTER_TARGET  = ACCELERATION_COUNTER_WIDTH'(TICKS_PER_ACCELERATION);

    logic[ACCELERATION_COUNTER_WIDTH-1: 0]  acceleration_counter;
    logic[SPEED_WIDTH-1: 0]                 speed_accelerated;
    logic                                   should_accelerate;

    always_ff @(posedge i_clk) begin
        if(i_rst) begin
            acceleration_counter <= '0;
        end else if (i_tick) begin
            if(should_accelerate) begin
                acceleration_counter <= '0;
            end else begin
                acceleration_counter <= acceleration_counter + ACCELERATION_COUNTER_WIDTH'(1);
            end
        end
    end

    assign should_accelerate = acceleration_counter == ACCELERATION_COUNTER_WIDTH;

    add_saturation#(
        .WIDTH(SPEED_WIDTH),
        .MIN_VALUE(0),
        .MAX_VALUE(MAX_SPEED)
    ) u_speed_adder (
        .i_a(speed),
        .i_b(ACCELERATION),
        .o_sum(speed_accelerated)
    );
    // We accelerate every `TICKS_PER_ACCELERATION` ticks
    assign speed_next = (should_accelerate)? speed_accelerated : speed; 

    // ----------------------------------------------------------------- //
    /// Dimention output
    // ----------------------------------------------------------------- //
    logic[COORD_WIDTH-1: 0] dino_height;
    logic[COORD_WIDTH-1: 0] dino_width;
    texture_t dino_texture;

    always_ff @( posedge i_clk ) begin
        if(i_rst | ~ducking) begin // standing dino
            dino_height  <= DIM_DINO_STANDING.height;
            dino_width	 <= DIM_DINO_STANDING.width;
            dino_texture <= TEX_DINO_RUN;
        end else begin // laying dino
            dino_height  <= DIM_DINO_DUCK.height;
            dino_width	 <= DIM_DINO_DUCK.width;
            dino_texture <= TEX_DINO_DUCK;
        end
    end

    // ----------------------------------------------------------------- //
    // Setup collision box
    // ----------------------------------------------------------------- //
    // The box is the bottom-left corner (DINO_X_POS, y) plus the size of the current pose. One extra
    // bit keeps the sums from wrapping, the max corner saturates at COORD_MAX.
    localparam logic [COORD_WIDTH-1: 0] COORD_MAX = '1;

    rect_t                collision_box;
    logic [COORD_WIDTH:0] box_max_x, box_max_y;

    always_comb begin
        box_max_x = {1'b0, DINO_X_POS} + {1'b0, dino_width};
        box_max_y = {1'b0, y}          + {1'b0, dino_height};

        collision_box.min_x = DINO_X_POS;
        collision_box.min_y = y;
        collision_box.max_x = box_max_x[COORD_WIDTH] ? COORD_MAX : box_max_x[COORD_WIDTH-1: 0];
        collision_box.max_y = box_max_y[COORD_WIDTH] ? COORD_MAX : box_max_y[COORD_WIDTH-1: 0];
    end

    assign o_collision = collision_box;

    // ----------------------------------------------------------------- //
    // Setup renderer
    // ----------------------------------------------------------------- //
    renderer_t output_renderer;

    always_comb begin // combine renderer blocks
        output_renderer.texture = dino_texture;
        output_renderer.x = DINO_X_POS;
        output_renderer.y = y;

        o_render = output_renderer;
    end

    // ----------------------------------------------------------------- //
    // Setup audio
    // ----------------------------------------------------------------- //
    assign o_au_jump = current_state != DINO_JUMP && state_next == DINO_JUMP && i_tick;

endmodule
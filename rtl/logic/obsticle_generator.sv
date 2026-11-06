// =============================================================================
//  Hardware port of `ObsticleGenerator` from model.py.
//
//  On every game tick (i_tick):
//    1. each live obstacle moves left by the current speed      (item.x -= speed)
//    2. an obstacle is retired once  x + width < 0
//    3. a new obstacle is spawned at x = SCREEN_WIDTH when nothing is alive, or when
//       the last spawned one satisfies  x + width + gap <= SCREEN_WIDTH
//
//  Spawn parameters follow the model exactly (gap_mul == 1, as it is called):
//      type    = rand(0, get_max_obs_by_speed(speed))
//      min_gap = width * speed + MIN_GAP[type]
//      max_gap = min_gap * MAX_GAP_COEFFICIENT            (1.5)
//      gap     = rand(min_gap, max_gap)
//
//  Every coordinate is fixed point with FRACTIONAL_PART_WIDTH fractional bits,
//  the same format the dino and the collider use. `y` grows upwards from the
//  ground line, matching model.py's draw call
//  (DRAW_REGION_BEGIN + DRAW_REGION_HEIGHT - y - height).
// =============================================================================
import dino_pkg::*;

module obsticle_generator
#(
    // 1 -> a type may only be picked once i_speed reached its min_speed, so
    //      pterodactyls show up late (this is what the sorted OBSTACLES table
    //      and get_max_obs_by_speed() are meant to do).
    // 0 -> every type is available from the very first spawn, which is the
    //      literal behaviour of model.py today: get_max_obs_by_speed() returns
    //      len(OBSTACLES)-1 before its while loop can ever run.
    parameter bit SPEED_GATED_TYPES = 1'b1,

    parameter int RNG_INIT_TYPE     = 32'h0000_0001,
    parameter int RNG_INIT_GAP      = 32'h1234_5678
)(
    input i_clk,
    input i_rst,
    input i_tick,
    input[SPEED_WIDTH-1: 0] i_speed,

    output[COLLIDEDED_COUNT-1: 0][COLLIDER_WIDTH-1: 0]  o_obsticles,
    output[COLLIDEDED_COUNT-1: 0]                       o_obsticles_valid,
    output[OBSTICLE_COUNT-1: 0][RENDER_WIDTH-1: 0]      o_renderers
);

    // ----------------------------------------------------------------- //
    // Local sizes
    // ----------------------------------------------------------------- //
    localparam int NUM_TYPES      = 8;                     // rows of the table below
    localparam int TYPE_IDX_WIDTH = $clog2(NUM_TYPES);     // 3
    localparam int SLOT_IDX_WIDTH = $clog2(OBSTICLE_COUNT);

    // The internal x needs more head-room than COORD_WIDTH: it goes negative while an obstacle leaves the screen, and gaps reach ~1700 px.
    localparam int X_INT_WIDTH = 13;
    localparam int X_WIDTH     = X_INT_WIDTH + FRACTIONAL_PART_WIDTH;              // 19, signed
    localparam int GAP_WIDTH   = X_WIDTH;                  // unsigned
    localparam int RND_WIDTH   = 16;                       // random bits per draw

    localparam logic [COORD_WIDTH-1: 0]    COORD_MAX = '1;
    // Any code outside texture_t means "draw nothing"; used for free slots, because o_renderers has no per-slot valid bit.
    localparam logic [TEXTURE_WIDTH-1: 0]  TEX_NONE                  = '1;
    localparam logic signed [X_WIDTH-1: 0] SCREEN_FX                 = X_WIDTH'(SCREEN_WIDTH * MANTISSA);
    localparam logic signed [X_WIDTH  : 0] SCREEN_FX_S               = (X_WIDTH+1)'(SCREEN_WIDTH * MANTISSA);
    localparam logic signed [X_WIDTH  : 0] COORD_MAX_S               = (X_WIDTH+1)'((1 << COORD_WIDTH) - 1);
    localparam logic [SPEED_WIDTH-1: 0]    LARGE_CACTUS_MIN_SPEED    = SPEED_WIDTH'(MANTISSA * 4);          // 4.0
    localparam logic [SPEED_WIDTH-1: 0]    LARGE_X3_CACTUSS_MIN_SPEED= SPEED_WIDTH'(MANTISSA * 25 / 6);     // 4.3
    localparam logic [SPEED_WIDTH-1: 0]    PTERO_MIN_SPEED           = SPEED_WIDTH'(MANTISSA * 5);     // 8.5



    // ----------------------------------------------------------------- //
    // Obstacle LUT's
    // ----------------------------------------------------------------- //
    function automatic logic [7: 0] obs_width(input logic [TYPE_IDX_WIDTH-1: 0] id);
        case (id)
            3'd0: obs_width     = 8'd16;   // small cactus x1
            3'd1: obs_width     = 8'd33;   // small cactus x2
            3'd2: obs_width     = 8'd23;   // large cactus x1
            3'd3: obs_width     = 8'd39;   // large cactus x2
            3'd4: obs_width     = 8'd50;   // large cactus x3
            default: obs_width  = 8'd42;   // pterodactyl
        endcase
    endfunction

    function automatic logic [7: 0] obs_height(input logic [TYPE_IDX_WIDTH-1: 0] id);
        case (id)
            3'd0: obs_height     = 8'd33;   // small cactus x1
            3'd1: obs_height     = 8'd33;   // small cactus x2
            3'd2: obs_height     = 8'd46;   // large cactus x1
            3'd3: obs_height     = 8'd46;   // large cactus x2
            3'd4: obs_height     = 8'd46;   // large cactus x3
            default: obs_height  = 8'd36; // pterodactyl
        endcase
    endfunction

    // bottom edge of the sprite above the ground line
    function automatic logic [7: 0] obs_y(input logic [TYPE_IDX_WIDTH-1: 0] id);
        case (id)
            3'd5: obs_y = 8'd40;   // high flight
            3'd6: obs_y = 8'd19;   // middle flight
            3'd7: obs_y = 8'(DIM_DINO_DUCK.height) + 2;   // low flight (duck under it)
            default: obs_y = 8'd0; // cacti sit on the ground
        endcase
    endfunction

    function automatic logic [7: 0] obs_min_gap(input logic [TYPE_IDX_WIDTH-1: 0] id);
        obs_min_gap = (id >= 3'd5) ? 8'd150 : 8'd100;
    endfunction

    function automatic logic [SPEED_WIDTH-1: 0] obs_min_speed(input logic [TYPE_IDX_WIDTH-1: 0] id);
        case (id)
            3'd0, 3'd1: obs_min_speed = SPEED_WIDTH'(0);            // small cactus x1, x2
            3'd2, 3'd3: obs_min_speed = LARGE_CACTUS_MIN_SPEED;     // large cactus x1, x2
            3'd4:       obs_min_speed = LARGE_X3_CACTUSS_MIN_SPEED; // large cactus x3
            default:    obs_min_speed = PTERO_MIN_SPEED;            // Pterodactyl
        endcase
    endfunction

    function automatic logic [TEXTURE_WIDTH-1: 0] obs_texture(input logic [TYPE_IDX_WIDTH-1: 0] id);
        case (id)
            3'd0:       obs_texture = TEX_CACTUS_SMALL_1;
            3'd1:       obs_texture = TEX_CACTUS_SMALL_2;
            3'd2:       obs_texture = TEX_CACTUS_LARGE_1;
            3'd3:       obs_texture = TEX_CACTUS_LARGE_2;
            3'd4:       obs_texture = TEX_CACTUS_LARGE_3;
            default:    obs_texture = TEX_PTERODACTYL;
        endcase
    endfunction

    // width in fixed point, widened to the internal position width (never < 0)
    function automatic logic signed [X_WIDTH-1: 0] width_fx(input logic [TYPE_IDX_WIDTH-1: 0] id);
        width_fx = X_WIDTH'(obs_width(id)) <<< FRACTIONAL_PART_WIDTH;
    endfunction

    // ----------------------------------------------------------------- //
    // Obstacle slots. Order inside the array does not matter: the collider and the renderer treat every slot independently, and `last_idx` remembers which slot holds the right-most (most recently spawned) obstacle.
    // ----------------------------------------------------------------- //
    logic signed [X_WIDTH       -1: 0] obs_x    [OBSTICLE_COUNT];
    logic        [TYPE_IDX_WIDTH-1: 0] obs_type [OBSTICLE_COUNT];
    logic        [GAP_WIDTH     -1: 0] obs_gap  [OBSTICLE_COUNT];
    logic        [OBSTICLE_COUNT-1: 0] obs_active;
    logic        [SLOT_IDX_WIDTH-1: 0] last_idx;

    logic signed [X_WIDTH       -1: 0] nx_x     [OBSTICLE_COUNT];
    logic        [OBSTICLE_COUNT-1: 0] nx_active;

    logic signed [X_WIDTH-1: 0] speed_fx;
    assign speed_fx = X_WIDTH'(i_speed);              // i_speed is always >= 0

    // ----------------------------------------------------------------- //
    // 1. / 2.  move left, retire what fell off the left edge
    // ----------------------------------------------------------------- //
    logic signed [X_WIDTH-1: 0] moved_x [OBSTICLE_COUNT];

    always_comb begin
        for (int i = 0; i < OBSTICLE_COUNT; i++) begin
            moved_x[i]   = obs_x[i] - speed_fx;
            nx_x[i]      = obs_active[i] ? moved_x[i] : obs_x[i];
            // model.py: `if item.x + item.width < 0: to_remove += 1`
            nx_active[i] = obs_active[i] && ((moved_x[i] + width_fx(obs_type[i])) >= 0);
        end
    end

    // ----------------------------------------------------------------- //
    // Spawn decision, pipelined (4 stages)
    //
    // The decision (free slot, `last.x + last.width + last.gap <= SCREEN_WIDTH`) only depends
    // on registered state (obs_*, last_idx), and that state only changes on a tick. The next
    // tick is far away (a game tick is ~60 Hz, PIPE_DEPTH is a handful of clocks), so the
    // decision is computed by a free-running pipeline and read, already registered, when
    // i_tick arrives. i_tick must come at least PIPE_DEPTH clocks after the previous tick
    // (and after a speed / reset change).
    // ----------------------------------------------------------------- //
    // stage 1: moved positions and retirement, registered
    logic signed [X_WIDTH-1: 0] nx_x_q [OBSTICLE_COUNT];
    logic [OBSTICLE_COUNT-1: 0] nx_active_q;

    always_ff @(posedge i_clk) begin
        for (int i = 0; i < OBSTICLE_COUNT; i++) nx_x_q[i] <= nx_x[i];
        nx_active_q <= nx_active;
    end

    // stage 2: free slot lookup (lowest free index wins) and the last obstacle's terms
    logic [SLOT_IDX_WIDTH-1: 0]     free_idx_c;
    logic                       free_found_c;

    always_comb begin
        free_idx_c   = '0;
        free_found_c = 1'b0;
        for (int i = OBSTICLE_COUNT-1; i >= 0; i--) begin
            if (!nx_active_q[i]) begin
                free_idx_c   = SLOT_IDX_WIDTH'(i);
                free_found_c = 1'b1;
            end
        end
    end

    logic [SLOT_IDX_WIDTH-1: 0] free_idx_s2, free_idx_s3;
    logic                       free_found_s2, free_found_s3;
    logic                       empty_s2;
    logic signed [X_WIDTH: 0]   last_x_s2, last_w_s2, last_gap_s2;

    always_ff @(posedge i_clk) begin
        free_idx_s2   <= free_idx_c;
        free_found_s2 <= free_found_c;
        empty_s2      <= (nx_active_q == '0);
        last_x_s2     <= (X_WIDTH+1)'(nx_x_q[last_idx]);                  // signed
        last_w_s2     <= (X_WIDTH+1)'(width_fx(obs_type[last_idx]));      // signed, >= 0
        last_gap_s2   <= signed'({1'b0, obs_gap[last_idx]});              // >= 0
    end

    // stage 3: the right edge of the last obstacle plus its gap
    logic signed [X_WIDTH: 0]   last_edge_s3;
    logic                       empty_s3;

    always_ff @(posedge i_clk) begin
        last_edge_s3  <= last_x_s2 + last_w_s2 + last_gap_s2;
        empty_s3      <= empty_s2;
        free_idx_s3   <= free_idx_s2;
        free_found_s3 <= free_found_s2;
    end

    // stage 4: the decision (free_idx / free_found are the registered lookup results)
    logic                       spawn_req;
    logic [SLOT_IDX_WIDTH-1: 0]     free_idx;
    logic                       free_found;

    always_ff @(posedge i_clk) begin
        spawn_req  <= empty_s3 || (last_edge_s3 <= SCREEN_FX_S);
        free_idx   <= free_idx_s3;
        free_found <= free_found_s3;
    end

    logic                       spawn_now;
    assign spawn_now = spawn_req && free_found;

    // ----------------------------------------------------------------- //
    // Randomness: two free running LCGs, high bits only (an LCG's low bits have very short periods, the top ones are the usable part).
    // ----------------------------------------------------------------- //
    logic [31: 0] rnd_type_raw;
    logic [31: 0] rnd_gap_raw;
    logic         lcg_rst = '0; // Each game should have unique obsticles, so reseting when session is being reseted is ambigious

    lcg_rand #(
        .INIT(RNG_INIT_TYPE)
    ) u_rng_type (
        .i_clk      (i_clk), 
        .i_rst      (lcg_rst), 
        .i_next     (i_tick), 
        .o_value    (rnd_type_raw)
    );

    lcg_rand #(
        .MULT(1103515245), 
        .INCR(12345), 
        .INIT(RNG_INIT_GAP)
    ) u_rng_gap (
        .i_clk      (i_clk), 
        .i_rst      (lcg_rst), 
        .i_next     (i_tick), 
        .o_value    (rnd_gap_raw)
    );

    logic [RND_WIDTH-1: 0] rnd_type_c;
    logic [RND_WIDTH-1: 0] rnd_gap_c;
    assign rnd_type_c = rnd_type_raw[31 -: RND_WIDTH];
    assign rnd_gap_c  = rnd_gap_raw [31 -: RND_WIDTH];

    // ----------------------------------------------------------------- //
    // Type selection and gap: rand(0, get_max_obs_by_speed(speed)), then
    //   min_gap = width * speed + MIN_GAP[type];  gap = min_gap + rand(0, min_gap / 2)
    //
    // Pipelined (6 stages), see the note at the spawn decision: only a comparator chain, one
    // multiplier or one adder sits between two registers. The record carries every
    // intermediate along with the result, so the type and the gap that are written together
    // always belong together; the fields that nothing but the testbench reads are pruned by
    // synthesis.
    // ----------------------------------------------------------------- //
    typedef struct packed {
        logic [SPEED_WIDTH        -1: 0] speed;
        logic [TYPE_IDX_WIDTH     -1: 0] max_type;
        logic [RND_WIDTH          -1: 0] rnd_type;
        logic [RND_WIDTH          -1: 0] rnd_gap;
        logic [TYPE_IDX_WIDTH     -1: 0] sel_type;
        logic [GAP_WIDTH          -1: 0] w_x_speed;      // width [px] * speed [px/tick, fixed point]
        logic [GAP_WIDTH          -1: 0] min_gap_fx;
        logic [GAP_WIDTH          -1: 0] gap_min;
        logic [GAP_WIDTH+RND_WIDTH-1: 0] gap_scaled;
        logic [GAP_WIDTH          -1: 0] new_gap;
    } gap_pipe_t;

    gap_pipe_t gp1, gp2, gp3, gp4, gp5, gp6;

    logic [TYPE_IDX_WIDTH-1: 0]     max_type_c;
    always_comb begin
        max_type_c = TYPE_IDX_WIDTH'(NUM_TYPES-1);
        if (SPEED_GATED_TYPES) begin
            max_type_c = '0;
            for (int i = 0; i < NUM_TYPES; i++)
                if (obs_min_speed(TYPE_IDX_WIDTH'(i)) <= i_speed)
                    max_type_c = TYPE_IDX_WIDTH'(i);
        end
    end

    always_ff @(posedge i_clk) begin
        // 1: speed -> highest legal type (comparator chain only)
        gp1 <= '{speed: i_speed, max_type: max_type_c, rnd_type: rnd_type_c, rnd_gap: rnd_gap_c, default: '0};

        // 2: uniform over [0, max_type]  ==  (rnd * (max+1)) >> RND_WIDTH   (small multiplier alone)
        gp2          <= gp1;
        // (widened first: a cast operand is self-determined, a 16 bit product would lose its top bits)
        gp2.sel_type <= TYPE_IDX_WIDTH'(((RND_WIDTH+TYPE_IDX_WIDTH+1)'(gp1.rnd_type) * (RND_WIDTH+TYPE_IDX_WIDTH+1)'(gp1.max_type + 1'b1)) >> RND_WIDTH);

        // 3: table lookup feeding the width * speed multiplier
        gp3            <= gp2;
        gp3.w_x_speed  <= GAP_WIDTH'(obs_width(gp2.sel_type)) * GAP_WIDTH'(gp2.speed);
        gp3.min_gap_fx <= GAP_WIDTH'(obs_min_gap(gp2.sel_type)) <<< FRACTIONAL_PART_WIDTH;

        // 4: minimum gap
        gp4         <= gp3;
        gp4.gap_min <= gp3.w_x_speed + gp3.min_gap_fx;

        // 5: the random part (second multiplier alone)
        gp5            <= gp4;
        gp5.gap_scaled <= (gp4.gap_min >> 1) * gp4.rnd_gap;

        // 6: final gap
        gp6         <= gp5;
        gp6.new_gap <= gp5.gap_min + GAP_WIDTH'(gp5.gap_scaled >> RND_WIDTH);
    end

    // the values the write below uses, plus the probes of what they were computed from
    logic [TYPE_IDX_WIDTH-1: 0] sel_type;
    logic [GAP_WIDTH     -1: 0] new_gap;
    logic [GAP_WIDTH     -1: 0] gap_min;
    logic [TYPE_IDX_WIDTH-1: 0] max_type_idx;
    logic [RND_WIDTH     -1: 0] rnd_type_used;
    logic [RND_WIDTH     -1: 0] rnd_gap_used;

    assign sel_type      = gp6.sel_type;
    assign new_gap       = gp6.new_gap;
    assign gap_min       = gp6.gap_min;
    assign max_type_idx  = gp6.max_type;
    assign rnd_type_used = gp6.rnd_type;
    assign rnd_gap_used  = gp6.rnd_gap;

    // ----------------------------------------------------------------- //
    // State update
    // ----------------------------------------------------------------- //
    always_ff @(posedge i_clk) begin
        if (i_rst) begin
            obs_active <= '0;
            last_idx   <= '0;
            for (int i = 0; i < OBSTICLE_COUNT; i++) begin
                obs_x[i]    <= '0;
                obs_type[i] <= '0;
                obs_gap[i]  <= '0;
            end
        end
        else if (i_tick) begin
            for (int i = 0; i < OBSTICLE_COUNT; i++) begin
                if (spawn_now && (SLOT_IDX_WIDTH'(i) == free_idx)) begin
                    obs_x[i]      <= SCREEN_FX;       // enters at the right edge
                    obs_type[i]   <= sel_type;
                    obs_gap[i]    <= new_gap;
                    obs_active[i] <= 1'b1;
                end
                else begin
                    obs_x[i]      <= nx_x[i];
                    obs_active[i] <= nx_active[i];
                end
            end

            if (spawn_now)
                last_idx <= free_idx;
        end
    end


    // ----------------------------------------------------------------- //
    // Output setup
    // ----------------------------------------------------------------- //

    assign o_obsticles_valid = obs_active;

    genvar g;
    generate
        for (g = 0; g < OBSTICLE_COUNT; g++) begin : gen_out
            logic signed [X_WIDTH: 0] x_lo;
            logic signed [X_WIDTH: 0] x_hi;
            logic [COORD_WIDTH-1: 0]  x_lo_s;
            logic [COORD_WIDTH-1: 0]  x_hi_s;
            logic [COORD_WIDTH-1: 0]  y_lo_s;
            logic [COORD_WIDTH-1: 0]  y_hi_s;

            assign x_lo = (X_WIDTH+1)'(obs_x[g]);
            assign x_hi = x_lo + (X_WIDTH+1)'(width_fx(obs_type[g]));

            // rect_t is unsigned: clamp the left edge at 0 (an obstacle that far
            // left is already behind the dino, so the AABB result is unaffected)
            // and saturate the right edge, which overflows COORD_WIDTH while the
            // obstacle still waits off-screen on the right.
            assign x_lo_s = (x_lo < 0)           ? '0
                          : (x_lo > COORD_MAX_S) ? COORD_MAX
                          : COORD_WIDTH'(x_lo);
            assign x_hi_s = (x_hi < 0)           ? '0
                          : (x_hi > COORD_MAX_S) ? COORD_MAX
                          : COORD_WIDTH'(x_hi);

            assign y_lo_s = COORD_WIDTH'(obs_y(obs_type[g])) <<< FRACTIONAL_PART_WIDTH;
            assign y_hi_s = COORD_WIDTH'(obs_y(obs_type[g]) + obs_height(obs_type[g])) <<< FRACTIONAL_PART_WIDTH;

            assign o_obsticles[g] = {x_lo_s, x_hi_s, y_lo_s, y_hi_s};

            assign o_renderers[g] = obs_active[g] ? {obs_texture(obs_type[g]), x_lo_s, y_lo_s}
                                                  : {TEX_NONE, {(2*COORD_WIDTH){1'b0}}};
        end
    endgenerate

endmodule
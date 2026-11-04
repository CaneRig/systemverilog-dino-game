// =============================================================================
//  Single package holding everything that used to live in dino_types.sv,
//  dino_config.sv and dino_constants.sv. Those three files are now obsolete
//  and must be removed from the source list.
//
//  Declaration order matters inside a package: a name must be declared before
//  it is used, so the sections below run types -> config -> derived -> constants.
// =============================================================================
package dino_pkg;

    // -------------------------------------------------------------------------
    // Basic types
    // -------------------------------------------------------------------------
    typedef enum logic[1: 0] {
        GAME_IDLE, GAME_RUNNING, GAME_GAMEOVER, GAME_PAUSED
    } game_state_t;

    typedef enum logic {
        DAYTIME_NIGHT, DAYTIME_DAY
    } daytime_t;

    typedef struct packed {
        int x;
        int y;
    } resolution_t;

    typedef struct packed {
        int initial_jump_velocity;
        int initial_speed;
        int acceleration;
        int max_speed;
    } config_t;

    // -------------------------------------------------------------------------
    // Configuration
    // -------------------------------------------------------------------------
    // Clock settings
    localparam CLOCK_HS = 25_175*10**3;
    localparam TARGET_GAMETICK_HZ = 60;

    // FXP Settings
    localparam FRACTIONAL_PART_WIDTH = 6;
    localparam MANTISSA = 1<<FRACTIONAL_PART_WIDTH;

    localparam COLOR_DEPTH = 2;
    localparam TEXTURE_WIDTH = 5;

    // Coordinates are represented using fixed-point number,
    // where fractional size is `FRACTIONAL_PART_WIDTH`
    localparam SPEED_WIDTH       = 6  + FRACTIONAL_PART_WIDTH;
    localparam COORD_WIDTH       = 10 + FRACTIONAL_PART_WIDTH;

    localparam RENDER_WIDTH      = TEXTURE_WIDTH + 2*COORD_WIDTH;
    localparam OBSTICLE_COUNT    = 5;
    localparam COLLIDEDED_COUNT  = OBSTICLE_COUNT;
    localparam DECOR_COUNT       = 5;
    localparam COLLIDER_WIDTH    = COORD_WIDTH*4;

    localparam SCORE_WIDTH          = $clog2(10000);
    localparam TICKS_PER_SCORE      = 23;

    // Smooth day/night blend level: 0 = full day, max = full night.
    localparam NIGHT_LEVEL_WIDTH = 8;

    // -------------------------------------------------------------------------
    // Derived types (depend on the widths above)
    // -------------------------------------------------------------------------
    typedef struct packed {
        logic[COORD_WIDTH-1: 0] min_x;
        logic[COORD_WIDTH-1: 0] max_x;
        logic[COORD_WIDTH-1: 0] min_y;
        logic[COORD_WIDTH-1: 0] max_y;
    } rect_t;

    typedef enum logic[TEXTURE_WIDTH-1: 0] {
        TEX_DINO_IDLE1, TEX_DINO_RUN, TEX_DINO_IDLE, TEX_DINO_DUCK,
        TEX_CACTUS_LARGE_1, TEX_CACTUS_LARGE_2, TEX_CACTUS_LARGE_3,
        TEX_CACTUS_SMALL_1, TEX_CACTUS_SMALL_2,
        TEX_PTERODACTYL
    } texture_t;

    // Total width is RENDER_WIDTH = TEXTURE_WIDTH + 2*COORD_WIDTH
    typedef struct packed {
        logic[TEXTURE_WIDTH-1: 0] texture;
        logic[COORD_WIDTH-1: 0]   x;
        logic[COORD_WIDTH-1: 0]   y;
    } renderer_t;

    typedef struct packed {
        logic[COORD_WIDTH-1: 0] width;
        logic[COORD_WIDTH-1: 0] height;
    } dimention_t;

    // -------------------------------------------------------------------------
    // Audio
    // -------------------------------------------------------------------------
    localparam AU_SAMPLE_FRACT_WIDTH    = 4;
    localparam AU_SAMPLE_WIDTH          = AU_SAMPLE_FRACT_WIDTH + 3;
    localparam AU_SAMPLE_RATE           = 39062;


    // -------------------------------------------------------------------------
    // Game constants
    // -------------------------------------------------------------------------

    // Artificial borders on X axis outside of nothing is rendered.
    //It has done for simplified renderer: no render region clipping
    localparam logic[COORD_WIDTH-1: 0] NO_RENDER_X_BORDERS          = 120;  
    localparam logic[COORD_WIDTH-1: 0] NO_RENDER_X_BORDERS_COORD    = NO_RENDER_X_BORDERS * MANTISSA;  

    localparam logic[COORD_WIDTH-1: 0] DINO_X_POS = 10 + NO_RENDER_X_BORDERS_COORD;

    // Speed related constants
    localparam logic[SPEED_WIDTH-1: 0] SPEED_DROP_COEFFICIENT = 3 * MANTISSA;
    localparam logic[SPEED_WIDTH-1: 0] INITIAL_SPEED = MANTISSA * 3;
    localparam logic[SPEED_WIDTH-1: 0] ACCELERATION = MANTISSA / 16; // 1/8
    localparam                         TICKS_PER_ACCELERATION = 120;
    localparam logic[SPEED_WIDTH-1: 0] MAX_SPEED = MANTISSA * 10;

    // Jump related constants
    localparam logic[COORD_WIDTH-1: 0] INTIAL_JUMP_VELOCITY = 11 * MANTISSA;
    localparam logic signed[COORD_WIDTH-1: 0] DROP_VELOCITY = MANTISSA * 9 / 3; // 8/3
    localparam logic signed[COORD_WIDTH-1: 0] GRAVITY = -((COORD_WIDTH)'(MANTISSA * 6 / 10)); // 0.6
    localparam logic[COORD_WIDTH-1: 0] MIN_JUMP_HEIGHT = MANTISSA * 40 /3; // 50/3
    localparam logic[COORD_WIDTH-1: 0] MAX_JUMP_HEIGHT = MANTISSA * 264 / 3; // 224/3

    // Dino dimentions
    localparam dimention_t DIM_DINO_STANDING = '{width: 50 * MANTISSA, height: 44 * MANTISSA};
    localparam dimention_t DIM_DINO_DUCK     = '{width: 50 * MANTISSA, height: 24 * MANTISSA};

    /// Screen settings
    localparam SCREEN_WIDTH_PURE  =  512;
    localparam SCREEN_WIDTH       =  SCREEN_WIDTH_PURE + NO_RENDER_X_BORDERS;
    localparam SCREEN_HEIGH       =  256;

    localparam SCREEN_COORD_WIDTH = $clog2(SCREEN_WIDTH) + 1; // +1 for safity reasons

    typedef enum logic[1: 0] { 
        SCREEN_COLOR_NONE,
        SCREEN_COLOR_SKY,
        SCREEN_COLOR_FG,
        SCREEN_COLOR_STAR
    } screen_color;

    // -------------------------------------------------------------------------
    // Debug
    // -------------------------------------------------------------------------
    localparam logic DEBUG_IMMORTAL = 0;

endpackage
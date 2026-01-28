package dino_config;

    // Clock settings
    localparam CLOCK_HS = 10*10**6;
    localparam TARGET_GAMETICK_HZ = 60;

    // FXP Settings
    localparam FRACTIONAL_PART_WIDTH = 3;
    localparam MANTISSA = 1<<FRACTIONAL_PART_WIDTH;

    localparam COLOR_DEPTH = 2;
    localparam TEXTURE_WIDTH = 5;    
    
    // Coordinates are represented using fixed-point number, 
    // where fractional size is `FRACTIONAL_PART_WIDTH`
    localparam SPEED_WIDTH       = 4 + FRACTIONAL_PART_WIDTH;          
    localparam COORD_WIDTH       = 5 + FRACTIONAL_PART_WIDTH;    

    localparam RENDER_WIDTH      = TEXTURE_WIDTH + 2*COORD_WIDTH;          
    localparam OBSTICLE_COUNT    = 5;              
    localparam COLLIDEDED_COUNT  = OBSTICLE_COUNT;              
    localparam DECOR_COUNT       = 5;          
    localparam COLLIDER_WIDTH    = COORD_WIDTH*4 + 1;   
    localparam resolution_t ANCHOR   = '{x: 1, y: 1};
    localparam resolution_t HIANCHOR = '{x: 1, y: 2};

    typedef struct packed {
        logic[COORD_WIDTH-1: 0] min_x;
        logic[COORD_WIDTH-1: 0] max_x;
        logic[COORD_WIDTH-1: 0] min_y;
        logic[COORD_WIDTH-1: 0] max_y;
    } rect_t;

    typedef enum logic[TEXTURE_WIDTH-1: 0] { 
        TEX_DINO_IDLE, TEX_DINO_RUN, TEX_DINO_IDLE, TEX_DINO_DUCK, 
        TEX_CACTUS_LARGE_1, TEX_CACTUS_LARGE_2, TEX_CACTUS_LARGE_3, 
        TEX_CACTUS_SMALL_1, TEX_CACTUS_SMALL_2, 
        TEX_PTERODACTYL
    } texture_t;

    typedef struct packed {
        logic[RENDER_WIDTH-1: 0] texture;
        logic[COORD_WIDTH-1: 0] x;
        logic[COORD_WIDTH-1: 0] y;
    } renderer_t;
    
endpackage
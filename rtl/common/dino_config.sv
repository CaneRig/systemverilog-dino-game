package dino_config;

    localparam COLOR_DEPTH = 2;
    localparam RENDER_WIDTH      = 5;          
    localparam OBSTICLE_COUNT    = 5;              
    localparam COLLIDEDED_COUNT  = OBSTICLE_COUNT;              
    localparam COORD_WIDTH       = 5;          
    localparam DECOR_COUNT       = 5;          
    localparam SPEED_WIDTH       = 1;          
    localparam COLLIDER_WIDTH    = COORD_WIDTH*4;   
    localparam resolution_t ANCHOR   = '{x: 1, y: 1};
    localparam resolution_t HIANCHOR = '{x: 1, y: 2};

    typedef struct packed {
        logic[COORD_WIDTH-1: 0] min_x;
        logic[COORD_WIDTH-1: 0] max_x;
        logic[COORD_WIDTH-1: 0] min_y;
        logic[COORD_WIDTH-1: 0] max_y;
    } collider_t;
    
endpackage
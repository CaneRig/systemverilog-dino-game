package dino_constants
    import dino_config::*;
    localparam logic[COORD_WIDTH-1: 0] DINO_X_POS = 10;

    // Speed related constants
    localparam logic[SPEED_WIDTH-1: 0] SPEED_DROP_COEFFICIENT = 3 * MANTISSA;
    localparam logic[SPEED_WIDTH-1: 0] INITIAL_SPEED = 5 * MANTISSA; 
    localparam logic[SPEED_WIDTH-1: 0] ACCELERATION = MANTISSA / 8; // 1/8
    localparam logic[SPEED_WIDTH-1: 0] MAX_SPEED = MANTISSA * 13; // 1/8
    
    // Jump related constants
    localparam logic[COORD_WIDTH-1: 0] INTIAL_JUMP_VELOCITY = 8 * MANTISSA;
    localparam logic[COORD_WIDTH-1: 0] DROP_VELOCITY = MANTISSA * 8 / 3; // 8/3
    localparam logic[COORD_WIDTH-1: 0] GRAVITY = MANTISSA * 6 / 10; // 0.6
    localparam logic[COORD_WIDTH-1: 0] MIN_JUMP_HEIGHT = MANTISSA * 80 /3; // 80/3
    localparam logic[COORD_WIDTH-1: 0] MAX_JUMP_HEIGHT = MANTISSA * 224 / 3; // 224/3


    typedef struct packed {
        logic[COORD_WIDTH-1: 0] width;
        logic[COORD_WIDTH-1: 0] height;
    } dimention_t;

    localparam dimention_t DINO_STANDING = '{width: 20, height: 21};
    localparam dimention_t DINO_DUCK     = '{width: 20, height: 10};
endpackage
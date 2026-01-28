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
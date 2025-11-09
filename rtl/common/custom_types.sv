typedef enum logic[1: 0] { 
    GAME_RUNNING, GAME_GAMEOVER, GAME_IDLE 
} e_game_state;


typedef enum logic { 
    DAYTIME_NIGHT, DAYTIME_DAY
} e_daytime;

typedef struct packed {
    int x;
    int y;
} resolution_t;

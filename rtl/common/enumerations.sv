typedef enum logic { 
    GAME_RUNNING, GAME_GAMEOVER 
} e_game_state;


typedef enum logic { 
    DAYTIME_NIGHT, DAYTIME_DAY
} e_daytime;

typedef struct packed {
    int x;
    int y;
} resolution_t;
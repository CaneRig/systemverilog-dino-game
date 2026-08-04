import random as rnd
from dataclasses import dataclass

TARGET_FPS = 60
WIDTH, HEIGHT = 320, 240

SCALE_FACTOR = 80 / 150

DELTA_TIME = 1/60
SPEED_DROP_COEFFICIENT = 3
INITIAL_JUMP_VELOCITY = 8
INITIAL_SPEED = 5
MAX_SPEED = 13
ACCELERATION = 1/64
GRAVITY = -0.6 
MIN_JUMP_HEIGHT = 50 * SCALE_FACTOR
MAX_JUMP_HEIGHT = 140 * SCALE_FACTOR
DROP_VELOCITY = 5 * SCALE_FACTOR

DRAW_DINO_RESOLUTION = (20, 21)
DRAW_DINO_RESOLUTION_DUCK = (20, 10)

DRAW_REGION_HEIGHT = 80
DRAW_REGION_BEGIN  = 80

MAX_OBSTICLE_COUNT = 1

MAX_GAP_COEFFICIENT = 1.5
MAX_OBSTACLE_LENGTH = 3

DINO_X = 10

WHITE_COLOR = (255, 255, 255)
BLACK_COLOR = (0, 0, 0)
ENTITY_COLOR = (100, 100, 100)

add = lambda x, y: (*[i+j for i, j in zip(x, y)],) 

ENTITY_COLOR_S = [add(ENTITY_COLOR, i) for i in [(0, 0, 0), (100, 0, 0), (0, 100, 0), (0, 0, 100), (100, 100, 0)]]


@dataclass 
class CollisionBox:
    x: int
    y: int
    width: int
    height: int

@dataclass
class ObstacleType:
    name: str
    width: int
    height: int
    y: int
    multiple_speed: int
    min_gap: int
    min_speed: float
    size: int
    sprite_id: int
    collision_boxes: list[CollisionBox]

RENDERERS = {
    0: ([(0, 0, 46, 40)], 'PTERODACTYL'),
    1: ([(0, 0, 17, 35)], 'CACTUS_SMALL'),
    101: ([(0, 0, 17, 35)], 'CACTUS_LARGE'),
}

for i in range(2, 1+MAX_OBSTACLE_LENGTH):
    for id in [0, 100]:
        rects, name = RENDERERS[id+1]
        for k in range(1, i):
            rects.append((rects[0][2]*k, *rects[0][1:]))
        RENDERERS[id+i] = (rects, name + '#' + str(id))

print(RENDERERS)

OBSTACLES: list[ObstacleType] = []

for i in range(1, 1+MAX_OBSTACLE_LENGTH):
    
    small_cacti =  ObstacleType(
            name            = 'CACTUS_SMALL',
            width           = 17 * i,
            height          = 35,
            y               = 0,
            multiple_speed  = 4,
            min_gap         = 120,
            min_speed       = 0,
            size            = 0,
            sprite_id       = i,
            collision_boxes = [
                    CollisionBox(0, 7, 5, 27),
                    CollisionBox(4, 0, 6, 34),
                    CollisionBox(10, 4, 7, 14)
                ]
        )
    OBSTACLES.append(small_cacti)
    
    large_cacti = ObstacleType(
            name            = 'CACTUS_LARGE',
            width           = 25 * i,
            height          = 40,
            y               = 0,
            multiple_speed  = 7,
            min_gap         = 120,
            min_speed       = 0,
            size            = i,
            sprite_id       = 100 + i,
            collision_boxes = [
                    CollisionBox(0, 12, 7, 38),
                    CollisionBox(8, 0, 7, 49),
                    CollisionBox(13, 10, 10, 38)
                ]
        ) 
    OBSTACLES.append(large_cacti)
    

# Generation of Pterodactyls
for i, Y in enumerate([40, 20, 10]):
    obs = ObstacleType(
            name            = f'PTERODACTYL#{i}',
            width           = 46,
            height          = 40,
            y               = Y,
            multiple_speed  = 99,
            min_gap         = 150,
            min_speed       = 8.5,
            size            = 1,
            sprite_id       = 0,
            collision_boxes = [
                CollisionBox(15, 15, 16, 5),
                CollisionBox(18, 21, 24, 6),
                CollisionBox(2, 14, 4, 3),
                CollisionBox(6, 10, 4, 7),
                CollisionBox(10, 8, 6, 9)
            ]
    )
    OBSTACLES.append(obs)

OBSTACLES.sort(key=lambda x: x.min_speed)


def get_rand(min: int, max: int) -> int:
    return rnd.randint(int(min), int(max))



def get_max_obs_by_speed(speed: int) -> int:
    return len(OBSTACLES)-1
    i = 1
    while i < len(OBSTACLES) and OBSTACLES[i].min_speed <= speed:
        i+=1
    return i


class DinoController:
    state: str = 'R' # RSDJ
    y: float = 0
    v: float = 0
    key_jump: bool = False
    key_duck: bool = False
    speed: float = INITIAL_SPEED
    reached_min_height: bool = False
    ducking: bool = False

    def update(self, new_jump: bool, new_duck: bool) -> None:
        # input update
        key_jump_down = not self.key_jump and new_jump
        key_jump_up   = self.key_jump and not new_jump
        key_jump      = self.key_jump
        self.key_jump = new_jump

        key_duck_down = not self.key_duck and new_duck
        key_duck_up   = self.key_duck and not new_duck
        key_duck      = self.key_duck
        self.key_duck = new_duck

        # Speed update
        self.speed = min(self.speed + ACCELERATION, MAX_SPEED)

        # Dino FSM
        state_next = self.state
        match(self.state):
            case 'R':
                if key_jump:
                    self.v = INITIAL_JUMP_VELOCITY - self.speed / 10
                    state_next = 'J'
                if key_duck:
                    state_next = 'D'
            case 'J':
                self.y = self.y + self.v
                self.v = self.v + GRAVITY 

                if self.y >= MIN_JUMP_HEIGHT:
                    self.reached_min_height = True
                
                # if key_jump_up or self.y >= MAX_JUMP_HEIGHT:
                if not key_jump or self.y >= MAX_JUMP_HEIGHT:
                    self.end_jump()

                if key_duck:
                    state_next = 'S'
                    self.v = 0

                if self.y <= 0:
                    state_next = self.resetx()
            case 'S':
                self.y = self.y + self.v * SPEED_DROP_COEFFICIENT
                self.v = self.v + GRAVITY

                self.reached_min_height = True

                # self.end_jump() # Maybe unused

                if self.y <= 0:
                    state_next = self.resetx()
            case 'D':
                self.ducking = key_duck
                if not key_duck:
                    self.ducking = False

                    state_next = 'R'

        self.state = state_next

    def resetx(self) -> str:
        self.y = 0
        self.v = 0
        self.reached_min_height = False
        return 'D' if self.key_duck else 'R'

    def end_jump(self) -> None:
        if self.reached_min_height and self.v > DROP_VELOCITY:
            self.v = DROP_VELOCITY

class GameStateController:
    state: str = 'B' # BPRG

    o_play_game: bool = False

    def update(self, key_jump, key_duck, key_pause):
        next_state = self.state
        any_key = key_duck or key_jump

        match(self.state):
            case 'B':
                self.o_play_game = False
                if any_key:
                    next_state = 'R'
            case 'P':
                self.o_play_game = False
                if any_key:
                    next_state = 'R'
            case 'R':
                if key_pause:
                    next_state = 'P'
                self.o_play_game = True
            case 'G':
                if any_key:
                    next_state = 'R'
                self.o_play_game = False

        self.state = next_state

@dataclass
class Obstacle:
    ob_id: int
    x: int
    width: int
    gap: int
    active: bool

class ObsticleGenerator:
    obstacles: list[Obstacle]

    def __init__(self) -> None:
        self.obstacles = []

    def update(self, speed, gap_mul: int):
        updated_obstacles = self.obstacles.copy()
        to_remove = 0
        for i, item in enumerate(self.obstacles):
            item.x -= speed 

            if item.x + item.width < 0:
                to_remove += 1
            updated_obstacles[i] = item
        self.obstacles = updated_obstacles[to_remove: ]

        # Костыль in order to dont get out-of-bound
        if len(self.obstacles):
            last_obstacle = self.obstacles[-1]
            last_obstacle_gap = last_obstacle.x + last_obstacle.width + last_obstacle.gap
        else:
            last_obstacle, last_obstacle_gap = 0, 0

        
        new_obs_id = get_rand(0, get_max_obs_by_speed(speed))
        add_new = (len(self.obstacles) == 0 or last_obstacle_gap <= WIDTH) #and OBSTACLES[new_obs_id].min_speed <= speed
        if add_new:
            new_width = OBSTACLES[new_obs_id].width

            new_min_gap = new_width * speed + OBSTACLES[new_obs_id].min_gap * gap_mul
            new_max_gap = new_min_gap * MAX_GAP_COEFFICIENT
            new_gap = get_rand(new_min_gap, new_max_gap)

            new_obs = Obstacle(ob_id=new_obs_id, x=WIDTH, width=new_width, gap=new_gap, active=False)
            self.obstacles.append(new_obs)
            print(f'Add new: {OBSTACLES[new_obs.ob_id].name}@{OBSTACLES[new_obs.ob_id].size}')

if __name__ == '__main__':
    import pygame as pg

    pg.init()
    pg.font.init()

    screen = pg.display.set_mode((WIDTH, HEIGHT))
    pg.display.set_caption("Chrome Dino - Pygame")
    clock = pg.time.Clock()

    obsticle_controller = ObsticleGenerator()
    dino = DinoController()
    g_controller = GameStateController()

    def update(key_jump, key_duck, key_pause) -> None:
        g_controller.update(key_jump, key_duck, key_pause)
        if g_controller.o_play_game:
            obsticle_controller.update(dino.speed, 1)
            dino.update(key_jump, key_duck)

    def draw_text(text: str, position: tuple[int, int], size: int):
        font = pg.font.SysFont(None, size)
        surface = font.render(text, False, (0,0,0))
        screen.blit(surface, position)

    def draw():
        # Draw playing area
        pg.draw.rect(screen, WHITE_COLOR, pg.Rect(0, HEIGHT - DRAW_REGION_BEGIN - DRAW_REGION_HEIGHT, WIDTH, DRAW_REGION_HEIGHT))

        # Draw obstacles
        # print('\n'*10)
        for i in obsticle_controller.obstacles:
            spr_id = OBSTACLES[i.ob_id].sprite_id
            o_y = OBSTACLES[i.ob_id].y
            o_x = i.x
            for _cnt, r in enumerate(RENDERERS[spr_id][0]):
                dx, dy, w, h = r
                y = dy+o_y
                x = dx+o_x
                obs_dimention = (w, h)
                obs_position = (x, DRAW_REGION_BEGIN + DRAW_REGION_HEIGHT - y - obs_dimention[1])

                pg.draw.rect(screen, ENTITY_COLOR_S[_cnt], pg.Rect(*obs_position, *obs_dimention))
                # print(f'Drawing rect: {i}')

        # Draw the player
        dino_resolution = DRAW_DINO_RESOLUTION_DUCK if dino.ducking else DRAW_DINO_RESOLUTION 
        dino_x, dino_y = DINO_X, DRAW_REGION_BEGIN + DRAW_REGION_HEIGHT - dino.y - dino_resolution[1]

        pg.draw.rect(screen, ENTITY_COLOR, pg.Rect(dino_x, dino_y, *dino_resolution))

        if g_controller.state == 'P':
            draw_text("PAUSED", (WIDTH//2 - WIDTH // 5, HEIGHT//2 - HEIGHT//8), HEIGHT//5)
        if g_controller.state == 'G':
            draw_text("GAME OVER", (WIDTH//2 - WIDTH // 5, HEIGHT//2 - HEIGHT//8), HEIGHT//5)

    def game_loop():
        frame_id = 0
        running = True

        key_jump, key_duck, key_pause = False, False, False

        while running:
            for event in pg.event.get():
                if event.type == pg.QUIT:
                    running = False
                    break
                # Handle input
                if event.type in [pg.KEYDOWN, pg.KEYUP]:
                    value = event.type == pg.KEYDOWN 
                    match(event.key):
                        case pg.K_UP:
                            key_jump = value
                        case pg.K_DOWN:
                            key_duck = value
                        case pg.K_ESCAPE:
                            key_pause = value
            
            # Clear screeen
            screen.fill(BLACK_COLOR)
            # screen.fill(WHITE_COLOR)

            # Update logic
            update(key_jump, key_duck, key_pause)

            # Draw region
            draw()

            # Pygame calls
            frame_id += 1
            pg.display.set_caption(f"Chrome Dino: {frame_id}")
            pg.display.flip()
            clock.tick(TARGET_FPS)
        pg.quit()

    game_loop()
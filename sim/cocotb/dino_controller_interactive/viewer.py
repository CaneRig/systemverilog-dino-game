#!/usr/bin/env python3
"""Standalone pygame window for the dino_controller interactive testbench.

Runs as a child process of the cocotb testbench, because a GUI window has to be
owned by a process with a real main thread - the simulator process is not one.

Protocol, one JSON object per line, strictly alternating:

    stdin   <- {"cfg": ...}                     once, at startup
    stdout  -> {"jump":b,"duck":b,"reset":b,"quit":b}   keys for the next tick
    stdin   <- {"y":f,"speed":f,"state":i,"ducking":b}  result of that tick
    ... repeat ...

The viewer paces the loop with clock.tick(fps), so the simulation advances at
exactly one game tick per drawn frame.

Run it on its own to check pygame/display without any simulator:

    python viewer.py --selftest
"""

import json
import os
import sys

# stdout is the protocol pipe and nothing else may touch it. pygame prints a
# greeting on import, and SDL/driver code can print too, so grab the real
# stdout now and point sys.stdout at stderr before importing anything.
_PIPE = sys.stdout
sys.stdout = sys.stderr
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

STATES = 'DINO_RUN, DINO_JUMP, DINO_DUCK, DINO_DROP'.split(', ')

def log(msg):
    print(f"[viewer] {msg}", file=sys.stderr, flush=True)


def send(obj):
    """Write one protocol line to the real stdout."""
    _PIPE.write(json.dumps(obj) + "\n")
    _PIPE.flush()


def main():
    selftest = "--selftest" in sys.argv

    import pygame as pg

    if selftest:
        cfg = {
            "scale": 3, "view_w": 320, "view_h": 240, "ground_y": 160,
            "field_h": 80, "fps": 60, "dino_x": 10, "dino_w": 20,
            "h_stand": 21, "h_duck": 10, "min_jump": 26.7, "max_jump": 74.7,
            "max_speed": 13.0,
        }
    else:
        line = sys.stdin.readline()
        if not line:
            log("no configuration received on stdin")
            return 2
        cfg = json.loads(line)["cfg"]

    scale = cfg["scale"]
    view_w, view_h = cfg["view_w"], cfg["view_h"]
    ground_y, field_h = cfg["ground_y"], cfg["field_h"]
    fps = cfg["fps"]

    col_bg, col_field = (0, 0, 0), (255, 255, 255)
    col_dino, col_text, col_guide, col_warning = (100, 100, 100), (235, 235, 235), (90, 90, 90), (255, 100, 50)
    state_names = {0: "RUN", 1: "JUMP", 2: "DUCK", 3: "DROP"}

    pg.init()
    pg.font.init()
    screen = pg.display.set_mode((view_w * scale, view_h * scale))
    driver = pg.display.get_driver()
    log(f"SDL video driver: {driver}, window {view_w * scale}x{view_h * scale}")
    if driver == "dummy":
        log("the 'dummy' driver draws to nowhere - no desktop session available")
        return 3
    pg.display.set_caption("dino_controller - interactive")

    clock = pg.time.Clock()
    font = pg.font.SysFont(None, 14 * scale)
    small = pg.font.SysFont(None, 11 * scale)

    def rect(color, x, y, w, h):
        pg.draw.rect(screen, color,
                     pg.Rect(round(x * scale), round(y * scale),
                             max(1, round(w * scale)), max(1, round(h * scale))))

    def text_right(f, s, top):
        img = f.render(s, True, col_text)
        screen.blit(img, (view_w * scale - img.get_width() - 6 * scale, top))
        return img.get_height()

    y = speed = 0.0
    state, ducking = 0, False
    demo_v = 0.0
    running = True

    while running:
        want_reset = False
        for event in pg.event.get():
            if event.type == pg.QUIT:
                running = False
            elif event.type == pg.KEYDOWN:
                if event.key == pg.K_ESCAPE:
                    running = False
                elif event.key == pg.K_r:
                    want_reset = True

        pressed = pg.key.get_pressed()
        jump = pressed[pg.K_UP] or pressed[pg.K_SPACE]
        duck = pressed[pg.K_DOWN]

        if selftest:
            # Crude bounce so the window visibly reacts without a simulator.
            if y <= 0 and jump:
                demo_v = 8.0
            y = max(0.0, y + demo_v)
            demo_v = demo_v - 0.6 if y > 0 else 0.0
            v = demo_v
            state = 1 if y > 0 else (2 if duck else 0)
            ducking = duck and y <= 0

            rmh = 0
        else:
            send({"jump": jump, "duck": duck, "reset": want_reset,
                  "quit": not running})
            if not running:
                break
            line = sys.stdin.readline()
            if not line:               # simulator went away
                log("simulator closed the pipe")
                break
            st = json.loads(line)
            y, v, speed = st["y"], st["v"], st["speed"]
            state, ducking = st["state"], st["ducking"]
            v = float(v)
            rmh = st['debug'] & 1

        str_state = STATES[state]

        screen.fill(col_bg)
        rect(col_field, 0, ground_y - field_h, view_w, field_h)
        for height in (cfg["min_jump"], cfg["max_jump"]):
            rect(col_guide, 0, ground_y - height, view_w, 1 / scale)

        h = cfg["h_duck"] if ducking else cfg["h_stand"]
        rect(col_dino, cfg["dino_x"], ground_y - y - h, cfg["dino_w"], h)

        top = 4 * scale
        top += text_right(font, f"FPS {clock.get_fps():5.1f}", top)
        text_right(small, f"REF {fps}", top)

        info = [f"{state_names.get(state, '?')}  y={y:7.2f}  "
                f"vel={v: 5.2f}  "
                f"speed={speed:5.2f}/{cfg['max_speed']:.2f} ",
                f"state={str_state}  "
                f"rmh={rmh} "
                f"jump={int(jump)} duck={int(duck)}"]

        for i, text in enumerate(info):
            screen.blit(small.render(text, True, col_text), (4 * scale, 4 * (i * scale + 1) * scale))
        if selftest:
            screen.blit(small.render('--SELFTEST--', True, col_warning), (view_w // 2, 4 * (len(info) * scale + 1) * scale))

        pg.display.flip()
        clock.tick(fps)

    pg.quit()
    log("window closed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
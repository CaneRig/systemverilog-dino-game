#!/usr/bin/env python3
"""Pygame texture viewer. Runs as a child process of the cocotb testbench,
talking over stdin/stdout with one JSON object per line (see testbench.py's
GuiLink):

  in  : {"type":"modules","mods":[...]}
        {"type":"image","idx":i,"name":s,"frame":f,"margin":m,
         "pan_u":u,"pan_v":v,"pixels":[[code]]}
  out : {"cmd":"open","idx":i,"frame":f,"pan_u":u,"pan_v":v}
        {"cmd":"quit"}

Toggles:
    up/down   pick a texture in the list
    enter     open the selected texture
    p         show/hide texture parts (the tex_*_parts/ leaf modules that get
              combined into one sprite) -- off by default, so the list starts
              showing every discovered module, composites and parts alike
    v         cycle view: combined / color / transparency
    [ / ]     pan the sample window by a large step, to eyeball deep
              out-of-bounds coordinates
    0         reset the pan back to (0, 0)
    escape    back to the list
    q         quit
"""



import json
import os
import sys

# pygame (and any stray print()) writes to stdout on import, which would
# corrupt the JSON-line protocol. Take a private duplicate of fd 1 for the
# protocol before importing pygame, then point fd 1 at stderr.
_PROTOCOL = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)
sys.stdout = sys.stderr

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

TRANSPARENT = 0
VIEWS = ("combined", "color", "transparency")
PAN_STEP = 200

BG = (24, 24, 28)
# code 0 = transparent, 1 = SCREEN_COLOR_SKY, 2 = SCREEN_COLOR_FG (dino_pkg)
COLOR_OF = {TRANSPARENT: (24, 24, 28), 1: (150, 150, 160), 2: (135, 206, 235),
            3: (240, 120, 60), 4: (255, 230, 90)}


def send(obj: dict) -> None:
    _PROTOCOL.write(json.dumps(obj) + "\n")
    _PROTOCOL.flush()


def recv() -> dict | None:
    line = sys.stdin.readline()
    return json.loads(line) if line else None


def pixel_color(c: int, view: str) -> tuple[int, int, int]:
    if view == "transparency":
        return (40, 40, 45) if c == TRANSPARENT else (230, 230, 230)
    if view == "color":
        return (30, 30, 35) if c == TRANSPARENT else COLOR_OF.get(c, (255, 0, 255))
    return COLOR_OF.get(c, (255, 0, 255))


def is_part(m: dict) -> bool:
    return "_parts/" in m["path"]


def draw_list(scr, font, visible: list[tuple[int, dict]], cur: int, hide_parts: bool) -> None:
    scr.fill(BG)
    scr.blit(font.render(
        f"textures  (up/down select, enter open, p parts: {'hidden' if hide_parts else 'shown'}, q quit)",
        True, (255, 255, 255)), (16, 12))
    for i, (_, m) in enumerate(visible):
        sel = i == cur
        col = (255, 200, 90) if sel else (190, 190, 190)
        nf = 1 << m["frame_bits"] if m["frame_bits"] else 1
        tag = " [part]" if is_part(m) else ""
        txt = f"{'>' if sel else ' '} {m['name']:<20} {m['width']}x{m['height']}  frames={nf}{tag}"
        scr.blit(font.render(txt, True, col), (16, 44 + i * 20))
    pygame.display.flip()


def draw_image(scr, font, img: dict, view: str) -> None:
    scr.fill(BG)
    px = img["pixels"]
    h, w = len(px), len(px[0])
    sw, sh = scr.get_size()
    scale = max(1, min((sw - 32) // w, (sh - 90) // h))
    ox, oy = (sw - w * scale) // 2, 70

    for y, row in enumerate(px):
        for x, c in enumerate(row):
            pygame.draw.rect(scr, pixel_color(c, view),
                             (ox + x * scale, oy + y * scale, scale, scale))

    # outline the sprite itself, inside the out-of-bounds margin
    m = img["margin"]
    if img["pan_u"] == 0 and img["pan_v"] == 0:
        pygame.draw.rect(scr, (90, 160, 255),
                         (ox + m * scale, oy + m * scale,
                          (w - 2 * m) * scale, (h - 2 * m) * scale), 1)

        # (0, 0) is the bottom-left corner, y grows upward
        bx, by = ox + m * scale, oy + (h - m) * scale
        pygame.draw.line(scr, (90, 160, 255), (bx, by), (bx, by - 3 * scale), 2)
        pygame.draw.line(scr, (90, 160, 255), (bx, by), (bx + 3 * scale, by), 2)
        scr.blit(font.render("(0,0)", True, (90, 160, 255)), (bx + 4, by + 4))
        scr.blit(font.render("y up", True, (90, 160, 255)), (bx - 44, by - 3 * scale - 18))

    scr.blit(font.render(
        f"{img['name']}   frame {img['frame']}   view: {view}   "
        f"pan: ({img['pan_u']}, {img['pan_v']})",
        True, (255, 255, 255)), (16, 14))
    scr.blit(font.render(
        "left/right frame   v view   [ ] pan far   0 reset pan   esc back   q quit",
        True, (140, 140, 150)), (16, 38))
    pygame.display.flip()


def main() -> None:
    first = recv()
    if not first or first.get("type") != "modules":
        return
    mods = first["mods"]

    pygame.init()
    scr = pygame.display.set_mode((820, 640))
    pygame.display.set_caption("tex viewer")
    font = pygame.font.SysFont("monospace", 15)
    clock = pygame.time.Clock()

    cur, view, img = 0, VIEWS[0], None
    pan_u = pan_v = 0
    hide_parts = True  # off by default: show every discovered module

    def visible_mods() -> list[tuple[int, dict]]:
        return [(i, m) for i, m in enumerate(mods) if not hide_parts or not is_part(m)]

    def request(idx: int, frame: int) -> dict | None:
        send({"cmd": "open", "idx": idx, "frame": frame, "pan_u": pan_u, "pan_v": pan_v})
        msg = recv()
        return msg if msg and msg.get("type") == "image" else None

    running = True
    while running:
        visible = visible_mods()
        cur = min(cur, max(0, len(visible) - 1))
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                k = ev.key
                if k == pygame.K_q:
                    running = False
                elif img is None:
                    if k == pygame.K_DOWN and visible:
                        cur = (cur + 1) % len(visible)
                    elif k == pygame.K_UP and visible:
                        cur = (cur - 1) % len(visible)
                    elif k == pygame.K_p:
                        hide_parts = not hide_parts
                        cur = 0
                    elif k in (pygame.K_RETURN, pygame.K_KP_ENTER) and visible:
                        pan_u = pan_v = 0
                        img = request(visible[cur][0], 0)
                else:
                    if k == pygame.K_ESCAPE:
                        img = None
                    elif k == pygame.K_v:
                        view = VIEWS[(VIEWS.index(view) + 1) % len(VIEWS)]
                    elif k in (pygame.K_LEFT, pygame.K_RIGHT):
                        m = mods[img["idx"]]
                        nf = 1 << m["frame_bits"] if m["frame_bits"] else 1
                        step = 1 if k == pygame.K_RIGHT else -1
                        img = request(img["idx"], (img["frame"] + step) % nf) or img
                    elif k in (pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET):
                        pan_u += PAN_STEP if k == pygame.K_RIGHTBRACKET else -PAN_STEP
                        img = request(img["idx"], img["frame"]) or img
                    elif k == pygame.K_0:
                        pan_u = pan_v = 0
                        img = request(img["idx"], img["frame"]) or img

        if img is None:
            draw_list(scr, font, visible, cur, hide_parts)
        else:
            draw_image(scr, font, img, view)
        clock.tick(30)

    send({"cmd": "quit"})
    pygame.quit()


if __name__ == "__main__":
    main()

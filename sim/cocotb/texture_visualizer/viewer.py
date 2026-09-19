#!/usr/bin/env python3
"""Pygame texture viewer. Runs as a child of the cocotb test and talks to it
over stdin/stdout with one JSON object per line.

  in  : {"type":"modules","mods":[...]}
        {"type":"image","idx":i,"name":s,"frame":f,"margin":m,"pixels":[[code]]}
  out : {"cmd":"open","idx":i,"frame":f}
        {"cmd":"quit"}

Keys: up/down pick a texture, enter opens it, left/right change frame,
      v cycles combined/color/transparency, escape goes back, q quits.
"""

from __future__ import annotations

import json
import sys

import pygame

TRANSPARENT, C_NONE, C_BG, C_FG = 0, 1, 2, 3
VIEWS = ("combined", "color", "transparency")

BG = (24, 24, 28)
FGCOL = {TRANSPARENT: (24, 24, 28), C_NONE: (70, 70, 80),
         C_BG: (215, 215, 215), C_FG: (240, 120, 60)}


def send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def recv() -> dict | None:
    line = sys.stdin.readline()
    return json.loads(line) if line else None


def pixel_color(c: int, view: str) -> tuple[int, int, int]:
    if view == "transparency":
        return (40, 40, 45) if c == TRANSPARENT else (230, 230, 230)
    if view == "color":
        return (30, 30, 35) if c in (TRANSPARENT, C_NONE) else FGCOL[c]
    return FGCOL[c]


def draw_list(scr, font, mods: list[dict], cur: int) -> None:
    scr.fill(BG)
    scr.blit(font.render("textures  (up/down, enter, q)", True, (255, 255, 255)), (16, 12))
    for i, m in enumerate(mods):
        sel = i == cur
        col = (255, 200, 90) if sel else (190, 190, 190)
        nf = 1 << m["frame_bits"] if m["frame_bits"] else 1
        txt = f"{'>' if sel else ' '} {m['name']:<16} {m['width']}x{m['height']}  frames={nf}"
        scr.blit(font.render(txt, True, col), (16, 44 + i * 22))
        scr.blit(font.render(m["path"], True, (110, 110, 120)), (40, 44 + len(mods) * 22 + 8 + i * 18))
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
    pygame.draw.rect(scr, (90, 160, 255),
                     (ox + m * scale, oy + m * scale,
                      (w - 2 * m) * scale, (h - 2 * m) * scale), 1)

    scr.blit(font.render(f"{img['name']}   frame {img['frame']}   view: {view}",
                         True, (255, 255, 255)), (16, 14))
    scr.blit(font.render("left/right frame   v view   esc back   q quit",
                         True, (140, 140, 150)), (16, 38))
    pygame.display.flip()


def main() -> None:
    first = recv()
    if not first or first.get("type") != "modules":
        return
    mods = first["mods"]

    pygame.init()
    scr = pygame.display.set_mode((760, 620))
    pygame.display.set_caption("tex viewer")
    font = pygame.font.SysFont("monospace", 15)
    clock = pygame.time.Clock()

    cur, view, img = 0, VIEWS[0], None

    def request(idx: int, frame: int) -> dict | None:
        send({"cmd": "open", "idx": idx, "frame": frame})
        msg = recv()
        return msg if msg and msg.get("type") == "image" else None

    running = True
    while running:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                k = ev.key
                if k == pygame.K_q:
                    running = False
                elif img is None:
                    if k == pygame.K_DOWN:
                        cur = (cur + 1) % len(mods)
                    elif k == pygame.K_UP:
                        cur = (cur - 1) % len(mods)
                    elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        img = request(cur, 0)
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

        if img is None:
            draw_list(scr, font, mods, cur)
        else:
            draw_image(scr, font, img, view)
        clock.tick(30)

    send({"cmd": "quit"})
    pygame.quit()


if __name__ == "__main__":
    main()
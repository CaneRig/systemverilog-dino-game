#!/usr/bin/env python3
"""Pygame viewer for the rd_* renderers. Runs as a child process of the cocotb
testbench, talking over stdin/stdout with one JSON object per line (see
testbench.py's GuiLink):

  in  : {"type":"modules","mods":[{name,vars,has_tick,has_night,crop}],
         "frame_clocks":n,"screen":[w,h]}
        a frame streams in as  {"type":"begin","x0","y0","w","h"}
        {"type":"rows","r0":first row from the top,"pixels":[[code]]} ... and
        {"type":"end","debug":[[label,value]],"night":level|null}
  out : {"cmd":"render","mod":i,"vars":{key:value},"crop":[x,y,w,h],
         "period":clocks,"paused":b,"reset":b}
        {"cmd":"quit"}

The screen origin (0, 0) is at the bottom-left and y grows upward, like the
game's coordinates, so the largest y is the top row of the picture.

Layout: renderer tabs on top, the picture left, the editable variables below
it, debug information on the right.

Toggles:
    1-6, Tab, PgUp/PgDn   pick a renderer
    up/down      pick a variable in the list under the picture
    left/right   change it (shift = x10, ctrl = x100); enums cycle
    enter, F5    render again
    space, p     pause / resume: while paused i_tick stays low and the picture is
                 only redrawn when you change something
    r            reset the whole design (all renderers), then render
    v            cycle view: combined / color / transparency
    n            night preview for renderers without a night level of their
                 own (rd_sky uses its real one): 0 / 50% / 100%
    f            flip the picture vertically (the sprites are generated with
                 row 0 = the PNG's top row, so in this y-up view they come out
                 upside down; flipping shows them as drawn)
    q, escape    quit

The crop rectangle (crop x / y / w / h, editable, defaults per renderer set in
rdlib.DEFAULT_CROP) is scanned inside the simulator, one pixel per clock, and
streamed to this window in bands from the top, so the picture appears while it
is being scanned. A renderer with a tick input is scanned continuously, and
every renderer's i_tick goes high for one clock every "clocks per tick" clocks,
starting with the first pixel (a frame-start pulse; the default is one per
frame), so the picture animates by itself. Renderers without a tick are
redrawn only when something changes.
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

VIEWS = ("combined", "color", "transparency")
NIGHT_PREVIEW = (0, 128, 255)
CODE_NAMES = {0: "transparent", 1: "opaque NONE", 2: "SKY", 3: "FG", 4: "STAR"}

W, H = 1220, 720
TAB_H = 30
IMG_X, IMG_Y, IMG_W, IMG_H = 10, 40, 800, 400
VARS_Y = IMG_Y + IMG_H + 28
PANEL_X = 830
LINE = 17

BG = (24, 24, 28)
PANEL = (34, 34, 40)
TEXT = (225, 225, 230)
DIM = (140, 140, 150)
ACCENT = (255, 200, 90)

# Game palette per code, for day and for full night (lerped by night level).
DAY = {0: (247, 247, 247), 1: (247, 247, 247), 2: (135, 206, 235), 3: (83, 83, 83), 4: (225, 225, 140)}
NIGHT = {0: (32, 33, 36), 1: (32, 33, 36), 2: (20, 24, 60), 3: (172, 172, 172), 4: (255, 255, 255)}
# Diagnostic palette: independent of the theme.
COLOR_VIEW = {0: (60, 60, 66), 1: (150, 150, 160), 2: (90, 170, 255), 3: (240, 120, 60), 4: (255, 230, 90)}


def send(obj: dict) -> None:
    _PROTOCOL.write(json.dumps(obj) + "\n")
    _PROTOCOL.flush()


def recv() -> dict | None:
    line = sys.stdin.readline()
    return json.loads(line) if line else None


def lerp(a, b, t: float):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def palette(view: str, night: int) -> dict:
    if view == "transparency":
        return {c: ((40, 40, 45) if c == 0 else (230, 230, 230)) for c in CODE_NAMES}
    if view == "color":
        return COLOR_VIEW
    t = night / 255
    return {c: lerp(DAY[c], NIGHT[c], t) for c in CODE_NAMES}


def paint_rows(surf: pygame.Surface, pixels: list, r0: int, pal: dict) -> None:
    for i, row in enumerate(pixels):
        y = r0 + i
        for x, c in enumerate(row):
            surf.set_at((x, y), pal.get(c, (255, 0, 255)))


def build_surface(frame: dict, view: str, night: int) -> pygame.Surface:
    surf = pygame.Surface((frame["w"], frame["h"]))
    paint_rows(surf, frame["pixels"], 0, palette(view, night))
    return surf


def var_text(v: dict, value) -> str:
    if v["kind"] == "enum":
        name = next((n for n, x in v["options"] if x == value), "?")
        return f"{name} ({value})"
    unit = f" {v['unit']}" if v.get("unit") else ""
    return f"{value}{unit}"


def change(v: dict, value, direction: int, mult: int):
    if v["kind"] == "enum":
        opts = [x for _, x in v["options"]]
        i = opts.index(value) if value in opts else 0
        return opts[(i + direction) % len(opts)]
    return max(v["min"], min(v["max"], value + direction * v["step"] * mult))


def main() -> None:
    first = recv()
    if not first or first.get("type") != "modules":
        return
    mods = first["mods"]
    frame_clocks = first.get("frame_clocks", 3000)
    scr_w, scr_h = first.get("screen", [632, 256])

    pygame.init()
    scr = pygame.display.set_mode((W, H))
    pygame.display.set_caption("rd viewer")
    font = pygame.font.SysFont("consolas,dejavusansmono,monospace", 14)
    big = pygame.font.SysFont("consolas,dejavusansmono,monospace", 16, bold=True)
    clock = pygame.time.Clock()

    # per renderer: its own variables, plus the common ones (crop, tick period)
    values = [{v["key"]: v["value"] for v in m["vars"]} for m in mods]
    # default clocks per tick = one frame of the initial crop (w * h clocks)
    common = [{"period": m["crop"][2] * m["crop"][3], "cx": m["crop"][0], "cy": m["crop"][1],
               "cw": m["crop"][2], "ch": m["crop"][3]} for m in mods]
    crop_vars = [
        {"key": "cx", "label": "crop x", "kind": "int", "min": 0, "max": scr_w - 1, "step": 1, "unit": "px"},
        {"key": "cy", "label": "crop y", "kind": "int", "min": 0, "max": scr_h - 1, "step": 1, "unit": "px"},
        {"key": "cw", "label": "crop w", "kind": "int", "min": 1, "max": scr_w, "step": 1, "unit": "px"},
        {"key": "ch", "label": "crop h", "kind": "int", "min": 1, "max": scr_h, "step": 1, "unit": "px"},
    ]
    period_var = {"key": "period", "label": "clocks per tick", "kind": "int", "min": 1, "max": 10_000_000,
                  "step": 10, "unit": "clocks (i_tick = 1 clock)"}

    cur_mod, cursor, scroll = 0, 0, 0
    view, night_i, flip, paused = VIEWS[0], 0, False, False
    frame, surf, surf_key = None, None, None
    status = "starting..."

    def var_list(i):
        # the tick period only means something to a renderer with an i_tick
        return mods[i]["vars"] + crop_vars + ([period_var] if mods[i]["has_tick"] else [])

    def current(i, v):
        return values[i][v["key"]] if v["key"] in values[i] else common[i][v["key"]]

    def set_value(i, v, value):
        (values[i] if v["key"] in values[i] else common[i])[v["key"]] = value

    def night_level() -> int:
        if frame and frame.get("night") is not None:
            return frame["night"]
        return NIGHT_PREVIEW[night_i]

    def text(s, x, y, color=TEXT, f=None):
        scr.blit((f or font).render(s, True, color), (x, y))

    def draw() -> None:
        nonlocal cursor, scroll, surf, surf_key
        vl = var_list(cur_mod)
        cursor = min(cursor, len(vl) - 1)
        scr.fill(BG)
        x = 10
        for i, m in enumerate(mods):
            label = f"{i + 1} {m['name']}"
            w = font.size(label)[0] + 18
            pygame.draw.rect(scr, (60, 60, 72) if i == cur_mod else PANEL, (x, 4, w, TAB_H - 6), border_radius=4)
            text(label, x + 9, 8, ACCENT if i == cur_mod else DIM)
            x += w + 6

        pygame.draw.rect(scr, PANEL, (IMG_X - 4, IMG_Y - 4, IMG_W + 8, IMG_H + 8))
        hover = None
        if frame:
            key = (view, night_level())
            if surf is None or surf_key != key:
                surf, surf_key = build_surface(frame, view, key[1]), key
            nx, ny = surf.get_size()
            cell = max(1, min(IMG_W // nx, IMG_H // ny))       # a small crop is scaled up
            img = pygame.transform.scale(surf, (nx * cell, ny * cell))
            if flip:
                img = pygame.transform.flip(img, False, True)
            ox, oy = IMG_X + (IMG_W - nx * cell) // 2, IMG_Y + (IMG_H - ny * cell) // 2
            scr.blit(img, (ox, oy))
            pygame.draw.rect(scr, (80, 80, 95), (ox, oy, nx * cell, ny * cell), 1)
            text(f"({frame['x0']},{frame['y0']}) bottom-left, y up", ox, oy + ny * cell + 4, DIM)
            mx, my = pygame.mouse.get_pos()
            if ox <= mx < ox + nx * cell and oy <= my < oy + ny * cell:
                c, r = (mx - ox) // cell, (my - oy) // cell
                if flip:
                    r = ny - 1 - r
                hover = (frame["x0"] + c, frame["y0"] + (ny - 1 - r), frame["pixels"][r][c])

        # ---- variables -------------------------------------------------- #
        text("variables  (up/down select, left/right change, shift x10, ctrl x100, alt x1000)",
             IMG_X, VARS_Y - 20, ACCENT, big)
        rows_visible = (H - VARS_Y - 8) // LINE
        if cursor < scroll:
            scroll = cursor
        if cursor >= scroll + rows_visible:
            scroll = cursor - rows_visible + 1
        for row in range(rows_visible):
            i = scroll + row
            if i >= len(vl):
                break
            v = vl[i]
            sel = i == cursor
            if sel:
                pygame.draw.rect(scr, (55, 55, 70), (IMG_X - 2, VARS_Y + row * LINE - 1, IMG_W, LINE))
            text(f"{'>' if sel else ' '} {v['label']:<16} {var_text(v, current(cur_mod, v))}",
                 IMG_X, VARS_Y + row * LINE, ACCENT if sel else TEXT)

        # ---- debug ------------------------------------------------------- #
        pygame.draw.rect(scr, PANEL, (PANEL_X - 6, 6, W - PANEL_X - 4, H - 12))
        text("debug", PANEL_X, 10, ACCENT, big)
        y = 34
        if frame:
            for label, value in frame["debug"]:
                if y > H - 112:
                    break
                if label == "#":
                    y += 4
                    text(value, PANEL_X, y, ACCENT)
                else:
                    text(f"{label:<19}{value}", PANEL_X, y)
                y += LINE
        y = H - 96
        text(f"view: {view}{' (flipped)' if flip else ''}   night: {night_level()}/255"
             + (" (sky)" if frame and frame.get("night") is not None else ""), PANEL_X, y, DIM)
        y += LINE
        if hover:
            text(f"({hover[0]},{hover[1]}): {CODE_NAMES.get(hover[2], hover[2])}", PANEL_X, y, TEXT)
        else:
            text("hover the picture for a pixel", PANEL_X, y, DIM)
        y += LINE
        text(("PAUSED  " if paused else "") + status, PANEL_X, y, ACCENT if paused else DIM)
        y += LINE
        text("space pause  r reset  v view", PANEL_X, y, DIM)
        y += LINE
        text("n night  f flip y  q quit", PANEL_X, y, DIM)
        pygame.display.flip()

    def do_render(reset: bool = False) -> None:
        """Send a render request and paint the bands as they stream in."""
        nonlocal frame, surf, surf_key, status
        c = common[cur_mod]
        send({"cmd": "render", "mod": cur_mod, "vars": values[cur_mod],
              "crop": [c["cx"], c["cy"], c["cw"], c["ch"]],
              "period": c["period"], "paused": paused, "reset": reset})
        name = mods[cur_mod]["name"]
        while True:
            msg = recv()
            if msg is None:                       # the testbench is gone
                sys.exit(0)
            kind = msg.get("type")
            if kind == "begin":
                w, h = msg["w"], msg["h"]
                if frame is None or (frame["w"], frame["h"]) != (w, h):
                    frame = {"w": w, "h": h, "pixels": [[0] * w for _ in range(h)],
                             "debug": [], "night": None}
                    surf = pygame.Surface((w, h))
                    surf.fill(palette(view, night_level())[0])
                    surf_key = (view, night_level())
                frame["x0"], frame["y0"] = msg["x0"], msg["y0"]
                status = f"{name}: streaming"
            elif kind == "rows" and frame is not None:
                for i, row in enumerate(msg["pixels"]):
                    frame["pixels"][msg["r0"] + i] = row
                paint_rows(surf, msg["pixels"], msg["r0"], palette(view, night_level()))
                draw()
                pygame.event.pump()               # stay responsive while streaming
            elif kind == "end" and frame is not None:
                frame["debug"], frame["night"] = msg["debug"], msg["night"]
                surf_key = None                   # rebuild once with the final night level
                status = f"{name}: rendered"
                return

    do_render()
    running = True
    while running:
        pending_render, pending_reset = False, False
        vl = var_list(cur_mod)
        cursor = min(cursor, len(vl) - 1)

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                k, mods_k = ev.key, pygame.key.get_mods()
                mult = 1000 if mods_k & pygame.KMOD_ALT else 100 if mods_k & pygame.KMOD_CTRL else 10 if mods_k & pygame.KMOD_SHIFT else 1
                if k in (pygame.K_q, pygame.K_ESCAPE):
                    running = False
                elif pygame.K_1 <= k <= pygame.K_9 and k - pygame.K_1 < len(mods):
                    cur_mod, cursor, scroll, frame, surf = k - pygame.K_1, 0, 0, None, None
                    pending_render = True
                elif k in (pygame.K_TAB, pygame.K_PAGEDOWN, pygame.K_PAGEUP):
                    back = k == pygame.K_PAGEUP or (k == pygame.K_TAB and mods_k & pygame.KMOD_SHIFT)
                    cur_mod = (cur_mod + (-1 if back else 1)) % len(mods)
                    cursor, scroll, frame, surf = 0, 0, None, None
                    pending_render = True
                elif k == pygame.K_DOWN:
                    cursor = (cursor + 1) % len(vl)
                elif k == pygame.K_UP:
                    cursor = (cursor - 1) % len(vl)
                elif k in (pygame.K_LEFT, pygame.K_RIGHT):
                    v = vl[cursor]
                    new = change(v, current(cur_mod, v), 1 if k == pygame.K_RIGHT else -1, mult)
                    if new != current(cur_mod, v):
                        set_value(cur_mod, v, new)
                        pending_render = True
                elif k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_F5):
                    pending_render = True
                elif k == pygame.K_r:
                    pending_reset = True
                elif k == pygame.K_v:
                    view = VIEWS[(VIEWS.index(view) + 1) % len(VIEWS)]
                    surf_key = None
                elif k == pygame.K_n:
                    night_i = (night_i + 1) % len(NIGHT_PREVIEW)
                    surf_key = None
                elif k in (pygame.K_SPACE, pygame.K_p):
                    paused = not paused
                    pending_render = True
                elif k == pygame.K_f:
                    flip = not flip

        # a renderer with a tick input runs live; the others redraw on demand
        live = mods[cur_mod]["has_tick"] and not paused
        if running and (live or pending_render or pending_reset):
            do_render(pending_reset)

        draw()
        clock.tick(30)

    send({"cmd": "quit"})
    pygame.quit()


if __name__ == "__main__":
    main()

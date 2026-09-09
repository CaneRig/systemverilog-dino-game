"""Pygame front-end for the game_logic interactive testbench.

Pure presentation: it takes a snapshot dict produced by ``decode.snapshot`` and
draws it. It never touches the DUT, so it can be unit-tested standalone and it
keeps the cocotb side readable.

Everything is drawn as flat rectangles with the sprite name written inside,
which is what the design actually specifies -- the RTL emits a texture code, not
pixels, so a labelled box is an honest rendering of it.
"""

import os

import pygame

from decode import (
    DINO_STATE_NAMES,
    PKG_ORIGIN,
    DINO_X_POS,
    NO_RENDER_X_BORDERS,
    MANTISSA,
    SCREEN_HEIGH,
    SCREEN_WIDTH,
    STATE_NAMES,
    fx_to_px,
)

# --- layout ----------------------------------------------------------------- #
SCALE = 3
# SCREEN_WIDTH already includes NO_RENDER_X_BORDERS, so the whole coordinate
# space is drawn -- border strip included -- and nothing is clipped or shifted.
# Renderer and collider boxes therefore share one coordinate system on screen.
GAME_W = SCREEN_WIDTH * SCALE
BORDER_W = NO_RENDER_X_BORDERS * SCALE
GAME_H = SCREEN_HEIGH * SCALE
HUD_H = 88
PANEL_W = 510
WIN_W = GAME_W + PANEL_W
# Sized to the game area plus its footer, so the window always fits on screen.
# The debug panel is taller than that, so it scrolls -- see _draw_panel. Set
# GUI_HEIGHT to open a taller window and see more of the panel at once, or just
# drag the window edge: the panel uses the live window height, not this value.
WIN_H = max(GAME_H + HUD_H, int(os.environ.get("GUI_HEIGHT", 0) or 0))

# The play area and its footer sit at the top left, at a fixed position, so
# resizing the window only changes how much of the debug panel is visible.
GAME_Y = 0
GROUND_Y = GAME_Y + GAME_H - 28     # screen y of the ground line
HUD_Y = GAME_Y + GAME_H

# --- palette ---------------------------------------------------------------- #
BG = (247, 247, 247)
BORDER_BG = (232, 228, 238)
BORDER_HATCH = (208, 202, 220)
BORDER_LINE = (150, 120, 190)
PANEL_BG = (28, 30, 34)
PANEL_FG = (222, 226, 230)
PANEL_DIM = (130, 138, 148)
PANEL_HL = (120, 200, 255)
INK = (40, 42, 46)
GROUND = (90, 94, 100)
DINO_C = (60, 130, 90)
DINO_DUCK_C = (70, 160, 110)
CACTUS_C = (70, 110, 70)
PTERO_C = (150, 90, 140)
COLLIDER_C = (220, 60, 60)
HIT_C = (255, 140, 0)
OVERLAY = (0, 0, 0, 150)

STATE_COLOR = {
    "IDLE": (120, 138, 160),
    "RUNNING": (90, 180, 110),
    "GAMEOVER": (215, 80, 80),
    "PAUSED": (225, 175, 60),
}


def _sprite_color(name: str):
    if name.startswith("DINO"):
        return DINO_DUCK_C if name == "DINO_DUCK" else DINO_C
    if name.startswith("CACTUS"):
        return CACTUS_C
    if name.startswith("PTERO"):
        return PTERO_C
    return (140, 140, 140)


def game_rect(x_px: float, y_px: float, w_px: int, h_px: int) -> pygame.Rect:
    """Game coordinates (x right, y up from the ground) -> screen rect."""
    return pygame.Rect(
        round(x_px * SCALE),
        round(GROUND_Y - (y_px + h_px) * SCALE),
        max(1, round(w_px * SCALE)),
        max(1, round(h_px * SCALE)),
    )


class GameView:
    """Owns the pygame window. Call ``poll`` then ``draw`` once per frame."""

    def __init__(self, title="game_logic -- interactive testbench", log=None):
        pygame.init()

        driver = pygame.display.get_driver()
        if driver == "dummy" and os.environ.get("GUI_ALLOW_HEADLESS") != "1":
            raise RuntimeError(
                "pygame selected the 'dummy' video driver, so no window can "
                "appear. This happens when there is no display: check DISPLAY "
                "is set (X11/WSL), or that SDL_VIDEODRIVER is not pinned to "
                "'dummy' in the environment the simulator runs in. Set "
                "GUI_ALLOW_HEADLESS=1 to render off-screen anyway."
            )
        if log:
            log.info("pygame video driver=%s, window %dx%d", driver, WIN_W, WIN_H)

        pygame.display.set_caption(title)
        self.screen = pygame.display.set_mode((WIN_W, WIN_H), pygame.RESIZABLE)
        self.clock = pygame.time.Clock()

        self.font = pygame.font.SysFont("dejavusansmono,consolas,monospace", 14)
        self.small = pygame.font.SysFont("dejavusansmono,consolas,monospace", 11)
        self.big = pygame.font.SysFont("dejavusans,arial", 30, bold=True)

        # Latched key state handed to the DUT.
        self.jump = False
        self.duck = False
        self.pause = False       # one-frame pulse, the FSM is edge triggered
        self.reset = False       # one-frame pulse
        self.quit = False

        self.show_colliders = True
        self.show_panel = True
        self.frame = 0

        # Debug panel vertical scroll, in pixels; clamped in _draw_panel once
        # the real content height is known.
        self.panel_scroll = 0
        self._panel_max_scroll = 0

    # -- input ------------------------------------------------------------- #
    def poll(self):
        """Drain the event queue and refresh the key state."""
        self.pause = False
        self.reset = False

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.quit = True
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_RETURN or event.key == pygame.K_KP_ENTER:
                    self.pause = True
                elif event.key == pygame.K_ESCAPE:
                    self.quit = True
                elif event.key == pygame.K_r:
                    self.reset = True
                elif event.key == pygame.K_c:
                    self.show_colliders = not self.show_colliders
                elif event.key == pygame.K_d:
                    self.show_panel = not self.show_panel
                elif event.key == pygame.K_PAGEUP:
                    self.panel_scroll -= 200
                elif event.key == pygame.K_PAGEDOWN:
                    self.panel_scroll += 200
                elif event.key == pygame.K_HOME:
                    self.panel_scroll = 0
                elif event.key == pygame.K_END:
                    self.panel_scroll = self._panel_max_scroll
            elif event.type == pygame.MOUSEWHEEL:
                self.panel_scroll -= event.y * 40
            elif event.type == pygame.VIDEORESIZE:
                self.screen = pygame.display.set_mode(
                    (max(WIN_W, event.w), max(WIN_H, event.h)), pygame.RESIZABLE)

        keys = pygame.key.get_pressed()
        self.jump = bool(keys[pygame.K_UP])
        self.duck = bool(keys[pygame.K_DOWN])
        return not self.quit

    def tick_realtime(self, fps=60):
        self.clock.tick(fps)

    def close(self):
        pygame.quit()

    # -- drawing ----------------------------------------------------------- #
    def draw(self, snap: dict):
        self.frame += 1
        self.screen.fill(BG)
        self._draw_world(snap)
        self._draw_hud(snap)
        if self.show_panel:
            self._draw_panel(snap)
        else:
            pygame.draw.rect(self.screen, PANEL_BG,
                             (GAME_W, 0, PANEL_W, self.screen.get_height()))
            self._text(self.small, "debug hidden -- D", GAME_W + 16, 16, PANEL_DIM)
        pygame.display.flip()

    def _label_box(self, rect, color, label, sublabel=None):
        pygame.draw.rect(self.screen, color, rect, border_radius=3)
        pygame.draw.rect(self.screen, INK, rect, width=1, border_radius=3)

        font = self.font if rect.width >= 70 else self.small
        surf = font.render(label, True, (255, 255, 255))
        if surf.get_width() > rect.width - 4:
            surf = self.small.render(label, True, (255, 255, 255))
        if surf.get_width() <= rect.width - 2 and surf.get_height() <= rect.height:
            self.screen.blit(surf, surf.get_rect(center=rect.center))

        if sublabel:
            sub = self.small.render(sublabel, True, INK)
            self.screen.blit(sub, (rect.centerx - sub.get_width() // 2, rect.bottom + 2))

    def _draw_world(self, snap):
        area = pygame.Rect(0, GAME_Y, GAME_W, GAME_H)
        pygame.draw.rect(self.screen, (255, 255, 255), area)
        pygame.draw.rect(self.screen, (210, 212, 216), area, width=1)

        # The no-render strip. Drawn as part of the world, at the same scale
        # and origin as everything else, so a sprite that reaches into it is
        # visibly inside it rather than silently clipped away.
        if BORDER_W > 0:
            band = pygame.Rect(0, GAME_Y, BORDER_W, GAME_H)
            pygame.draw.rect(self.screen, BORDER_BG, band)
            # Clip, or the diagonals run off across the whole play area.
            self.screen.set_clip(band)
            for hx in range(-GAME_H, BORDER_W, 12):
                pygame.draw.line(self.screen, BORDER_HATCH,
                                 (hx, GAME_Y + GAME_H), (hx + GAME_H, GAME_Y), 1)
            self.screen.set_clip(None)
            pygame.draw.line(self.screen, BORDER_LINE,
                             (BORDER_W, GAME_Y), (BORDER_W, GAME_Y + GAME_H), 2)
            tag = pygame.transform.rotate(
                self.small.render(f"NO_RENDER_X_BORDERS = {NO_RENDER_X_BORDERS}px",
                                  True, BORDER_LINE), 90)
            self.screen.blit(tag, (BORDER_W // 2 - tag.get_width() // 2,
                                   GAME_Y + 10))
            edge = self.small.render(f"x = {NO_RENDER_X_BORDERS}", True, BORDER_LINE)
            self.screen.blit(edge, (BORDER_W + 5, GAME_Y + 5))

        # ground line
        pygame.draw.line(self.screen, GROUND, (0, GROUND_Y), (GAME_W, GROUND_Y), 2)
        for x in range(0, GAME_W, 34):
            pygame.draw.line(self.screen, (190, 192, 196),
                             (x, GROUND_Y + 6), (x + 14, GROUND_Y + 6), 1)

        # obstacles
        for slot, obs in enumerate(snap["obstacles"]):
            if not obs.visible:
                continue
            w, h = obs.size
            rect = game_rect(obs.x_px, obs.y_px, w, h)
            if rect.right < -40 or rect.left > GAME_W + 40:
                continue
            self._label_box(rect, _sprite_color(obs.name), obs.name, f"s{slot}")

        # dino
        dino = snap["dino"]
        if dino.visible:
            w, h = dino.size
            rect = game_rect(dino.x_px, dino.y_px, w, h)
            color = HIT_C if snap["collided"] else _sprite_color(dino.name)
            self._label_box(rect, color, dino.name)

        # collider overlay -- these are the rects the AABB unit actually sees
        if self.show_colliders:
            self._draw_collider(snap["dino_collider"], COLLIDER_C)
            for slot in range(len(snap["obs_colliders"])):
                if snap["obs_valid"] >> slot & 1:
                    self._draw_collider(snap["obs_colliders"][slot], COLLIDER_C)

        # state banner
        name = STATE_NAMES.get(snap["game_state"], "?")
        if name in ("IDLE", "PAUSED", "GAMEOVER"):
            veil = pygame.Surface((GAME_W, GAME_H), pygame.SRCALPHA)
            veil.fill(OVERLAY)
            self.screen.blit(veil, (0, GAME_Y))
            msg = {
                "IDLE": "PRESS UP / DOWN / ENTER TO START",
                "PAUSED": "PAUSED  --  ENTER TO RESUME",
                "GAMEOVER": "GAME OVER  --  UP / DOWN TO RESTART",
            }[name]
            surf = self.big.render(msg, True, (255, 255, 255))
            self.screen.blit(surf, surf.get_rect(
                center=(GAME_W // 2, GAME_Y + GAME_H // 2)))

    def _draw_collider(self, rect_obj, color):
        x, y, w, h = rect_obj.as_px()
        if w <= 0 or h <= 0:
            return
        r = game_rect(x, y, w, h)
        if r.right < 0 or r.left > GAME_W:
            return
        pygame.draw.rect(self.screen, color, r, width=1)

    def _draw_hud(self, snap):
        top = HUD_Y
        pygame.draw.rect(self.screen, (238, 239, 242), (0, top, GAME_W, HUD_H))
        pygame.draw.line(self.screen, (205, 207, 211), (0, top), (GAME_W, top))

        name = STATE_NAMES.get(snap["game_state"], "?")
        pygame.draw.rect(self.screen, STATE_COLOR.get(name, INK),
                         (14, top + 12, 130, 26), border_radius=4)
        surf = self.font.render(name, True, (255, 255, 255))
        self.screen.blit(surf, surf.get_rect(center=(79, top + 25)))

        speed_px = fx_to_px(snap["dino_speed"])
        self._text(self.font,
                   f"speed {speed_px:6.2f} px/tick   "
                   f"dino_y {snap['dino_y'] / MANTISSA:6.2f}   "
                   f"v {snap['dino_v'] / MANTISSA:6.2f}   "
                   f"dino_fsm {DINO_STATE_NAMES.get(snap['dino_state'], '?')}",
                   160, top + 16, INK)
        self._text(self.small,
                   "UP jump   DOWN duck   ENTER pause   R reset   "
                   "C colliders   D debug panel   ESC quit",
                   160, top + 40, (110, 114, 120))

        keys = [("UP", self.jump), ("DOWN", self.duck), ("ENTER", self.pause)]
        x = 160
        for label, active in keys:
            w = 62
            col = (90, 180, 110) if active else (205, 208, 212)
            pygame.draw.rect(self.screen, col, (x, top + 58, w, 20), border_radius=3)
            s = self.small.render(label, True, INK if not active else (255, 255, 255))
            self.screen.blit(s, s.get_rect(center=(x + w // 2, top + 68)))
            x += w + 8

    # -- debug panel -------------------------------------------------------- #
    #
    # The panel is built as a list of rows first and blitted second, so the
    # total content height is known before anything is drawn. That is what makes
    # scrolling and the overflow indicator possible -- previously the panel just
    # ran off the bottom of the window with no warning that data was missing.
    #
    # Row kinds: ("head", text) ("kv", key, value, hot) ("mono", text, color)
    #            ("txt", text, color) ("gap", pixels)

    def _text(self, font, txt, x, y, color=PANEL_FG):
        self.screen.blit(font.render(txt, True, color), (x, y))
        return y + font.get_linesize()

    def _panel_rows(self, snap):
        rows = []

        def head(t):
            rows.append(("head", t))

        def kv(k, v, hot=False):
            rows.append(("kv", k, str(v), hot))

        def mono(t, color=PANEL_FG):
            rows.append(("mono", t, color))

        def gap(px=8):
            rows.append(("gap", px))

        head("constants")
        kv("source", PKG_ORIGIN.split(" + ")[0] if PKG_ORIGIN else "?")
        for extra in PKG_ORIGIN.split(" + ")[1:]:
            kv("", extra)
        gap()

        head("screen")
        kv("SCREEN_WIDTH", f"{SCREEN_WIDTH} px  (256 + {NO_RENDER_X_BORDERS})")
        kv("no-render band", f"x 0 .. {NO_RENDER_X_BORDERS}")
        kv("visible", f"x {NO_RENDER_X_BORDERS} .. {SCREEN_WIDTH}")
        kv("DINO_X_POS", f"{DINO_X_POS}  (raw), {DINO_X_POS / MANTISSA:.2f} px as fxp")
        gap()

        head("game_logic")
        kv("o_game_state", STATE_NAMES.get(snap["game_state"], "?"))
        kv("game_tick", snap["tick"])
        kv("paused", snap["paused"])
        kv("session_rst", snap["session_rst"])
        kv("dino_collided", snap["collided"], hot=bool(snap["collided"]))
        gap()

        head("dino_controller")
        kv("current_state", DINO_STATE_NAMES.get(snap["dino_state"], "?"))
        kv("y", f"{snap['dino_y'] / MANTISSA:8.3f} px  ({snap['dino_y']})")
        kv("v", f"{snap['dino_v'] / MANTISSA:8.3f} px  ({snap['dino_v']})")
        kv("speed", f"{snap['dino_speed'] / MANTISSA:8.3f} px  ({snap['dino_speed']})")
        kv("ducking", snap["dino_ducking"])
        kv("reached_min_h", snap["dino_reached_min"])
        gap()

        # ---- renderer boxes -------------------------------------------------
        # One entry per renderer_t word: decoded texture, the fixed-point x/y
        # exactly as the RTL emits them, the same values in pixels, the sprite
        # extent looked up from the texture, and the on-screen rect it becomes.
        head("renderer boxes  (renderer_t)")
        mono(f"{'src':<5}{'texture':<15}{'tex':>4}"
             f"{'x_fx':>8}{'y_fx':>7}{'x_px':>8}{'y_px':>7}", PANEL_DIM)

        def renderer_rows(tag, rend, live=True):
            color = PANEL_FG if live else PANEL_DIM
            mono(f"{tag:<5}{rend.name:<15}{rend.texture:>4}"
                 f"{rend.x_fx:>8}{rend.y_fx:>7}"
                 f"{rend.x_px:>8.2f}{rend.y_px:>7.2f}", color)
            if not rend.visible:
                mono("     texture is TEX_NONE -- nothing drawn", PANEL_DIM)
                return
            w, h = rend.size
            r = game_rect(rend.x_px, rend.y_px, w, h)
            onscreen = r.right > 0 and r.left < GAME_W
            in_border = rend.x_px < NO_RENDER_X_BORDERS
            flags = ""
            if not onscreen:
                flags = "   OFF-SCREEN"
            elif in_border:
                flags = "   IN NO-RENDER BORDER"
            note_color = PANEL_DIM
            if flags:
                note_color = (200, 150, 110)
            mono(f"     box {w}x{h} px   screen ({r.x},{r.y}) {r.width}x{r.height}"
                 f"{flags}", note_color)

        renderer_rows("dino", snap["dino"])
        for slot, obs in enumerate(snap["obstacles"]):
            renderer_rows(f"[{slot}]", obs, bool(snap["obs_valid"] >> slot & 1))
        gap()

        # ---- colliders ------------------------------------------------------
        head("colliders  (rect_t, px)")
        mono(f"{'src':<5}{'min_x':>8}{'max_x':>8}{'min_y':>7}{'max_y':>7}"
             f"{'w':>6}{'h':>6}", PANEL_DIM)

        def collider_row(tag, rect, live=True, hot=False):
            x, y, w, h = rect.as_px()
            color = (255, 150, 90) if hot else (PANEL_FG if live else PANEL_DIM)
            mono(f"{tag:<5}{x:>8.1f}{x + w:>8.1f}{y:>7.1f}{y + h:>7.1f}"
                 f"{w:>6.1f}{h:>6.1f}", color)

        collider_row("dino", snap["dino_collider"], hot=bool(snap["collided"]))
        for slot, rect in enumerate(snap["obs_colliders"]):
            collider_row(f"[{slot}]", rect, bool(snap["obs_valid"] >> slot & 1))
        gap()

        head("obsticle_generator")
        kv("valid", f"0b{snap['obs_valid']:05b}")
        kv("live slots", bin(snap["obs_valid"]).count("1"))
        gap()

        head("notes")
        for line in (
            "game_tick is forced by dut.sv:",
            "game_logic never wires o_tick.",
            "o_dino_render / o_obsticles /",
            "o_game_state are unassigned in",
            "the RTL; panel reads internals.",
            "ACCELERATION truncates to 0 --",
            "deliberate: constant speed.",
            "DINO_X_POS is a raw int, not fixed",
            f"point: {DINO_X_POS} reads as {DINO_X_POS / MANTISSA:.2f} px,",
            "which lands inside the border.",
        ):
            rows.append(("txt", line, (200, 140, 140)))

        return rows

    def _row_height(self, row):
        kind = row[0]
        if kind == "gap":
            return row[1]
        if kind == "head":
            return self.font.get_linesize() + 6
        return self.small.get_linesize()

    def _draw_panel(self, snap):
        px = GAME_W
        win_h = self.screen.get_height()
        pygame.draw.rect(self.screen, PANEL_BG, (px, 0, PANEL_W, win_h))
        x = px + 14
        top = 14

        # The header stays put; only the body below it scrolls.
        self._text(self.font, "DEBUG", x, top, PANEL_HL)
        self._text(self.small, f"frame {self.frame}", x + 84, top + 3, PANEL_DIM)
        body_top = top + self.font.get_linesize() + 8
        pygame.draw.line(self.screen, (60, 64, 70),
                         (x, body_top - 5), (x + PANEL_W - 28, body_top - 5))

        rows = self._panel_rows(snap)
        content_h = sum(self._row_height(r) for r in rows)
        view_h = win_h - body_top - 10

        self._panel_max_scroll = max(0, content_h - view_h)
        self.panel_scroll = max(0, min(self.panel_scroll, self._panel_max_scroll))

        self.screen.set_clip(pygame.Rect(px, body_top, PANEL_W, view_h))
        y = body_top - self.panel_scroll
        for row in rows:
            h = self._row_height(row)
            if y + h >= body_top and y <= body_top + view_h:
                self._blit_row(row, x, y)
            y += h
        self.screen.set_clip(None)

        if self._panel_max_scroll:
            self._draw_scrollbar(px, body_top, view_h, content_h)

    def _blit_row(self, row, x, y):
        kind = row[0]
        if kind == "gap":
            return
        if kind == "head":
            self.screen.blit(self.font.render(row[1], True, PANEL_HL), (x, y))
            ly = y + self.font.get_linesize() + 1
            pygame.draw.line(self.screen, (60, 64, 70),
                             (x, ly), (x + PANEL_W - 28, ly))
        elif kind == "kv":
            _, key, value, hot = row
            self.screen.blit(self.small.render(f"{key:<15}", True, PANEL_DIM), (x, y))
            self.screen.blit(
                self.small.render(value, True, (255, 150, 90) if hot else PANEL_FG),
                (x + 118, y))
        else:
            self.screen.blit(self.small.render(row[1], True, row[2]), (x, y))

    def _draw_scrollbar(self, px, body_top, view_h, content_h):
        """Edge indicator, only drawn when the content actually overflows."""
        track = pygame.Rect(px + PANEL_W - 8, body_top, 4, view_h)
        pygame.draw.rect(self.screen, (48, 52, 58), track, border_radius=2)

        thumb_h = max(24, int(view_h * view_h / content_h))
        travel = view_h - thumb_h
        pos = self.panel_scroll / self._panel_max_scroll
        pygame.draw.rect(self.screen, PANEL_HL,
                         pygame.Rect(track.x, body_top + int(travel * pos),
                                     4, thumb_h),
                         border_radius=2)

        hint = self.small.render("wheel / PgUp / PgDn / Home / End", True, PANEL_DIM)
        self.screen.blit(hint, (px + 14, body_top + view_h - 1))


# --------------------------------------------------------------------------- #
# Standalone check: `python gui.py`
#
# Draws a fake, animated snapshot with no simulator attached. If a window opens
# here but not under `python test.py`, the problem is the simulator or the
# cocotb test, not pygame.
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import math

    from decode import (
        MANTISSA as _M,
        GAME_RUNNING,
        Renderer,
        Rect,
        TEX_CACTUS_LARGE_2,
        TEX_CACTUS_SMALL_1,
        TEX_DINO_DUCK,
        TEX_DINO_RUN,
        TEX_PTERODACTYL,
        TEX_NONE,
        COORD_WIDTH,
    )

    def _render(tex, x, y):
        return Renderer((tex << (2 * COORD_WIDTH))
                        | ((int(x * _M) & 0xFFFF) << COORD_WIDTH)
                        | (int(y * _M) & 0xFFFF))

    def _rect(x, y, w, h):
        return Rect(((int(x * _M) & 0xFFFF) << 48)
                    | ((int((x + w) * _M) & 0xFFFF) << 32)
                    | ((int(y * _M) & 0xFFFF) << 16)
                    | (int((y + h) * _M) & 0xFFFF))

    view = GameView("gui.py standalone demo -- no simulator")
    scroll = 0.0
    frame = 0
    while view.poll():
        frame += 1
        scroll = (scroll + 2.0) % 400
        dino_y = max(0.0, 40 * math.sin(frame / 14.0))
        ducking = view.duck and dino_y == 0
        dino_tex = TEX_DINO_DUCK if ducking else TEX_DINO_RUN
        dino_h = 10 if ducking else 21

        obs = [
            _render(TEX_CACTUS_SMALL_1, 250 - scroll, 0),
            _render(TEX_CACTUS_LARGE_2, 420 - scroll, 0),
            _render(TEX_PTERODACTYL, 560 - scroll, 20),
            Renderer(TEX_NONE << (2 * COORD_WIDTH)),
            Renderer(TEX_NONE << (2 * COORD_WIDTH)),
        ]
        cols = [
            _rect(250 - scroll, 0, 17, 35),
            _rect(420 - scroll, 0, 50, 40),
            _rect(560 - scroll, 20, 46, 40),
            _rect(0, 0, 0, 0),
            _rect(0, 0, 0, 0),
        ]

        view.draw({
            "game_state": GAME_RUNNING,
            "tick": 1,
            "paused": 0,
            "session_rst": 0,
            "collided": 0,
            "dino": _render(dino_tex, 10, dino_y),
            "dino_y": int(dino_y * _M),
            "dino_v": 0,
            "dino_speed": 5 * _M,
            "dino_state": 1 if dino_y > 0 else 0,
            "dino_ducking": int(ducking),
            "dino_reached_min": 0,
            "dino_collider": _rect(10, dino_y, 20, dino_h),
            "obs_valid": 0b00111,
            "obstacles": obs,
            "obs_colliders": cols,
        })
        view.tick_realtime(60)
    view.close()
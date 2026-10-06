"""Shared pieces of the rd_* renderer test: DUT access helpers, reference
models, and the per-module table that both the headless tests and the GUI
(viewer.py) are driven from.

Nothing here talks to the GUI; it only needs cocotb and the `dut` wrapper.

Constants below mirror dino_pkg / the rd_* localparams. They are duplicated on
purpose: a model that reads its numbers from the RTL can never disagree with
it. If you retune an RTL constant and the matching test fails, update it here.
"""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

CLK_PERIOD_NS = 10
SEED = int(os.environ.get("SEED", 0))

# --------------------------------------------------------------------------- #
# Constants mirrored from the RTL
# --------------------------------------------------------------------------- #

FRAC = 6                      # dino_pkg::FRACTIONAL_PART_WIDTH
M16 = 0xFFFF                  # COORD_WIDTH = 16
SCREEN_WIDTH = 632            # 512 + NO_RENDER_X_BORDERS
SCREEN_HEIGHT = 256
BORDER = 120                  # NO_RENDER_X_BORDERS
SPEED_MAX = (1 << 12) - 1     # SPEED_WIDTH = 12
OBST_COUNT = 5
SCORE_LIMIT = 10_000          # rd_score shows 4 digits
LATENCY = 1                   # clocks from (px, py) to the output

NONE, SKY, FG, STAR = range(4)            # screen_color
COLOR_NAMES = {NONE: "NONE", SKY: "SKY", FG: "FG", STAR: "STAR"}

GAME_IDLE, GAME_RUNNING, GAME_GAMEOVER, GAME_PAUSED = range(4)
STATE_NAMES = ["IDLE", "RUNNING", "GAMEOVER", "PAUSED"]

# texture_t
(TEX_DINO_IDLE1, TEX_DINO_RUN, TEX_DINO_IDLE, TEX_DINO_DUCK,
 TEX_CACTUS_LARGE_1, TEX_CACTUS_LARGE_2, TEX_CACTUS_LARGE_3,
 TEX_CACTUS_SMALL_1, TEX_CACTUS_SMALL_2, TEX_PTERODACTYL) = range(10)
TEX_NONE = 31                 # what obsticle_generator sends for an empty slot
TEXTURE_NAMES = ["DINO_IDLE1", "DINO_RUN", "DINO_IDLE", "DINO_DUCK",
                 "CACTUS_LARGE_1", "CACTUS_LARGE_2", "CACTUS_LARGE_3",
                 "CACTUS_SMALL_1", "CACTUS_SMALL_2", "PTERODACTYL"]

# TEX_ANIM_DINO
(DINO_STAND, DINO_BLINK, DINO_RUN_1, DINO_RUN_2,
 DINO_DUCK_1, DINO_DUCK_2, DINO_AHUI) = range(7)
DINO_FRAME_NAMES = ["STAND", "BLINK", "RUN_1", "RUN_2", "DUCK_1", "DUCK_2", "AHUI"]

# TEX_ANIM_CACTI, indexed by texture id
CACTI_FRAME = {TEX_CACTUS_SMALL_1: 0, TEX_CACTUS_SMALL_2: 1,
               TEX_CACTUS_LARGE_1: 2, TEX_CACTUS_LARGE_2: 3, TEX_CACTUS_LARGE_3: 4}

HORIZON_NAMES = ["FLAT", "SINGLE", "UP_DOWN", "UP_UP"]
PHASE_NAMES = ["DAY", "DUSK", "NIGHT", "DAWN"]
PH_DAY, PH_DUSK, PH_NIGHT, PH_DAWN = range(4)

# rd_sky parameters (dut.sv passes the SKY_* ones; run.py writes the same numbers)
SKY_DAY_TICKS = int(os.environ.get("RD_SKY_DAY_TICKS", 600))
SKY_NIGHT_TICKS = int(os.environ.get("RD_SKY_NIGHT_TICKS", 400))
SKY_STEP_TICKS = int(os.environ.get("RD_SKY_STEP_TICKS", 2))
SKY_SHOW_LEVEL = 64
LEVEL_MAX = 255
CLOUDS, STARS = 3, 5
CLOUD_W, STAR_W = 45, 9
SKY_SPAWN_X, SKY_SPAWN_JITTER = SCREEN_WIDTH, 128
SKY_CLOUD_Y = (40, 120)       # [lo, hi) of the y a cloud respawns at
SKY_STAR_Y = (40, 200)
MOON_X, MOON_Y = 400, 100

# rd_horizon_generator
HOR_TILES = 9
HOR_Y = 30
HOR_WIDTH = 64

# rd_score layout (see rd_score.sv): "HI" _ hiscore(4) _ score(4), in 11px cells
SC_STEP, SC_GLYPH_W, SC_GLYPH_H = 11, 9, 11
SC_LAST_CELL = 11
_sc_max_origin = (1 << (16 - FRAC - 1)) - 1
_sc_wanted = SCREEN_WIDTH - 10 - (SC_LAST_CELL + 1) * SC_STEP
SC_ORIGIN_X = (_sc_max_origin - SC_LAST_CELL * SC_STEP
               if _sc_wanted + SC_LAST_CELL * SC_STEP > _sc_max_origin else _sc_wanted)
SC_ORIGIN_Y = SCREEN_HEIGHT - 10 - SC_GLYPH_H

# rd_overlay banners, centred in the visible area
_cx = BORDER + (SCREEN_WIDTH - BORDER) // 2
_cy = SCREEN_HEIGHT // 2
GAMEOVER_BOX = (_cx - 191 // 2, _cy - 62 // 2, 191, 62)
PAUSED_BOX = (_cx - 132 // 2, _cy - 62 // 2, 132, 62)

# Generous sprite extents, only used to size sample windows.
DINO_BOX = (56, 50)
CACTUS_BOX = (56, 52)
PTERO_BOX = (48, 30)


# --------------------------------------------------------------------------- #
# Pixels
# --------------------------------------------------------------------------- #
# A sampled pixel is (valid, trnsp, color). In an image, code 0 is transparent
# and 1 + color is an opaque pixel of that colour (so 1 = opaque NONE).

def unpack(v: int) -> tuple[int, int, int]:
    return (v >> 3) & 1, (v >> 2) & 1, v & 3


def code(px: tuple[int, int, int]) -> int:
    return 0 if px[1] else 1 + px[2]


def same(a, b) -> bool:
    """Equal as drawn: transparent pixels don't have a colour."""
    return a[1] == b[1] and (a[1] == 1 or a[2] == b[2])


def fmt(px) -> str:
    return "transparent" if px[1] else f"opaque {COLOR_NAMES[px[2]]}"


def val(sig, name: str) -> int:
    try:
        return int(sig.value)
    except ValueError as e:
        raise ValueError(f"{name} is X/Z: {sig.value}") from e


def check(name: str, got, exp, ctx: str = "") -> None:
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: got {got}, expected {exp}"
    )


def lanes(v: int, n: int, w: int = 16) -> list[int]:
    return [(v >> (w * i)) & ((1 << w) - 1) for i in range(n)]


def pack(vals, w: int) -> int:
    return sum((v & ((1 << w) - 1)) << (w * i) for i, v in enumerate(vals))


def opaque_count(img) -> int:
    return sum(1 for row in img for p in row if not p[1])


def bbox(img, x0: int, y0: int, step: int = 1):
    """World-space (xmin, ymin, xmax, ymax) of the opaque pixels, or None.
    `img` rows run top (largest y) to bottom."""
    h = len(img)
    pts = [(x0 + c * step, y0 + (h - 1 - r) * step)
           for r, row in enumerate(img) for c, p in enumerate(row) if not p[1]]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


# --------------------------------------------------------------------------- #
# DUT access
# --------------------------------------------------------------------------- #

IDLE = {
    "px": 0, "py": 0,
    "dino_tick": 0, "dino_state": GAME_RUNNING, "dino_tex": TEX_DINO_RUN,
    "dino_x": 130 << FRAC, "dino_y": 0,
    "obs_tick": 0, "obs_tex": sum(TEX_NONE << (5 * i) for i in range(OBST_COUNT)),
    "obs_x": 0, "obs_y": 0,
    "hor_tick": 0, "hor_speed": 3 << FRAC,
    "sky_tick": 0, "sky_speed": 3 << FRAC,
    "score_val": 0, "hiscore_val": 0,
    "ovl_state": GAME_RUNNING,
    "ref_tx": 0, "ref_ty": 0, "ref_frame": 0,
    "scan_start": 0, "scan_sel": 0, "scan_period": 0, "scan_row": 0,
    "scan_x0": 0, "scan_x1": 0, "scan_y0": 0, "scan_y1": 0, "scan_cont": 0,
}


def drive(dut, **kw) -> None:
    for k, v in kw.items():
        getattr(dut, k).value = v


async def setup(dut) -> None:
    """Start the clock, reset, park every input in a known idle state."""
    random.seed(SEED)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, unit="ns", impl="gpi").start())
    dut.rst.value = 1
    drive(dut, **IDLE)
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 3)


async def reset(dut, cycles: int = 2) -> None:
    """Hold reset for `cycles` clocks, then release it and let it settle."""
    await FallingEdge(dut.clk)
    dut.rst.value = 1
    await ClockCycles(dut.clk, cycles)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)


async def tick(dut, port: str, n: int = 1) -> None:
    """n game ticks on `port`, each one clock wide with a clock of gap."""
    sig = getattr(dut, port)
    for _ in range(n):
        await FallingEdge(dut.clk)
        sig.value = 1
        await FallingEdge(dut.clk)
        sig.value = 0


async def stream(dut, outs, pts):
    """Sample the output(s) at each (px, py), one pixel per clock with no idle
    cycles (the renderers have a single register stage, LATENCY = 1: a pixel
    driven on one falling edge is on the output at the next).

    `outs` is one port name -> list of pixels; a tuple of names -> list of
    tuples of pixels."""
    names = (outs,) if isinstance(outs, str) else tuple(outs)
    sigs = [getattr(dut, n) for n in names]
    res = []
    await FallingEdge(dut.clk)
    for x, y in pts:
        dut.px.value = x
        dut.py.value = y
        await FallingEdge(dut.clk)
        px = tuple(unpack(val(s, n)) for s, n in zip(sigs, names))
        res.append(px[0] if isinstance(outs, str) else px)
    return res


async def scan_region(dut, sel: int, win, period: int = 0, cont: bool = False):
    """Scan the rectangle win = (x0, y0, w, h) of the screen inside the simulator
    (dut.sv's frame_scanner, one pixel per clock) and return it as rows of
    (1, trnsp, color) pixels, top row (largest y) first. `period` is the tick
    period in clocks (0 = no ticks); `cont` keeps the tick phase of the previous
    scan so a frame can be scanned in bands. The simulator does the scan on its
    own; only one read per row comes back to Python."""
    x0, y0, w, h = win
    n = w * h
    await FallingEdge(dut.clk)
    drive(dut, scan_sel=sel, scan_period=period, scan_cont=int(cont),
          scan_x0=x0, scan_x1=x0 + w - 1, scan_y0=y0, scan_y1=y0 + h - 1, scan_start=1)
    await FallingEdge(dut.clk)
    dut.scan_start.value = 0
    await Timer((n + 6) * CLK_PERIOD_NS, unit="ns")
    await FallingEdge(dut.clk)
    check("scan_busy", val(dut.scan_busy, "scan_busy"), 0, "after the scan time")
    rows = []
    for r in range(h):
        dut.scan_row.value = SCREEN_HEIGHT - 1 - (y0 + h - 1 - r)
        await Timer(1, unit="ns")
        bits = str(dut.scan_rd.value)[3 * x0:3 * (x0 + w)]
        if len(bits) != 3 * w or set(bits) - {"0", "1"}:
            raise ValueError(f"scan_rd row {r} has X/Z or the wrong size")
        rows.append([(1, int(t), int(a + b, 2))
                     for t, a, b in zip(bits[0::3], bits[1::3], bits[2::3])])
    return rows


async def scan_frame(dut, sel: int, period: int = 0):
    """The whole screen, see scan_region."""
    return await scan_region(dut, sel, (0, 0, SCREEN_WIDTH, SCREEN_HEIGHT), period)


async def probe(dut, out: str, x: int, y: int):
    """One pixel, the slow way: hold it for a few clocks, then read."""
    await FallingEdge(dut.clk)
    dut.px.value = x
    dut.py.value = y
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    return unpack(val(getattr(dut, out), out))


def grid(x0: int, y0: int, w: int, h: int, step: int = 1):
    """Sample points of a window, top row first. Returns (xs, ys, points)."""
    xs = list(range(x0, x0 + w, step))
    ys = list(range(y0 + h - 1, y0 - 1, -step))
    return xs, ys, [(x, y) for y in ys for x in xs]


async def render(dut, outs, win, step: int = 1):
    """Render window (x0, y0, w, h) -> rows of pixels, top row first. With a
    tuple of outputs, returns one image per output."""
    xs, ys, pts = grid(*win, step)
    flat = await stream(dut, outs, pts)
    n = len(xs)

    def rows(sel):
        return [[sel(p) for p in flat[i * n:(i + 1) * n]] for i in range(len(ys))]

    if isinstance(outs, str):
        return rows(lambda p: p)
    return [rows(lambda p, k=k: p[k]) for k in range(len(outs))]


async def render_ref(dut, ref: str, origin, frame: int, win, step: int = 1):
    """Render a reference texture placed at `origin` (whole pixels)."""
    drive(dut, ref_tx=(origin[0] << FRAC) & M16, ref_ty=(origin[1] << FRAC) & M16,
          ref_frame=frame)
    return await render(dut, ref, win, step)


def diff(a, b, win, step: int = 1, limit: int = 4) -> str:
    """First few differing pixels of two equally-sized images, as text."""
    x0, y0, w, h = win
    out = []
    for r, (ra, rb) in enumerate(zip(a, b)):
        for c, (pa, pb) in enumerate(zip(ra, rb)):
            if not same(pa, pb):
                out.append(f"({x0 + c * step},{y0 + (len(a) - 1 - r) * step}): "
                           f"{fmt(pa)} vs {fmt(pb)}")
                if len(out) >= limit:
                    return "; ".join(out) + "; ..."
    return "; ".join(out)


def ascii_img(img, limit: int = 40) -> str:
    """Picture as text: '.' transparent, '#' FG, '+' other opaque colours."""
    mark = {NONE: "o", SKY: "+", FG: "#", STAR: "*"}
    return "\n".join("".join("." if p[1] else mark[p[2]] for p in row) for row in img[:limit])


def images_equal(a, b) -> bool:
    return all(same(pa, pb) for ra, rb in zip(a, b) for pa, pb in zip(ra, rb))


# --------------------------------------------------------------------------- #
# Reference models
# --------------------------------------------------------------------------- #

def dino_frame(state: int, tex: int, ticks: int) -> int:
    """rd_dino's frame choice. `ticks` is the (10-bit) tick counter."""
    leg = (ticks >> 5) & 1
    blink = (ticks >> 6) & 1
    if state == GAME_GAMEOVER:
        return DINO_AHUI
    if state == GAME_IDLE and blink:
        return DINO_BLINK
    if state in (GAME_RUNNING, GAME_PAUSED):
        if tex == TEX_DINO_RUN:
            return DINO_RUN_1 if leg else DINO_RUN_2
        if tex == TEX_DINO_DUCK:
            return DINO_DUCK_1 if leg else DINO_DUCK_2
        return DINO_AHUI
    return DINO_STAND


def hor_step(xs: list[int], speed: int):
    """One rd_horizon_generator tick on the tile origins (fixed point)."""
    border = BORDER << FRAC
    shift = ((SCREEN_WIDTH << FRAC) - border) & M16
    out, wrapped = [], []
    for x in xs:
        w = x < border
        n = ((x + shift) & M16) if w else x
        out.append((n - speed) & M16)
        wrapped.append(w)
    return out, wrapped


def hor_reset_x() -> list[int]:
    return [(HOR_WIDTH * i) << FRAC for i in range(HOR_TILES)]


class SkyModel:
    """rd_sky's DAY -> DUSK -> NIGHT -> DAWN cycle."""

    def __init__(self) -> None:
        self.phase, self.timer, self.level, self.moon = PH_DAY, 0, 0, 0

    def tick(self) -> None:
        if self.phase == PH_DAY:
            if self.timer == SKY_DAY_TICKS - 1:
                self.phase, self.timer = PH_DUSK, 0
                self.moon = (self.moon + 1) & 7
            else:
                self.timer += 1
        elif self.phase == PH_DUSK:
            if self.timer == SKY_STEP_TICKS - 1:
                self.timer = 0
                if self.level == LEVEL_MAX - 1:
                    self.phase = PH_NIGHT
                self.level += 1
            else:
                self.timer += 1
        elif self.phase == PH_NIGHT:
            if self.timer == SKY_NIGHT_TICKS - 1:
                self.phase, self.timer = PH_DAWN, 0
            else:
                self.timer += 1
        else:  # DAWN
            if self.timer == SKY_STEP_TICKS - 1:
                self.timer = 0
                if self.level == 1:
                    self.phase = PH_DAY
                self.level -= 1
            else:
                self.timer += 1

    @property
    def daytime(self) -> int:
        """o_daytime: DAYTIME_NIGHT = 0, DAYTIME_DAY = 1."""
        return 0 if self.level >= 128 else 1

    def ticks_to(self, phase: int) -> int:
        """Ticks from reset until `phase` is first entered."""
        m = SkyModel()
        n = 0
        while m.phase != phase:
            m.tick()
            n += 1
            assert n < 100_000, "sky model never reaches the phase"
        return n


def sky_reset_elements():
    """Initial cloud / star origins (px) -- rd_sky's reset values."""
    clouds = [(BORDER + 60 + i * (512 // CLOUDS),
               SKY_CLOUD_Y[0] + i * ((120 - 40) // CLOUDS)) for i in range(CLOUDS)]
    lo, hi = SKY_STAR_Y
    stars = [(BORDER + 20 + i * (512 // STARS),
              lo + ((i * 41 + i * 53) % (hi - lo))) for i in range(STARS)]
    return clouds, stars


def score_cells(score: int, hiscore: int) -> dict[int, int]:
    """rd_score: glyph cell index -> number frame (10 = H, 11 = I)."""
    s = min(score, SCORE_LIMIT - 1)
    h = min(hiscore, SCORE_LIMIT - 1)
    cells = {0: 10, 1: 11}
    for i in range(4):
        cells[3 + i] = (h // 10 ** (3 - i)) % 10
        cells[8 + i] = (s // 10 ** (3 - i)) % 10
    return cells


# The number sprites sit inside a canvas taller than their ink (the PNG has a
# blank row), so a glyph's pixels are not exactly [origin, origin + 11): capture
# and look up the whole box from one row below the origin to well above it.
SC_BOX_Y0 = SC_ORIGIN_Y - 1
SC_BOX_H = 15


def score_cell_at(x: int, y: int):
    """Which glyph cell (and origin) a pixel could belong to, else None."""
    if not SC_BOX_Y0 <= y < SC_BOX_Y0 + SC_BOX_H:
        return None
    k, off = divmod(x - SC_ORIGIN_X, SC_STEP)
    if x < SC_ORIGIN_X or not 0 <= k <= SC_LAST_CELL or off >= SC_GLYPH_W:
        return None
    return k, (SC_ORIGIN_X + k * SC_STEP, SC_ORIGIN_Y)


# --------------------------------------------------------------------------- #
# Per-module table: variables the GUI edits, and how they reach the DUT
# --------------------------------------------------------------------------- #

def _int(key, label, lo, hi, step, value, unit=""):
    return {"key": key, "label": label, "kind": "int", "min": lo, "max": hi,
            "step": step, "value": value, "unit": unit}


def _enum(key, label, options, value):
    return {"key": key, "label": label, "kind": "enum", "options": options, "value": value}


STATE_OPTS = [[n, i] for i, n in enumerate(STATE_NAMES)]
TEXTURE_OPTS = [[n, i] for i, n in enumerate(TEXTURE_NAMES)]
OBST_OPTS = [["NONE", TEX_NONE], ["SMALL_1", TEX_CACTUS_SMALL_1],
             ["SMALL_2", TEX_CACTUS_SMALL_2], ["LARGE_1", TEX_CACTUS_LARGE_1],
             ["LARGE_2", TEX_CACTUS_LARGE_2], ["LARGE_3", TEX_CACTUS_LARGE_3],
             ["PTERO", TEX_PTERODACTYL]]


def _name(opts, v):
    return next((n for n, x in opts if x == v), str(v))


def _apply_dino(dut, v):
    drive(dut, dino_state=v["state"], dino_tex=v["texture"],
          dino_x=(v["x"] << FRAC) & M16, dino_y=(v["y"] << FRAC) & M16)


def _apply_obs(dut, v):
    drive(dut,
          obs_tex=pack([v[f"s{i}_type"] for i in range(OBST_COUNT)], 5),
          obs_x=pack([v[f"s{i}_x"] << FRAC for i in range(OBST_COUNT)], 16),
          obs_y=pack([v[f"s{i}_y"] << FRAC for i in range(OBST_COUNT)], 16))


def _debug_dino(dut):
    ticks = val(dut.dino_dbg_ticks, "dino_dbg_ticks")
    frame = val(dut.dino_dbg_frame, "dino_dbg_frame")
    return [
        ["#", "rd_dino"],
        ["frame", f"{DINO_FRAME_NAMES[frame] if frame < 7 else frame} ({frame})"],
        ["tick counter", f"{ticks}"],
        ["leg_tick (bit 5)", f"{(ticks >> 5) & 1}"],
        ["blink_tick (bit 6)", f"{(ticks >> 6) & 1}"],
    ]


def _debug_obs(dut):
    ticks = val(dut.obs_dbg_ticks, "obs_dbg_ticks")
    return [
        ["#", "rd_obstacles"],
        ["tick counter", f"{ticks}"],
        ["wing_tick", f"{val(dut.obs_dbg_wing, 'obs_dbg_wing')}"],
    ]


def _debug_hor(dut):
    xs = lanes(val(dut.hor_dbg_x, "hor_dbg_x"), HOR_TILES)
    ids = lanes(val(dut.hor_dbg_id, "hor_dbg_id"), HOR_TILES, 2)
    rows = [["#", "tiles (x px, variation)"]]
    for i, (x, t) in enumerate(zip(xs, ids)):
        rows.append([f"tile {i}", f"x={x / (1 << FRAC):7.2f}  {HORIZON_NAMES[t]}"])
    return rows


def _debug_sky(dut):
    phase = val(dut.sky_dbg_phase, "sky_dbg_phase")
    level = val(dut.sky_level, "sky_level")
    rows = [
        ["#", "rd_sky"],
        ["phase", f"{PHASE_NAMES[phase]}  (timer {val(dut.sky_dbg_timer, 'sky_dbg_timer')})"],
        ["night level", f"{level} / {LEVEL_MAX}"],
        ["o_daytime", "DAY" if val(dut.sky_daytime, "sky_daytime") else "NIGHT"],
        ["moon phase", f"{val(dut.sky_dbg_moon, 'sky_dbg_moon')}"],
        ["#", "clouds / stars (x, y px)"],
    ]
    cx = lanes(val(dut.sky_dbg_cloud_x, "sky_dbg_cloud_x"), CLOUDS)
    cy = lanes(val(dut.sky_dbg_cloud_y, "sky_dbg_cloud_y"), CLOUDS)
    sx = lanes(val(dut.sky_dbg_star_x, "sky_dbg_star_x"), STARS)
    sy = lanes(val(dut.sky_dbg_star_y, "sky_dbg_star_y"), STARS)
    for i in range(CLOUDS):
        rows.append([f"cloud {i}", f"({cx[i] / 64:7.2f}, {cy[i] / 64:6.2f})"])
    for i in range(STARS):
        rows.append([f"star {i}", f"({sx[i] / 64:7.2f}, {sy[i] / 64:6.2f})"])
    return rows


def _debug_score(dut):
    return [["#", "rd_score layout"],
            ["origin", f"({SC_ORIGIN_X}, {SC_ORIGIN_Y})  step {SC_STEP}"]]


def _debug_ovl(dut):
    return [["#", "rd_overlay banners"],
            ["GAME OVER at", f"({GAMEOVER_BOX[0]}, {GAMEOVER_BOX[1]})"],
            ["PAUSED at", f"({PAUSED_BOX[0]}, {PAUSED_BOX[1]})"]]


async def _reset_dino(dut):
    check("dino_dbg_ticks", val(dut.dino_dbg_ticks, "dino_dbg_ticks"), 0, "after reset")


async def _reset_obs(dut):
    check("obs_dbg_ticks", val(dut.obs_dbg_ticks, "obs_dbg_ticks"), 0, "after reset")


async def _reset_hor(dut):
    xs = lanes(val(dut.hor_dbg_x, "hor_dbg_x"), HOR_TILES)
    ids = lanes(val(dut.hor_dbg_id, "hor_dbg_id"), HOR_TILES, 2)
    check("tile x", xs, hor_reset_x(), "after reset")
    check("tile variation", ids, [0] * HOR_TILES, "after reset")


async def _reset_sky(dut):
    check("night level", val(dut.sky_level, "sky_level"), 0, "after reset")
    check("o_daytime", val(dut.sky_daytime, "sky_daytime"), 1, "after reset (1 = DAY)")
    check("phase", val(dut.sky_dbg_phase, "sky_dbg_phase"), PH_DAY, "after reset")
    check("timer", val(dut.sky_dbg_timer, "sky_dbg_timer"), 0, "after reset")
    check("moon", val(dut.sky_dbg_moon, "sky_dbg_moon"), 0, "after reset")
    clouds, stars = sky_reset_elements()
    cx = lanes(val(dut.sky_dbg_cloud_x, "sky_dbg_cloud_x"), CLOUDS)
    cy = lanes(val(dut.sky_dbg_cloud_y, "sky_dbg_cloud_y"), CLOUDS)
    sx = lanes(val(dut.sky_dbg_star_x, "sky_dbg_star_x"), STARS)
    sy = lanes(val(dut.sky_dbg_star_y, "sky_dbg_star_y"), STARS)
    check("cloud origins", [(x >> FRAC, y >> FRAC) for x, y in zip(cx, cy)], clouds, "after reset")
    check("star origins", [(x >> FRAC, y >> FRAC) for x, y in zip(sx, sy)], stars, "after reset")


async def _reset_none(dut):
    return None


SKY_PHASE_OPTS = [[n, i] for i, n in enumerate(PHASE_NAMES)]


def sky_ticks_to(phase: int, level: int) -> int:
    """Ticks from reset until the sky is in `phase` (at `level` for DUSK / DAWN;
    DAY is level 0 and NIGHT is full night, so the level is ignored there)."""
    if phase == PH_DUSK:
        level = min(max(level, 0), LEVEL_MAX - 1)
    elif phase == PH_DAWN:
        level = min(max(level, 1), LEVEL_MAX - 1)
    m, n = SkyModel(), 0
    while not (m.phase == phase and (phase in (PH_DAY, PH_NIGHT) or m.level == level)):
        m.tick()
        n += 1
        assert n < 100_000, "sky model never reaches the requested point"
    return n


async def _prepare_sky(dut, v, totals, apply):
    """Move rd_sky to the chosen phase / night level: reset, then fast-forward
    with ticks. Only when the choice changed (or after a reset), so the cycle
    keeps running between frames."""
    key = (v["phase"], v["level"])
    if totals.get("sky_set") == key:
        return
    await reset(dut)
    totals.clear()
    apply(dut, v)
    n = sky_ticks_to(*key)
    if n:
        await tick(dut, "sky_tick", n)
    totals["sky_set"] = key


_obs_defaults = {}
for _i in range(OBST_COUNT):
    _obs_defaults[_i] = ([TEX_CACTUS_LARGE_1, 170, 10] if _i == 0 else
                         [TEX_CACTUS_SMALL_1, 290, 10] if _i == 1 else
                         [TEX_PTERODACTYL, 380, 50] if _i == 2 else
                         [TEX_NONE, 0, 10])

_obs_vars = []
for _i in range(OBST_COUNT):
    _t, _x, _y = _obs_defaults[_i]
    _obs_vars += [_enum(f"s{_i}_type", f"slot {_i} type", OBST_OPTS, _t),
                  _int(f"s{_i}_x", f"slot {_i} x", 0, 511, 1, _x, "px"),
                  _int(f"s{_i}_y", f"slot {_i} y", 0, 200, 1, _y, "px")]

# Default crop of the viewer, (x, y, w, h) in screen pixels with (0, 0) at the
# bottom-left. Edit these to change what each renderer shows at start-up; the
# viewer can also change the crop live.
DEFAULT_CROP = {
    "rd_dino": (110, 0, 100, 70),
    "rd_obstacles": (BORDER, 0, SCREEN_WIDTH - BORDER, 100),
    "rd_horizon_generator": (BORDER, 24, SCREEN_WIDTH - BORDER, 30),
    "rd_sky": (BORDER, 30, SCREEN_WIDTH - BORDER, 180),
    "rd_score": (SC_ORIGIN_X - 5, SC_ORIGIN_Y - 4, 145, 20),
    "rd_overlay": (260, 85, 240, 85),
}

# One entry per renderer. "window" gives the world rectangle (x0, y0, w, h) to
# sample, which may follow the variables; "step" is the default decimation.
MODULES = [
    {
        "name": "rd_dino", "out": "dino_out", "tick": "dino_tick", "step": 1,
        "vars": [
            _enum("state", "game_state", STATE_OPTS, GAME_RUNNING),
            _enum("texture", "texture", TEXTURE_OPTS, TEX_DINO_RUN),
            _int("x", "x", 0, 511, 1, 130, "px"),
            _int("y", "y", 0, 255, 1, 0, "px"),
        ],
        "apply": _apply_dino,
        "window": lambda v: (max(0, v["x"] - 20), max(0, v["y"] - 10), 100, 70),
        "debug": _debug_dino, "reset_check": _reset_dino,
    },
    {
        "name": "rd_obstacles", "out": "obs_out", "tick": "obs_tick", "step": 3,
        "vars": _obs_vars,
        "apply": _apply_obs,
        "window": lambda v: (BORDER, 0, SCREEN_WIDTH - BORDER, 100),
        "debug": _debug_obs, "reset_check": _reset_obs,
    },
    {
        "name": "rd_horizon_generator", "out": "hor_out", "tick": "hor_tick", "step": 1,
        "vars": [_int("speed", "speed", 0, SPEED_MAX, 16, 3 << FRAC, "/64 px/tick")],
        "apply": lambda dut, v: drive(dut, hor_speed=v["speed"]),
        "window": lambda v: (BORDER, 24, SCREEN_WIDTH - BORDER, 30),
        "debug": _debug_hor, "reset_check": _reset_hor,
    },
    {
        "name": "rd_sky", "out": "sky_out", "tick": "sky_tick", "step": 4,
        "vars": [_int("speed", "speed", 0, SPEED_MAX, 16, 3 << FRAC, "/64 px/tick"),
                 _enum("phase", "start phase", SKY_PHASE_OPTS, PH_DAY),
                 _int("level", "night level", 0, LEVEL_MAX, 1, 0, "/255 (dusk/dawn)")],
        "apply": lambda dut, v: drive(dut, sky_speed=v["speed"]),
        "prepare": _prepare_sky,
        "window": lambda v: (BORDER, 30, SCREEN_WIDTH - BORDER, 180),
        "debug": _debug_sky, "reset_check": _reset_sky,
        "night_level": "sky_level",
    },
    {
        "name": "rd_score", "out": "score_out", "tick": None, "step": 1,
        "vars": [_int("score", "score", 0, 16383, 1, 123),
                 _int("hiscore", "hiscore", 0, 16383, 1, 4567)],
        "apply": lambda dut, v: drive(dut, score_val=v["score"], hiscore_val=v["hiscore"]),
        "window": lambda v: (SC_ORIGIN_X - 5, SC_ORIGIN_Y - 4, 145, 20),
        "debug": _debug_score, "reset_check": _reset_none,
    },
    {
        "name": "rd_overlay", "out": "ovl_out", "tick": None, "step": 2,
        "vars": [_enum("state", "game_state", STATE_OPTS, GAME_GAMEOVER)],
        "apply": lambda dut, v: drive(dut, ovl_state=v["state"]),
        "window": lambda v: (260, 85, 240, 85),
        "debug": _debug_ovl, "reset_check": _reset_none,
    },
]


def defaults(m: dict) -> dict:
    return {v["key"]: v["value"] for v in m["vars"]}


def module(name: str) -> dict:
    return next(m for m in MODULES if m["name"] == name)


def public_spec() -> list[dict]:
    """The table without its functions, as sent to the viewer."""
    return [{k: v for k, v in m.items()
             if k in ("name", "vars", "step", "night_level", "tick")}
            | {"has_tick": m["tick"] is not None} for m in MODULES]

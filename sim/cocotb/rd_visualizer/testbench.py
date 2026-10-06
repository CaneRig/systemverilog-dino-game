"""Viewer and regression tests for every rd_* renderer (rd_dino, rd_obstacles,
rd_horizon_generator, rd_sky, rd_score, rd_overlay), all instantiated in one
`dut` wrapper (dut.sv) so a single simulation serves every one of them.

    python3 sim/cocotb/rd_visualizer/run.py             # pygame viewer
    python3 sim/cocotb/rd_visualizer/run.py --no-gui     # headless: every test
    python3 sim/cocotb/rd_visualizer/run.py --no-gui -k test_sky_cycle_model

Headless tests (RD_GUI=0), grouped by renderer:

    all        test_reset_outputs, test_back_to_back_matches_slow,
               test_mid_operation_reset
    rd_dino    test_dino_frame_selection, test_dino_position_boundaries,
               test_dino_random_vs_model
    rd_obstacles
               test_obstacles_empty_and_unknown_ids, test_obstacles_each_type,
               test_obstacles_priority, test_obstacles_random_vs_model,
               test_obstacles_right_of_511_known_issue
    rd_horizon_generator
               test_horizon_scroll_model, test_horizon_matches_tiles,
               test_horizon_covers_visible_width_known_issue
    rd_sky     test_sky_cycle_model, test_sky_day_has_no_night_elements,
               test_sky_night_elements, test_sky_drift_invariants
    rd_score   test_score_corner_values, test_score_random_vs_model
    rd_overlay test_overlay_states, test_overlay_random_vs_model
    sprites    test_sprites_upright, test_dino_ink_is_foreground

Renderers are checked against the texture RTL they are built from (ref_*
instances in dut.sv) and against small Python models of their own logic (see
rdlib.py). Tests named *_known_issue are marked expect_fail: they describe an
RTL bug that exists today, and flip to a failure once it is fixed (remove the
marker then).

The viewer (viewer.py) only renders; it shows every renderer in one window with
editable variables on the left-bottom, debug information on the right.
"""

import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import cocotb
import rdlib
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly

from rdlib import (
    BORDER, CACTI_FRAME, CACTUS_BOX, CLOUD_W, CLOUDS, COLOR_NAMES, DINO_BOX, FG,
    FRAC, GAME_GAMEOVER, GAME_IDLE, GAME_PAUSED, GAME_RUNNING, GAMEOVER_BOX,
    HOR_TILES, HOR_WIDTH, HOR_Y, IDLE, LEVEL_MAX, M16, MODULES, MOON_X, MOON_Y, NONE, OBST_COUNT,
    OBST_OPTS, PAUSED_BOX, PH_DAWN, PH_DAY, PH_DUSK, PH_NIGHT, PTERO_BOX, SC_GLYPH_H,
    SC_BOX_H, SC_BOX_Y0, SC_GLYPH_W, SC_ORIGIN_X, SC_ORIGIN_Y, SCREEN_WIDTH, SCORE_LIMIT, SEED, SKY_CLOUD_Y,
    SKY_NIGHT_TICKS, SKY_SHOW_LEVEL, SKY_SPAWN_JITTER, SKY_SPAWN_X, SKY_STAR_Y,
    SKY_STEP_TICKS, SPEED_MAX, STAR, STAR_W, TEX_CACTUS_LARGE_1, TEX_CACTUS_SMALL_1,
    TEX_DINO_DUCK, TEX_DINO_IDLE, TEX_DINO_IDLE1, TEX_DINO_RUN, TEX_NONE,
    TEX_PTERODACTYL, SkyModel, bbox, check, code, defaults, dino_frame, diff, drive,
    ascii_img, fmt, grid, hor_reset_x, hor_step, images_equal, lanes, module, opaque_count,
    DEFAULT_CROP, pack, probe, render, render_ref, reset, same, scan_frame, scan_region, SCREEN_HEIGHT, score_cell_at, score_cells,
    setup, stream, tick, unpack, val,
)

HERE = Path(__file__).parent
GUI = os.environ.get("RD_GUI", "1") != "0"

# A hang guard, in simulated time (10 ns per clock), not wall time.
SIM_LIMIT_US = 20_000


def seeded(name: str) -> str:
    return f"{name} (seed {SEED})"


def mod_apply(dut, name: str, **over) -> dict:
    """Apply a renderer's default variables (plus overrides) to the DUT."""
    m = module(name)
    v = defaults(m) | over
    m["apply"](dut, v)
    return v


# --------------------------------------------------------------------------- #
# Tests across every renderer
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_reset_outputs(dut):
    """In reset every renderer outputs not-valid and transparent; once released
    the output is valid again and the renderer's own state is back to reset."""
    if GUI:
        return
    await setup(dut)
    for m in MODULES:
        out = m["out"]
        m["apply"](dut, defaults(m))
        if m["tick"]:
            await tick(dut, m["tick"], 40)  # leave state behind to be reset

        await FallingEdge(dut.clk)
        dut.rst.value = 1
        await ClockCycles(dut.clk, 2)
        await FallingEdge(dut.clk)
        valid, trnsp, _ = unpack(val(getattr(dut, out), out))
        check(f"{out} valid", valid, 0, f"{m['name']} held in reset")
        check(f"{out} trnsp", trnsp, 1, f"{m['name']} held in reset")

        dut.rst.value = 0
        await ClockCycles(dut.clk, 3)
        await FallingEdge(dut.clk)
        valid, _, _ = unpack(val(getattr(dut, out), out))
        check(f"{out} valid", valid, 1, f"{m['name']} 3 clocks after reset released")
        await m["reset_check"](dut)
        dut._log.info("  [%s] reset ok", m["name"])


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_back_to_back_matches_slow(dut):
    """Streaming one pixel per clock (no idle cycles) gives the same pixels as
    holding each one for several clocks, for every renderer."""
    if GUI:
        return
    await setup(dut)
    for m in MODULES:
        v = mod_apply(dut, m["name"])
        if m["tick"]:
            await tick(dut, m["tick"], 20)
        win = m["window"](v)
        xs, ys, pts = grid(*win, 4)
        fast = await stream(dut, m["out"], pts)
        for i in random.sample(range(len(pts)), 30):
            x, y = pts[i]
            slow = await probe(dut, m["out"], x, y)
            assert same(fast[i], slow), (
                f"{m['name']} at ({x},{y}): streamed {fmt(fast[i])}, held {fmt(slow)} "
                f"({seeded('vars=' + str(v))})"
            )
        dut._log.info("  [%s] %d streamed pixels agree with held ones", m["name"], len(pts))


@cocotb.test(timeout_time=SIM_LIMIT_US * 40, timeout_unit="us")
async def test_scanner_matches_pixel_reads(dut):
    """The in-simulator full-screen scan (what the viewer shows) equals reading
    the same pixels one at a time, for every renderer, and its tick pulses once
    per frame at the first pixel."""
    if GUI:
        return
    await setup(dut)
    for idx, m in enumerate(MODULES):
        v = mod_apply(dut, m["name"])
        win = m["window"](v)
        t0 = time.perf_counter()
        frame = await scan_frame(dut, idx, 0)
        scan_s = time.perf_counter() - t0
        ref = await render(dut, m["out"], win, 1)
        x0, y0, w, h = win
        for r in range(h):
            y = y0 + h - 1 - r
            got = frame[SCREEN_HEIGHT - 1 - y][x0:x0 + w]
            assert all(same(a, b) for a, b in zip(got, ref[r])), (
                f"{m['name']}: scan differs from per-pixel reads on y={y}: "
                f"{diff([got], [ref[r]], (x0, y, w, 1))}"
            )
        # a cropped scan, and a frame scanned in two bands, equal the same pixels of the full frame
        sub = (x0 + 3, y0 + 2, max(1, w // 2), max(1, h // 2))
        part = await scan_region(dut, idx, sub, 0)
        for r, row in enumerate(part):
            y = sub[1] + sub[3] - 1 - r
            full = frame[SCREEN_HEIGHT - 1 - y][sub[0]:sub[0] + sub[2]]
            assert all(same(a, b) for a, b in zip(row, full)), f"{m['name']}: cropped scan differs on y={y}"
        top = await scan_region(dut, idx, (x0, y0 + h // 2, w, h - h // 2), 0)
        bottom = await scan_region(dut, idx, (x0, y0, w, h // 2), 0, cont=True)
        assert all(same(a, b) for ra, rb in zip(top + bottom, ref) for a, b in zip(ra, rb)), (
            f"{m['name']}: a frame scanned in two bands differs from the per-pixel reads")
        dut._log.info("  [%s] full-screen scan (%.1f s) matches %dx%d per-pixel reads; crop and bands too",
                      m["name"], scan_s, w, h)
    # tick: one pulse per frame at period >= frame size, none when period = 0
    await reset(dut)
    mod_apply(dut, "rd_dino")
    await scan_frame(dut, 0, SCREEN_WIDTH * SCREEN_HEIGHT)
    check("dino tick counter after one frame", val(dut.dino_dbg_ticks, "dino_dbg_ticks"), 1)
    await scan_frame(dut, 0, 0)
    check("dino tick counter after a paused frame", val(dut.dino_dbg_ticks, "dino_dbg_ticks"), 1)
    await scan_frame(dut, 0, 50_000)
    check("dino tick counter after a 50000-clock period", val(dut.dino_dbg_ticks, "dino_dbg_ticks"), 5)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_mid_operation_reset(dut):
    """Reset in the middle of operation returns every renderer to exactly the
    picture it drew straight after power-up."""
    if GUI:
        return
    await setup(dut)
    for m in MODULES:
        v = mod_apply(dut, m["name"])
        win = m["window"](v)
        before = await render(dut, m["out"], win, 5)
        if m["tick"]:
            await tick(dut, m["tick"], 150)
            mid = await render(dut, m["out"], win, 5)
            dut._log.info("  [%s] picture changed while running: %s", m["name"],
                          not images_equal(before, mid))
        await reset(dut, 1)  # a single clock of reset is enough
        await m["reset_check"](dut)
        after = await render(dut, m["out"], win, 5)
        assert images_equal(before, after), (
            f"{m['name']}: picture after a mid-operation reset differs from the "
            f"power-up picture: {diff(before, after, win, 5)} (vars={v})"
        )
        dut._log.info("  [%s] mid-operation reset ok", m["name"])


# --------------------------------------------------------------------------- #
# rd_dino
# --------------------------------------------------------------------------- #

def dino_window(x: int, y: int, step: int = 1):
    return (max(0, x - 2), max(0, y - 2), DINO_BOX[0] + 4, DINO_BOX[1] + 4)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_dino_frame_selection(dut):
    """Every game state / texture / animation-timer combination draws the dino
    frame the selection rules call for (compared to tex_dino pixel by pixel)."""
    if GUI:
        return
    await setup(dut)
    x, y = 130, 20
    win = dino_window(x, y)
    seen: dict[int, list] = {}
    nticks = 0
    for target in (0, 32, 64, 96):            # leg_tick = bit 5, blink_tick = bit 6
        await tick(dut, "dino_tick", target - nticks)
        nticks = target
        for state in (GAME_IDLE, GAME_RUNNING, GAME_GAMEOVER, GAME_PAUSED):
            for tex in (TEX_DINO_RUN, TEX_DINO_DUCK, TEX_DINO_IDLE, TEX_DINO_IDLE1):
                ctx = f"state={state} texture={tex} ticks={nticks}"
                mod_apply(dut, "rd_dino", state=state, texture=tex, x=x, y=y)
                exp = dino_frame(state, tex, nticks)
                drive(dut, ref_tx=x << FRAC, ref_ty=y << FRAC, ref_frame=exp)
                await ClockCycles(dut.clk, 2)
                check("dbg frame", val(dut.dino_dbg_frame, "dino_dbg_frame"), exp, ctx)
                got, ref = await render(dut, ("dino_out", "ref_dino"), win, 2)
                assert images_equal(got, ref), (
                    f"rd_dino drew something other than frame {exp} ({ctx}): "
                    f"{diff(got, ref, win, 2)}"
                )
                n = opaque_count(ref)
                assert n > 0, f"reference frame {exp} is blank ({ctx}) -- vacuous check"
                seen.setdefault(exp, ref)
    distinct = {json.dumps([[p[1:] if not p[1] else (1,) for p in r] for r in img]) for img in seen.values()}
    dut._log.info("frames exercised: %s; distinct images: %d", sorted(seen), len(distinct))
    assert len(seen) == 7, f"only frames {sorted(seen)} were selected, expected all 7"
    assert len(distinct) >= 4, "the dino frames look identical -- the comparison proves nothing"


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_dino_position_boundaries(dut):
    """The dino draws correctly in the corners and at the largest x the texture
    controller can hold (511)."""
    if GUI:
        return
    await setup(dut)
    for x, y in [(0, 0), (1, 0), (0, 255), (130, 255), (461, 0), (511, 0), (511, 255)]:
        mod_apply(dut, "rd_dino", x=x, y=y)
        win = dino_window(x, y)
        exp = dino_frame(GAME_RUNNING, TEX_DINO_RUN, 0)
        drive(dut, ref_tx=x << FRAC, ref_ty=y << FRAC, ref_frame=exp)
        await ClockCycles(dut.clk, 2)
        got, ref = await render(dut, ("dino_out", "ref_dino"), win)
        assert images_equal(got, ref), (
            f"rd_dino at ({x},{y}) differs from tex_dino: {diff(got, ref, win)}"
        )
        n = opaque_count(got)
        assert n > 0, f"rd_dino at ({x},{y}) drew nothing"
        dut._log.info("  dino at (%3d,%3d): %d opaque pixels, match", x, y, n)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_dino_random_vs_model(dut):
    """Random states, textures, positions and tick bursts, checked against the
    frame-selection model and tex_dino."""
    if GUI:
        return
    await setup(dut)
    nticks = 0
    opaque_seen = 0
    for i in range(600):
        state = random.randrange(4)
        tex = random.choice([TEX_DINO_RUN, TEX_DINO_DUCK, TEX_DINO_IDLE, TEX_DINO_IDLE1,
                             random.randrange(32)])
        x, y = random.randrange(0, 500), random.randrange(0, 200)
        burst = random.choice([0, 0, 1, 7, 33])
        if burst:
            await tick(dut, "dino_tick", burst)
            nticks = (nticks + burst) & 0x3FF
        ctx = (f"iteration {i}, state={state} texture={tex} pos=({x},{y}) "
               f"ticks={nticks}, seed {SEED}")
        mod_apply(dut, "rd_dino", state=state, texture=tex, x=x, y=y)
        exp = dino_frame(state, tex, nticks)
        drive(dut, ref_tx=x << FRAC, ref_ty=y << FRAC, ref_frame=exp)
        await ClockCycles(dut.clk, 1)
        check("tick counter", val(dut.dino_dbg_ticks, "dino_dbg_ticks"), nticks, ctx)
        check("dbg frame", val(dut.dino_dbg_frame, "dino_dbg_frame"), exp, ctx)
        pts = [(x + random.randrange(-3, DINO_BOX[0] + 3), y + random.randrange(-3, DINO_BOX[1] + 3))
               for _ in range(6)]
        pts = [(max(0, px), max(0, py)) for px, py in pts]
        await ClockCycles(dut.clk, 1)
        res = await stream(dut, ("dino_out", "ref_dino"), pts)
        for (px, py), (got, ref) in zip(pts, res):
            assert same(got, ref), (
                f"rd_dino at ({px},{py}): drew {fmt(got)}, tex_dino frame {exp} "
                f"has {fmt(ref)} ({ctx})"
            )
            opaque_seen += not ref[1]
    assert opaque_seen > 100, f"only {opaque_seen} opaque samples -- the random test is nearly vacuous"
    dut._log.info("600 iterations ok (%d opaque samples compared)", opaque_seen)


# --------------------------------------------------------------------------- #
# rd_obstacles
# --------------------------------------------------------------------------- #

def obs_ref(tex: int, wing: int):
    """(reference output, frame) for an obstacle texture id, or None."""
    if tex in CACTI_FRAME:
        return "ref_cacti", CACTI_FRAME[tex]
    if tex == TEX_PTERODACTYL:
        return "ref_ptero", wing
    return None


def obs_box(tex: int):
    return PTERO_BOX if tex == TEX_PTERODACTYL else CACTUS_BOX


def slot_vars(slots: dict[int, tuple[int, int, int]]) -> dict:
    """{slot: (type, x, y)} -> variables, every other slot empty."""
    v = {}
    for i in range(OBST_COUNT):
        t, x, y = slots.get(i, (TEX_NONE, 0, 10))
        v |= {f"s{i}_type": t, f"s{i}_x": x, f"s{i}_y": y}
    return v


async def obs_expected(dut, slots: dict, wing: int, x: int, y: int):
    """What the merge of the slots should give at (x, y), from tex_cacti and
    tex_ptero: the lowest-numbered opaque slot wins."""
    drive(dut, px=x, py=y)
    waited = False
    for i in sorted(slots):
        t, sx, sy = slots[i]
        r = obs_ref(t, wing)
        if r is None:
            continue
        port, frame = r
        drive(dut, ref_tx=(sx << FRAC) & M16, ref_ty=(sy << FRAC) & M16, ref_frame=frame)
        await FallingEdge(dut.clk)
        waited = True
        px = unpack(val(getattr(dut, port), port))
        if not px[1]:
            return px
    if not waited:                             # nothing to look up; still let the DUT settle
        await FallingEdge(dut.clk)
    return (1, 1, NONE)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_obstacles_empty_and_unknown_ids(dut):
    """No obstacle, or a texture id that is not a cactus/pterodactyl, draws
    nothing anywhere."""
    if GUI:
        return
    await setup(dut)
    win = module("rd_obstacles")["window"]({})
    mod_apply(dut, "rd_obstacles", **slot_vars({}))
    img = await render(dut, "obs_out", win, 3)
    check("opaque pixels with all slots empty", opaque_count(img), 0)
    for tex in (0, 1, 2, 3, 10, 11, 15, 30):
        mod_apply(dut, "rd_obstacles", **slot_vars({0: (tex, 200, 10)}))
        img = await render(dut, "obs_out", (196, 6, 60, 56), 2)
        check("opaque pixels", opaque_count(img), 0, f"slot 0 holds texture id {tex}")
    dut._log.info("empty slots and ids 0-3, 10, 11, 15, 30 draw nothing")


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_obstacles_each_type(dut):
    """Every obstacle type, in the first and the last slot, draws exactly its
    texture; the pterodactyl flaps between its two frames."""
    if GUI:
        return
    await setup(dut)
    origin = (200, 10)
    wing_images = {}
    for wing, ticks in ((0, 0), (1, 16)):
        if ticks:
            await tick(dut, "obs_tick", ticks)
        check("wing_tick", val(dut.obs_dbg_wing, "obs_dbg_wing"), wing, f"after {ticks} ticks")
        for opt_name, tex in OBST_OPTS:
            if tex == TEX_NONE:
                continue
            ref, frame = obs_ref(tex, wing)
            box = obs_box(tex)
            win = (origin[0] - 2, origin[1] - 2, box[0] + 4, box[1] + 4)
            for slot in (0, OBST_COUNT - 1):
                mod_apply(dut, "rd_obstacles", **slot_vars({slot: (tex, *origin)}))
                drive(dut, ref_tx=origin[0] << FRAC, ref_ty=origin[1] << FRAC, ref_frame=frame)
                await ClockCycles(dut.clk, 2)
                got, exp = await render(dut, ("obs_out", ref), win)
                assert images_equal(got, exp), (
                    f"{opt_name} in slot {slot} (wing {wing}) differs from {ref} frame "
                    f"{frame}: {diff(got, exp, win)}"
                )
                n = opaque_count(got)
                assert n > 0, f"{opt_name} in slot {slot} drew nothing"
            if tex == TEX_PTERODACTYL:
                wing_images[wing] = got
    assert not images_equal(wing_images[0], wing_images[1]), (
        "the pterodactyl looks the same on both wing frames"
    )
    dut._log.info("all %d obstacle types ok in slots 0 and %d; wings differ",
                  len(OBST_OPTS) - 1, OBST_COUNT - 1)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_obstacles_priority(dut):
    """Overlapping obstacles merge to the first opaque slot's pixel. All slots
    share one colour, so which slot wins is only observable where a winning
    pixel is opaque-NONE; mostly this checks the union of the sprites."""
    if GUI:
        return
    await setup(dut)
    slots = {0: (TEX_CACTUS_LARGE_1, 200, 10), 1: (TEX_PTERODACTYL, 215, 20),
             2: (TEX_CACTUS_SMALL_1, 205, 5)}
    mod_apply(dut, "rd_obstacles", **slot_vars(slots))
    win = (196, 2, 70, 62)
    xs, ys, pts = grid(*win, 2)
    wing = val(dut.obs_dbg_wing, "obs_dbg_wing")
    overlap = 0
    for x, y in pts:
        exp = await obs_expected(dut, slots, wing, x, y)
        got = unpack(val(dut.obs_out, "obs_out"))
        assert same(got, exp), f"({x},{y}): drew {fmt(got)}, merge of the slots gives {fmt(exp)}"
        overlap += not exp[1]
    assert overlap > 0, "no opaque pixels in the overlap window -- vacuous"
    dut._log.info("%d overlapping-window pixels merged correctly", len(pts))


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_obstacles_random_vs_model(dut):
    """Random slot contents, positions and wing phases against the merge of
    tex_cacti / tex_ptero, sampled around the obstacles."""
    if GUI:
        return
    await setup(dut)
    ticks = 0
    hits = 0
    for i in range(500):
        slots = {}
        for s in range(OBST_COUNT):
            tex = random.choice([t for _, t in OBST_OPTS] + [TEX_NONE, random.randrange(32)])
            slots[s] = (tex, random.randrange(0, 500), random.randrange(0, 60))
        burst = random.choice([0, 0, 5, 16])
        if burst:
            await tick(dut, "obs_tick", burst)
            ticks = (ticks + burst) & 0x3FF
        mod_apply(dut, "rd_obstacles", **slot_vars(slots))
        wing = (ticks >> 4) & 1
        ctx = f"iteration {i}, slots={slots}, ticks={ticks}, seed {SEED}"
        check("tick counter", val(dut.obs_dbg_ticks, "obs_dbg_ticks"), ticks, ctx)
        check("wing_tick", val(dut.obs_dbg_wing, "obs_dbg_wing"), wing, ctx)
        for _ in range(5):
            t, sx, sy = slots[random.randrange(OBST_COUNT)]
            bw, bh = obs_box(t)
            x = max(0, sx + random.randrange(-3, bw + 3))
            y = max(0, sy + random.randrange(-3, bh + 3))
            exp = await obs_expected(dut, slots, wing, x, y)
            got = unpack(val(dut.obs_out, "obs_out"))
            assert same(got, exp), f"at ({x},{y}): drew {fmt(got)}, expected {fmt(exp)} ({ctx})"
            hits += not exp[1]
    assert hits > 200, f"only {hits} opaque samples -- the random test is nearly vacuous"
    dut._log.info("500 iterations ok (%d opaque samples compared)", hits)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us", expect_fail=not GUI)
async def test_obstacles_right_of_511_known_issue(dut):
    """KNOWN RTL ISSUE: an obstacle whose x is above 511 is not drawn, although
    obsticle_generator spawns them at x = 632. texture_controller reads the
    texture x as a signed value with a 10-bit integer part, so 512..1023 wraps
    to -512..-1. Expected to fail until texture_controller is fixed."""
    if GUI:
        return
    await setup(dut)
    for x in (512, 560, 600):
        mod_apply(dut, "rd_obstacles", **slot_vars({0: (TEX_CACTUS_LARGE_1, x, 10)}))
        img = await render(dut, "obs_out", (x, 10, CACTUS_BOX[0], CACTUS_BOX[1]))
        n = opaque_count(img)
        assert n > 0, f"obstacle at x={x} (inside the {SCREEN_WIDTH}px world) drew no pixels"


# --------------------------------------------------------------------------- #
# rd_horizon_generator
# --------------------------------------------------------------------------- #

def hor_state(dut):
    xs = lanes(val(dut.hor_dbg_x, "hor_dbg_x"), HOR_TILES)
    ids = lanes(val(dut.hor_dbg_id, "hor_dbg_id"), HOR_TILES, 2)
    return xs, ids


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_horizon_scroll_model(dut):
    """Tile positions follow the scroll/wrap model every tick at speeds from 0
    to the maximum, and a tile's variation only changes when it wraps."""
    if GUI:
        return
    await setup(dut)
    xs, ids = hor_state(dut)
    check("reset positions", xs, hor_reset_x(), "after reset")
    speeds = [0, 1, 64, 3 << FRAC, SPEED_MAX, 640, 17]
    draws = [0, 0, 0, 0]
    wraps = 0
    for n in range(800):
        speed = speeds[(n // 100) % len(speeds)] if n < 700 else random.randrange(0, SPEED_MAX + 1)
        drive(dut, hor_speed=speed)
        exp_x, wrapped = hor_step(xs, speed)
        await tick(dut, "hor_tick")
        new_x, new_ids = hor_state(dut)
        ctx = f"tick {n}, speed {speed}, seed {SEED}"
        check("tile x", new_x, exp_x, ctx)
        for i in range(HOR_TILES):
            if wrapped[i]:
                wraps += 1
                draws[new_ids[i]] += 1
            else:
                check(f"tile {i} variation", new_ids[i], ids[i], f"{ctx} (no wrap)")
        xs, ids = new_x, new_ids
    dut._log.info("800 ticks ok; %d wraps; variation draws %s", wraps, draws)
    assert wraps >= 30, f"only {wraps} wraps -- scroll test too short"
    assert sum(1 for d in draws if d) >= 3, f"variations drawn {draws}: the random draw looks stuck"
    assert draws[0] == max(draws), f"flat ground should be the most likely variation, got {draws}"


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_horizon_matches_tiles(dut):
    """The horizon shows each tile where the model says it is: random pixels
    equal the first opaque of the nine tex_horizon tiles."""
    if GUI:
        return
    await setup(dut)
    drive(dut, hor_speed=300)
    await tick(dut, "hor_tick", 250)           # scrolled, with a mix of variations
    xs, ids = hor_state(dut)
    # rows where any variation has ground, so the samples land on something
    rows = set()
    for var in range(4):
        img = await render_ref(dut, "ref_horizon", (200, HOR_Y), var, (200, HOR_Y - 4, HOR_WIDTH, 30))
        rows |= {HOR_Y - 4 + 29 - r for r, row in enumerate(img) for p in row if not p[1]}
    assert rows, "tex_horizon has no opaque rows -- vacuous"
    rows = sorted(rows)
    opaque = 0
    for i in range(1000):
        x = random.randrange(BORDER, SCREEN_WIDTH)
        y = random.choice(rows + [HOR_Y - 8, HOR_Y + 28])
        drive(dut, px=x, py=y)
        exp = (1, 1, NONE)
        for t in range(HOR_TILES):
            drive(dut, ref_tx=xs[t], ref_ty=HOR_Y << FRAC, ref_frame=ids[t])
            await FallingEdge(dut.clk)
            await FallingEdge(dut.clk)
            px = unpack(val(dut.ref_horizon, "ref_horizon"))
            if not px[1]:
                exp = px
                break
        got = unpack(val(dut.hor_out, "hor_out"))
        assert same(got, exp), (
            f"at ({x},{y}): drew {fmt(got)}, tiles give {fmt(exp)} (tiles x={xs}, ids={ids})"
        )
        opaque += not exp[1]
    assert opaque > 40, f"only {opaque} opaque samples -- vacuous"
    dut._log.info("1000 pixels agree with the tiles (%d opaque)", opaque)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us", expect_fail=not GUI)
async def test_horizon_covers_visible_width_known_issue(dut):
    """KNOWN RTL ISSUE: straight after reset the flat ground should reach every
    visible column (x = 120..631), but the part right of x = 511 is missing:
    tiles there have a texture x above 511, which texture_controller reads as
    negative. Expected to fail until texture_controller is fixed."""
    if GUI:
        return
    await setup(dut)
    win = (BORDER, HOR_Y - 6, SCREEN_WIDTH - BORDER, 40)
    img = await render(dut, "hor_out", win)
    blank = [win[0] + c for c in range(win[2]) if all(img[r][c][1] for r in range(len(img)))]
    assert not blank, (
        f"{len(blank)} of {win[2]} visible columns have no ground: x = {blank[0]}..{blank[-1]}"
    )


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_horizon_ground_is_visible(dut):
    """The ground line (tex_ground, rows GROUND_Y .. GROUND_Y + 4 below the horizon tiles) shows up
    in the output. Exposes an RTL bug while rd_horizon_generator sets o_trnsp to 1 for an opaque
    ground pixel (`o_trnsp = '1`), which makes the ground invisible."""
    if GUI:
        return
    await setup(dut)
    drive(dut, hor_speed=0)
    win = (BORDER, 21, 300, 7)                       # GROUND_Y = HORIZON_Y - GROUND_H - 3 = 22
    img = await render(dut, "hor_out", win)
    n = opaque_count(img)
    assert n > 0, f"no opaque pixel in the ground rows {win[1]}..{win[1] + win[3] - 1} of {win[2]} columns"


# --------------------------------------------------------------------------- #
# rd_sky
# --------------------------------------------------------------------------- #

def sky_state(dut):
    return {
        "phase": val(dut.sky_dbg_phase, "sky_dbg_phase"),
        "timer": val(dut.sky_dbg_timer, "sky_dbg_timer"),
        "level": val(dut.sky_level, "sky_level"),
        "moon": val(dut.sky_dbg_moon, "sky_dbg_moon"),
        "daytime": val(dut.sky_daytime, "sky_daytime"),
    }


def sky_elements(dut):
    cx = lanes(val(dut.sky_dbg_cloud_x, "sky_dbg_cloud_x"), CLOUDS)
    cy = lanes(val(dut.sky_dbg_cloud_y, "sky_dbg_cloud_y"), CLOUDS)
    sx = lanes(val(dut.sky_dbg_star_x, "sky_dbg_star_x"), 5)
    sy = lanes(val(dut.sky_dbg_star_y, "sky_dbg_star_y"), 5)
    return cx, cy, sx, sy


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sky_cycle_model(dut):
    """The day/night cycle matches the model on every tick for a full cycle
    and a bit more, and the night level never moves by more than one step."""
    if GUI:
        return
    await setup(dut)
    model = SkyModel()
    total = model.ticks_to(PH_DAY) if False else (
        SkyModel().ticks_to(PH_DAWN) + 2 * SKY_STEP_TICKS * LEVEL_MAX + 60)
    prev_level = 0
    changes = []
    last_phase = PH_DAY
    for n in range(1, total + 1):
        await tick(dut, "sky_tick")
        model.tick()
        got = sky_state(dut)
        exp = {"phase": model.phase, "timer": model.timer, "level": model.level,
               "moon": model.moon, "daytime": model.daytime}
        assert got == exp, f"tick {n}: got {got}, expected {exp} (seed {SEED})"
        assert abs(got["level"] - prev_level) <= 1, (
            f"tick {n}: night level jumped {prev_level} -> {got['level']}"
        )
        prev_level = got["level"]
        if got["phase"] != last_phase:
            changes.append((n, got["phase"], got["level"]))
            last_phase = got["phase"]
    names = ["DAY", "DUSK", "NIGHT", "DAWN"]
    dut._log.info("phase changes: %s",
                  ", ".join(f"{names[p]}@tick{n}(level {lv})" for n, p, lv in changes))
    seq = [p for _, p, _ in changes]
    assert seq[:4] == [PH_DUSK, PH_NIGHT, PH_DAWN, PH_DAY], f"phase order was {seq}"
    assert any(l == LEVEL_MAX for _, p, l in changes if p == PH_NIGHT), "never reached full night"
    assert got["moon"] >= 1, "the moon phase never advanced"


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sky_day_has_no_night_elements(dut):
    """In full daylight no star or moon pixel is drawn, and the clouds are
    exactly tex_cloud at their positions."""
    if GUI:
        return
    await setup(dut)
    drive(dut, sky_speed=0)                    # hold everything still
    cx, cy, sx, sy = sky_elements(dut)
    for i in range(5):
        win = (sx[i] >> FRAC, sy[i] >> FRAC, STAR_W, STAR_W)
        img = await render(dut, "sky_out", win)
        check("opaque pixels in a star box", opaque_count(img), 0, f"star {i} at day")
    img = await render(dut, "sky_out", (MOON_X, MOON_Y, 40, 40))
    check("opaque pixels in the moon box", opaque_count(img), 0, "moon at day")
    drawn = 0
    for i in range(CLOUDS):
        win = (cx[i] >> FRAC, cy[i] >> FRAC, CLOUD_W, 13)
        got, ref = await render_ref_pair(dut, "sky_out", "ref_cloud", (cx[i], cy[i]), 0, win)
        assert images_equal([[(1, p[1], FG if not p[1] else 0) for p in r] for r in got],
                            [[(1, p[1], FG if not p[1] else 0) for p in r] for r in ref]), (
            f"cloud {i} differs from tex_cloud: {diff(got, ref, win)}"
        )
        for row in got:
            for p in row:
                assert p[1] or p[2] == FG, f"cloud {i} pixel has colour {COLOR_NAMES[p[2]]}, expected FG"
        drawn += opaque_count(got)
    assert drawn > 0, "no cloud pixels at all -- vacuous"
    dut._log.info("no stars or moon at day; %d cloud pixels match tex_cloud", drawn)


async def render_ref_pair(dut, out: str, ref: str, raw_origin, frame: int, win):
    """Render the DUT and a reference texture whose origin is a raw fixed-point
    pair, in one pass. Returns (dut image, reference image)."""
    drive(dut, ref_tx=raw_origin[0], ref_ty=raw_origin[1], ref_frame=frame)
    await ClockCycles(dut.clk, 2)
    return await render(dut, (out, ref), win)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sky_night_elements(dut):
    """At full night the moon (current phase) and the stars appear, and the
    moon matches tex_moon."""
    if GUI:
        return
    await setup(dut)
    drive(dut, sky_speed=0)
    await tick(dut, "sky_tick", SkyModel().ticks_to(PH_NIGHT))
    st = sky_state(dut)
    check("night level", st["level"], LEVEL_MAX, "at the start of NIGHT")
    check("o_daytime", st["daytime"], 0, "at night (0 = NIGHT)")
    assert st["level"] >= SKY_SHOW_LEVEL

    # moon: opacity equals tex_moon, drawn in the moon colour
    win = (MOON_X, MOON_Y, 40, 40)
    got, ref = await render_ref_pair(dut, "sky_out", "ref_moon",
                                     (MOON_X << FRAC, MOON_Y << FRAC), st["moon"], win)
    assert [[p[1] for p in r] for r in got] == [[p[1] for p in r] for r in ref], (
        f"moon phase {st['moon']} differs from tex_moon: {diff(got, ref, win)}"
    )
    assert all(p[1] or p[2] == FG for r in got for p in r), "moon pixels are not the moon colour (FG)"
    assert opaque_count(got) > 0, "no moon pixels at night"

    # stars: every visible star shows STAR-coloured pixels in one of its frames
    _, _, sx, sy = sky_elements(dut)
    shown = 0
    for i in range(5):
        x, y = sx[i] >> FRAC, sy[i] >> FRAC
        img = await render(dut, "sky_out", (x, y, STAR_W, STAR_W))
        colours = {p[2] for r in img for p in r if not p[1]}
        if x <= 511:                           # right of that: see the known-issue tests
            assert colours, f"star {i} at ({x},{y}) drew nothing at night"
            check("star colours", colours, {STAR}, f"star {i}")
            shown += 1
    assert shown >= 3, f"only {shown} stars visible"
    dut._log.info("moon phase %d matches tex_moon; %d stars drawn in STAR colour", st["moon"], shown)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sky_drift_invariants(dut):
    """Clouds and stars drift left at their fraction of the ground speed and,
    when fully past the left border, come back past the right edge at a random
    height. Checked every tick at speeds from 0 to the maximum."""
    if GUI:
        return
    await setup(dut)
    cx, cy, sx, sy = sky_elements(dut)
    border = BORDER << FRAC
    wraps = {"cloud": 0, "star": 0}
    speeds = [0, 64, 3 << FRAC, SPEED_MAX, 1000]
    for n in range(700):
        speed = speeds[(n // 140) % len(speeds)]
        drive(dut, sky_speed=speed)
        await tick(dut, "sky_tick")
        ncx, ncy, nsx, nsy = sky_elements(dut)
        for kind, old_x, old_y, new_x, new_y, width, shift, yr in (
            ("cloud", cx, cy, ncx, ncy, CLOUD_W, 2, SKY_CLOUD_Y),
            ("star", sx, sy, nsx, nsy, STAR_W, 4, SKY_STAR_Y),
        ):
            for i in range(len(old_x)):
                ctx = f"{kind} {i}, tick {n}, speed {speed}, seed {SEED}"
                if ((old_x[i] + (width << FRAC)) & M16) <= border:
                    wraps[kind] += 1
                    lo = SKY_SPAWN_X << FRAC
                    hi = (SKY_SPAWN_X + SKY_SPAWN_JITTER - 1) << FRAC
                    assert lo <= new_x[i] <= hi and new_x[i] % 64 == 0, (
                        f"{ctx}: respawned at x={new_x[i] / 64}, expected "
                        f"{SKY_SPAWN_X}..{SKY_SPAWN_X + SKY_SPAWN_JITTER - 1}")
                    assert (yr[0] << FRAC) <= new_y[i] <= ((yr[1] - 1) << FRAC) and new_y[i] % 64 == 0, (
                        f"{ctx}: respawned at y={new_y[i] / 64}, expected {yr[0]}..{yr[1] - 1}")
                else:
                    check("x", new_x[i], (old_x[i] - (speed >> shift)) & M16, ctx)
                    check("y", new_y[i], old_y[i], ctx)
        cx, cy, sx, sy = ncx, ncy, nsx, nsy
    dut._log.info("700 ticks ok; respawns: %s", wraps)
    assert wraps["cloud"] >= 3 and wraps["star"] >= 3, f"too few respawns to be meaningful: {wraps}"


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sky_drift_matches_model(dut):
    """Every cloud / star position, on every tick, equals a Python model with the same LCG: the
    respawn x / y come from the generator state of the previous tick (the registered respawn values
    and "gone" flags of rd_sky are never stale), at speeds that force many respawns."""
    if GUI:
        return
    await setup(dut)
    M = rdlib
    seed = 0x5CA1AB1E
    clouds, stars = M.sky_reset_elements()
    cloud = [(x << FRAC, y << FRAC) for x, y in clouds]
    star = [(x << FRAC, y << FRAC) for x, y in stars]
    border = M.BORDER << FRAC
    respawns = 0

    def rand_y(r, idx, lo, rng):
        return (lo + (r + idx * 53) % rng) << FRAC

    def rand_x(r, idx):
        return (M.SKY_SPAWN_X + (r + idx * 29) % M.SKY_SPAWN_JITTER) << FRAC

    speeds = [SPEED_MAX, 1000, SPEED_MAX, 3 << FRAC]
    for n in range(500):
        speed = speeds[(n // 125) % len(speeds)]
        drive(dut, sky_speed=speed)
        rx, ry = (seed >> 16) & 0xFF, (seed >> 24) & 0xFF
        for i, (x, y) in enumerate(cloud):
            if ((x + (M.CLOUD_W << FRAC)) & M16) <= border:
                cloud[i] = (rand_x(rx, i), rand_y(ry, i, M.SKY_CLOUD_Y[0], M.SKY_CLOUD_Y[1] - M.SKY_CLOUD_Y[0]))
                respawns += 1
            else:
                cloud[i] = ((x - (speed >> 2)) & M16, y)
        for i, (x, y) in enumerate(star):
            if ((x + (M.STAR_W << FRAC)) & M16) <= border:
                star[i] = (rand_x(rx, i), rand_y(ry, i, M.SKY_STAR_Y[0], M.SKY_STAR_Y[1] - M.SKY_STAR_Y[0]))
                respawns += 1
            else:
                star[i] = ((x - (speed >> 4)) & M16, y)
        seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
        await tick(dut, "sky_tick")
        cx, cy, sx, sy = sky_elements(dut)
        ctx = f"tick {n}, speed {speed}, seed {SEED}"
        check("clouds", list(zip(cx, cy)), cloud, ctx)
        check("stars", list(zip(sx, sy)), star, ctx)
    assert respawns >= 8, f"only {respawns} respawns -- the test is vacuous"
    dut._log.info("500 ticks, %d respawns, all positions match the model", respawns)


# --------------------------------------------------------------------------- #
# Clock / event synchronisation of the tick-driven renderers
# --------------------------------------------------------------------------- #

TICK_PROBES = {
    # renderer: (tick port, state probe, drive that makes every tick change the state)
    "rd_dino":              ("dino_tick", lambda d: val(d.dino_dbg_ticks, "dino_dbg_ticks"),
                             {"dino_state": GAME_RUNNING, "dino_tex": TEX_DINO_RUN}),
    "rd_obstacles":         ("obs_tick", lambda d: val(d.obs_dbg_ticks, "obs_dbg_ticks"), {}),
    "rd_horizon_generator": ("hor_tick", lambda d: val(d.hor_dbg_x, "hor_dbg_x"), {"hor_speed": 3 << FRAC}),
    "rd_sky":               ("sky_tick", lambda d: (val(d.sky_dbg_timer, "sky_dbg_timer"),
                                                    val(d.sky_dbg_cloud_x, "sky_dbg_cloud_x")),
                             {"sky_speed": 3 << FRAC}),
}


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_tick_event_timing(dut):
    """For every tick-driven renderer a one-clock i_tick changes the state at the very next clock
    edge (not in the clock where it is raised, not later) exactly once, and nothing moves
    without a tick."""
    if GUI:
        return
    await setup(dut)
    for name, (port, probe_fn, stim) in TICK_PROBES.items():
        await reset(dut)
        drive(dut, **stim)
        sig = getattr(dut, port)
        for k in range(6):
            await ClockCycles(dut.clk, 3)
            await FallingEdge(dut.clk)
            before = probe_fn(dut)
            sig.value = 1                      # raised at this falling edge, sampled at the next rising edge
            await ReadOnly()
            during = probe_fn(dut)
            await FallingEdge(dut.clk)
            sig.value = 0
            after = probe_fn(dut)              # one clock edge later
            await FallingEdge(dut.clk)
            later = probe_fn(dut)
            await ClockCycles(dut.clk, 3)
            await FallingEdge(dut.clk)
            idle = probe_fn(dut)
            ctx = f"{name}, tick {k}, seed {SEED}"
            assert during == before, f"{ctx}: state moved in the clock where i_tick was raised ({before} -> {during})"
            assert after != before, f"{ctx}: state did not change on the first clock edge after i_tick ({before})"
            assert later == after, f"{ctx}: state changed again without a tick ({after} -> {later})"
            assert idle == after, f"{ctx}: state drifted while idle ({after} -> {idle})"
    dut._log.info("tick -> state update is one clock, once, for %s", ", ".join(TICK_PROBES))


async def pixel_with_tick(dut, out: str, tick_port: str, pt, win_tick: bool):
    """Drive pixel `pt` and, when win_tick, raise the tick in the same clock; return the output
    seen one clock later (the renderer's register stage)."""
    await FallingEdge(dut.clk)
    dut.px.value, dut.py.value = pt
    if win_tick:
        getattr(dut, tick_port).value = 1
    await FallingEdge(dut.clk)
    getattr(dut, tick_port).value = 0
    return unpack(val(getattr(dut, out), out))


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_tick_vs_pixel_ordering(dut):
    """A pixel driven in the same clock as i_tick is rendered from the state before the tick, the
    pixel driven in the next clock from the state after it (sky; the horizon's ground never reaches
    the output, see test_horizon_ground_is_visible): the tick and the pixel
    pipeline are one register stage apart, no more."""
    if GUI:
        return
    await setup(dut)
    cases = (
        # out port, tick port, drive, window where the picture visibly moves
        ("sky_out", "sky_tick", {"sky_speed": 4 << FRAC}, (BORDER + 55, 40, 70, 35)),
    )
    for out, port, stim, win in cases:
        await reset(dut)
        drive(dut, **stim)
        a = await render(dut, out, win)
        await tick(dut, port)
        b = await render(dut, out, win)
        xs, ys, pts = grid(*win)
        cand = [(pt, a[r][c], b[r][c]) for r, y in enumerate(ys) for c, x in enumerate(xs)
                for pt in [(x, y)] if not same(a[r][c], b[r][c])]
        assert cand, f"{out}: one tick changed nothing in {win} -- the test is vacuous"
        for pt, old, new in cand[:6]:
            await reset(dut)
            drive(dut, **stim)
            got_with_tick = await pixel_with_tick(dut, out, port, pt, True)
            got_next = await pixel_with_tick(dut, out, port, pt, False)
            ctx = f"{out} pixel {pt}, seed {SEED}"
            assert same(got_with_tick, old), (
                f"{ctx}: pixel driven with i_tick shows {fmt(got_with_tick)}, expected the pre-tick {fmt(old)}")
            assert same(got_next, new), (
                f"{ctx}: pixel driven one clock after i_tick shows {fmt(got_next)}, expected the post-tick {fmt(new)}")
    dut._log.info("pixel/tick ordering ok for %s", ", ".join(c[0] for c in cases))


# --------------------------------------------------------------------------- #
# rd_score
# --------------------------------------------------------------------------- #

async def glyph_images(dut):
    """The 12 number glyphs (0-9, H, I), each over its whole canvas box
    (9 wide, SC_BOX_H tall from SC_BOX_Y0), top row first."""
    imgs = {}
    for f in range(12):
        imgs[f] = await render_ref(dut, "ref_number", (SC_ORIGIN_X, SC_ORIGIN_Y), f,
                                   (SC_ORIGIN_X, SC_BOX_Y0, SC_GLYPH_W, SC_BOX_H))
        assert opaque_count(imgs[f]) > 0, f"glyph {f} is blank -- vacuous"
    return imgs


def score_expected(glyphs, cells: dict, x: int, y: int):
    hit = score_cell_at(x, y)
    if hit is None:
        return (1, 1, NONE)
    k, (ox, _) = hit
    if k not in cells:
        return (1, 1, NONE)
    return glyphs[cells[k]][(SC_BOX_Y0 + SC_BOX_H - 1) - y][x - ox]


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_score_corner_values(dut):
    """'HI', the hiscore and the score are drawn digit for digit at the layout
    positions, including 0, 9999 and values beyond what four digits can show."""
    if GUI:
        return
    await setup(dut)
    glyphs = await glyph_images(dut)
    win = (SC_ORIGIN_X - 5, SC_ORIGIN_Y - 4, 145, 20)
    for score, hi in [(0, 0), (1, 1), (9, 10), (99, 100), (999, 1000), (1234, 4321),
                      (9999, 9999), (10_000, 16_383), (16_383, 10_000)]:
        mod_apply(dut, "rd_score", score=score, hiscore=hi)
        cells = score_cells(score, hi)
        got = await render(dut, "score_out", win)
        xs, ys, _ = grid(*win)
        exp = [[score_expected(glyphs, cells, x, y) for x in xs] for y in ys]
        assert images_equal(got, exp), (
            f"score={score} hiscore={hi}: {diff(got, exp, win)}\n"
            f"drawn:\n{ascii_img(got)}\nexpected:\n{ascii_img(exp)}"
        )
        assert opaque_count(got) > 0
    dut._log.info("9 value pairs match the glyph layout")


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_score_random_vs_model(dut):
    """Random scores and hiscores (also out of range), sampled over the strip."""
    if GUI:
        return
    await setup(dut)
    glyphs = await glyph_images(dut)
    opaque = 0
    for i in range(600):
        score = random.choice([random.randrange(0, 10), random.randrange(0, SCORE_LIMIT),
                               random.randrange(0, 1 << 14)])
        hi = random.choice([random.randrange(0, 10), random.randrange(0, SCORE_LIMIT),
                            random.randrange(0, 1 << 14)])
        mod_apply(dut, "rd_score", score=score, hiscore=hi)
        cells = score_cells(score, hi)
        pts = []
        for _ in range(10):
            k = random.randrange(0, 12)
            pts.append((SC_ORIGIN_X + k * 11 + random.randrange(-1, 11),
                        SC_BOX_Y0 + random.randrange(-1, SC_BOX_H + 1)))
        await ClockCycles(dut.clk, 1)
        res = await stream(dut, "score_out", pts)
        for (x, y), got in zip(pts, res):
            exp = score_expected(glyphs, cells, x, y)
            assert same(got, exp), (
                f"at ({x},{y}): drew {fmt(got)}, expected {fmt(exp)} "
                f"(iteration {i}, score={score}, hiscore={hi}, seed {SEED})"
            )
            opaque += not exp[1]
    assert opaque > 300, f"only {opaque} opaque samples -- vacuous"
    dut._log.info("600 iterations ok (%d opaque samples)", opaque)


# --------------------------------------------------------------------------- #
# rd_overlay
# --------------------------------------------------------------------------- #

def box_window(box, margin: int = 3):
    return (box[0] - margin, box[1] - margin, box[2] + 2 * margin, box[3] + 2 * margin)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_overlay_states(dut):
    """Idle and running draw nothing, game over draws tex_game_over and paused
    draws tex_paused, both centred."""
    if GUI:
        return
    await setup(dut)
    both = (GAMEOVER_BOX[0] - 5, GAMEOVER_BOX[1] - 5, GAMEOVER_BOX[2] + 10, GAMEOVER_BOX[3] + 10)
    for state in (GAME_IDLE, GAME_RUNNING):
        mod_apply(dut, "rd_overlay", state=state)
        img = await render(dut, "ovl_out", both, 2)
        check("opaque pixels", opaque_count(img), 0, f"state {state}")
    for state, box, ref in ((GAME_GAMEOVER, GAMEOVER_BOX, "ref_game_over"),
                            (GAME_PAUSED, PAUSED_BOX, "ref_paused")):
        mod_apply(dut, "rd_overlay", state=state)
        win = both  # also proves the other banner is not leaking in
        got, exp = await render_ref_pair(dut, "ovl_out", ref,
                                         (box[0] << FRAC, box[1] << FRAC), 0, win)
        assert images_equal(got, exp), f"state {state} differs from {ref}: {diff(got, exp, win)}"
        n = opaque_count(got)
        assert n > 0, f"state {state} drew nothing"
        bb = bbox(got, win[0], win[1])
        dut._log.info("  state %d: %d opaque pixels, bbox %s", state, n, bb)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_overlay_random_vs_model(dut):
    """Random game states and pixels around the banners against the textures."""
    if GUI:
        return
    await setup(dut)
    # where each banner has ink, so half the samples land on something
    ink = {}
    for box, ref in ((GAMEOVER_BOX, "ref_game_over"), (PAUSED_BOX, "ref_paused")):
        win = box_window(box)
        img = await render_ref(dut, ref, (box[0], box[1]), 0, win)
        _, ys, _ = grid(*win)
        xs = list(range(win[0], win[0] + win[2]))
        ink[box] = [(x, y) for r, y in enumerate(ys) for c, x in enumerate(xs) if not img[r][c][1]]
        assert ink[box], f"{ref} has no ink -- vacuous"
    opaque = 0
    for i in range(600):
        state = random.randrange(4)
        mod_apply(dut, "rd_overlay", state=state)
        box = random.choice([GAMEOVER_BOX, PAUSED_BOX])
        if random.random() < 0.5:
            x, y = random.choice(ink[box])
        else:
            x = box[0] + random.randrange(-3, box[2] + 3)
            y = box[1] + random.randrange(-3, box[3] + 3)
        drive(dut, px=x, py=y)
        exp = (1, 1, NONE)
        if state in (GAME_GAMEOVER, GAME_PAUSED):
            b, ref = (GAMEOVER_BOX, "ref_game_over") if state == GAME_GAMEOVER else (PAUSED_BOX, "ref_paused")
            drive(dut, ref_tx=b[0] << FRAC, ref_ty=b[1] << FRAC)
            await FallingEdge(dut.clk)
            await FallingEdge(dut.clk)
            exp = unpack(val(getattr(dut, ref), ref))
        else:
            await FallingEdge(dut.clk)
            await FallingEdge(dut.clk)
        got = unpack(val(dut.ovl_out, "ovl_out"))
        assert same(got, exp), (
            f"state {state} at ({x},{y}): drew {fmt(got)}, expected {fmt(exp)} "
            f"(iteration {i}, seed {SEED})"
        )
        opaque += not exp[1]
    assert opaque > 100, f"only {opaque} opaque samples -- vacuous"
    dut._log.info("600 iterations ok (%d opaque samples)", opaque)


# --------------------------------------------------------------------------- #
# GUI subprocess link
# --------------------------------------------------------------------------- #

class GuiClosed(Exception):
    pass


def find_interpreter() -> str:
    override = os.environ.get("GUI_PYTHON")
    if override:
        return override
    exe = Path(sys.executable or "").name.lower()
    if exe.startswith("python") and sys.executable:
        return sys.executable
    for candidate in ("python3", "python"):
        found = shutil.which(candidate)
        if found:
            return found
    raise RuntimeError(
        "no Python interpreter found for the GUI process; set GUI_PYTHON "
        "to one that has pygame installed"
    )


class GuiLink:
    """Spawn viewer.py and exchange one JSON line request/response per call."""

    def __init__(self, log):
        self._log = log
        self.closed = False
        interpreter = find_interpreter()
        env = dict(os.environ)
        env["PYTHONUNBUFFERED"] = "1"
        for stale in ("LD_PRELOAD", "PYTHONHOME"):
            env.pop(stale, None)
        log.info("launching viewer process: %s %s", interpreter, HERE / "viewer.py")
        self._proc = subprocess.Popen(
            [interpreter, str(HERE / "viewer.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=str(HERE), env=env, text=True, bufsize=1,
        )
        self._tail: list[str] = []
        threading.Thread(target=self._pump_stderr, daemon=True).start()

    def _pump_stderr(self):
        for line in self._proc.stderr:
            line = line.rstrip()
            if line:
                self._tail.append(line)
                del self._tail[:-20]
                self._log.info(line)

    def _fail(self, what: str):
        self.close()
        tail = "\n  ".join(self._tail[-10:]) or "(no output)"
        raise GuiClosed(f"{what}. Last viewer output:\n  {tail}")

    def request(self) -> dict:
        if self.closed:
            raise GuiClosed("viewer already closed")
        if self._proc.poll() is not None:
            self._fail(f"viewer exited with code {self._proc.returncode}")
        line = self._proc.stdout.readline()
        if not line:
            self._fail("viewer stopped responding")
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            self._fail(f"unparseable message from viewer: {line!r}")

    def reply(self, obj: dict) -> None:
        try:
            self._proc.stdin.write(json.dumps(obj) + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            self._fail("viewer closed its input")

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self._proc.poll() is None:
                self._proc.terminate()
                self._proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        finally:
            if self._proc.poll() is None:
                self._proc.kill()


def public_modules() -> list[dict]:
    """The module table without its functions, for the viewer."""
    keep = ("name", "vars")
    out = []
    for m in MODULES:
        d = {k: m[k] for k in keep}
        d["has_tick"] = m["tick"] is not None
        d["has_night"] = "night_level" in m
        d["crop"] = DEFAULT_CROP[m["name"]]
        out.append(d)
    return out


CHUNK_PIXELS = 6000          # pixels per band sent to the viewer while a frame streams in


def clamp_crop(crop):
    """(x, y, w, h) clamped to the screen."""
    x, y, w, h = (int(v) for v in crop)
    x = min(max(0, x), SCREEN_WIDTH - 1)
    y = min(max(0, y), SCREEN_HEIGHT - 1)
    return x, y, min(max(1, w), SCREEN_WIDTH - x), min(max(1, h), SCREEN_HEIGHT - y)


async def gui_frame(dut, req: dict, totals: dict, link) -> None:
    """Serve one viewer request. The viewer's crop rectangle is scanned inside
    the simulator one pixel per clock, in bands of rows from the top; each band
    is sent as soon as it is read, so the picture streams in. The tick input of
    every renderer pulses for one clock every `period` clocks from the first
    pixel (the frame start)."""
    idx = req["mod"]
    m = MODULES[idx]
    if req.get("reset"):
        await reset(dut)
        totals.clear()
    m["apply"](dut, req["vars"])
    if "prepare" in m:
        await m["prepare"](dut, req["vars"], totals, m["apply"])
    await ClockCycles(dut.clk, 2)

    cx, cy, cw, ch = clamp_crop(req.get("crop") or DEFAULT_CROP[m["name"]])
    n = cw * ch
    period = 0 if req.get("paused") else max(1, int(req.get("period", n)))
    fired = 0 if not period else (n - 1) // period + 1
    totals["ticks"] = totals.get("ticks", 0) + fired

    link.reply({"type": "begin", "mod": idx, "x0": cx, "y0": cy, "w": cw, "h": ch})
    rows_per = max(1, CHUNK_PIXELS // cw)
    img = []
    started = time.perf_counter()
    for r0 in range(0, ch, rows_per):
        nr = min(rows_per, ch - r0)
        win = (cx, cy + ch - r0 - nr, cw, nr)        # nr rows ending r0 rows below the top
        rows = await scan_region(dut, idx, win, period, cont=r0 > 0)
        img += rows
        link.reply({"type": "rows", "r0": r0, "pixels": [[code(p) for p in row] for row in rows]})
    elapsed = time.perf_counter() - started

    hist: dict[str, int] = {}
    for row in img:
        for p in row:
            key = "transparent" if p[1] else f"opaque {COLOR_NAMES[p[2]]}"
            hist[key] = hist.get(key, 0) + 1
    bb = bbox(img, cx, cy, 1)
    debug = [["#", "render"],
             ["crop x", f"{cx}..{cx + cw - 1}"],
             ["crop y", f"{cy}..{cy + ch - 1}"],
             ["frame clocks", f"{n} ({cw}x{ch})"],
             ["render time", f"{elapsed * 1000:.0f} ms"]]
    debug += [[f"  {k}", f"{v}"] for k, v in sorted(hist.items())]
    debug += [["opaque bbox", "none" if bb is None else f"({bb[0]},{bb[1]})-({bb[2]},{bb[3]})"]]
    if m["tick"]:
        debug += [["#", "i_tick (all renderers)"],
                  ["period", f"1 clock every {period}" if period else "paused"],
                  ["ticks this frame", f"{fired}"],
                  ["ticks since reset", f"{totals['ticks']}"]]
    debug += m["debug"](dut)

    dut._log.info("viewer: %s, %d tick(s), %dx%d crop in %.0f ms", m["name"], fired, cw, ch, elapsed * 1000)
    night = val(getattr(dut, m["night_level"]), m["night_level"]) if "night_level" in m else None
    link.reply({"type": "end", "debug": debug, "night": night})


@cocotb.test(timeout_time=1800, timeout_unit="sec")
async def test_viewer(dut):
    """Interactive pygame viewer (default; RD_GUI=1)."""
    if not GUI:
        dut._log.info("RD_GUI=0, skipping viewer (the other tests run instead)")
        return

    await setup(dut)
    link = GuiLink(dut._log)
    totals: dict = {}

    try:
        link.reply({"type": "modules", "mods": public_modules(),
                    "frame_clocks": SCREEN_WIDTH * SCREEN_HEIGHT,
                    "screen": [SCREEN_WIDTH, SCREEN_HEIGHT]})
        while True:
            req = link.request()
            cmd = req.get("cmd")
            if cmd == "quit":
                break
            if cmd != "render":
                continue
            await gui_frame(dut, req, totals, link)
    except GuiClosed as exc:
        dut._log.info("viewer session ended: %s", exc)
    finally:
        link.close()


# --------------------------------------------------------------------------- #
# Sprite-level regressions (found while building this test)
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sprites_upright(dut):
    """With (0, 0) at the bottom-left and y growing upward the sprites stand
    upright: the digit 1 has its base (widest row) in the lower half and the
    digit 7 its bar (widest row) in the upper half. This failed while the
    generated LUTs had the PNG's top row as row 0; sprite_gen --flip-y fixes it."""
    if GUI:
        return
    await setup(dut)
    for digit, want_top in ((1, False), (7, True)):
        img = await render_ref(dut, "ref_number", (300, 100), digit, (300, 99, 9, 14))
        widths = [sum(1 for p in row if not p[1]) for row in img]   # top row first
        rows = [i for i, w in enumerate(widths) if w]
        assert rows, f"the digit {digit} is blank -- vacuous"
        widest = max(rows, key=lambda i: widths[i])      # first row of maximal width
        mid = (rows[0] + rows[-1]) / 2
        ok = widest < mid if want_top else widest > mid
        assert ok, (
            f"the digit {digit}'s widest row is row {widest} of {rows[0]}..{rows[-1]} counted "
            f"from the top (y grows upward); expected it in the "
            f"{'upper' if want_top else 'lower'} half -- the glyph looks upside down\n"
            f"{ascii_img(img)}"
        )


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_dino_ink_is_foreground(dut):
    """Every opaque pixel of the dino is drawn in the FG colour (it used to come
    out as colour NONE, i.e. invisible against the sky)."""
    if GUI:
        return
    await setup(dut)
    mod_apply(dut, "rd_dino", state=GAME_RUNNING, texture=TEX_DINO_RUN, x=130, y=0)
    img = await render(dut, "dino_out", dino_window(130, 0))
    colours = {p[2] for row in img for p in row if not p[1]}
    assert colours == {FG}, (
        f"opaque dino pixels have colours {sorted(COLOR_NAMES[c] for c in colours)}; expected only FG"
    )

"""Pipeline tests of the rd_* renderers (the six layers of game_renderer).

A renderer is pipelined correctly when it takes a new pixel (i_px, i_py) on EVERY clock and gives the
result for it a fixed number of clocks later (its latency L), whatever the neighbouring pixels are. This
testbench checks that for each renderer and measures L, which is what game_renderer needs to line the layers up:

  * reference    the output of a pixel with the pixel held for 20 clocks (steady state)
  * latency      hold a pixel for 20 clocks, change the input just after a clock edge and time (with the
                 simulator time, in clocks) every change of the output in the next 20 clocks; the last change is
                 the latency. More than one clock edge with a change, or a different latency for another
                 pair of pixels, is an error.
  * stream       1500 random pixels, one per clock, back to back: the output L clocks after each pixel must
                 be the reference of that pixel. Dropped / repeated pixels (stalls), a state carried from the
                 previous pixel and a wrong latency all show up here.

The checker itself is validated on fake renderers (fake_rd.sv): one correct pipeline (3 clocks), which must
pass with latency 3, and three broken ones (state carried between pixels, a stall every 4th clock, a
latency that depends on the pixel), every one of which must be rejected.

The latencies of the six renderers are written to sim/results/rd_pipeline/rd_latencies.json (test
test_export_latencies); scripts/update_rd_timings.py turns that file into the package rtl/pkgs/rd_timings.sv.

Assumed DUT (dut.sv): clk / rst / px / py shared; the scene inputs; <name>_out = {valid, trnsp, color[1:0]}.
Latency convention: a pixel driven on one falling edge appears at the output L falling edges later (one
register stage = 1).
"""

import json
import os
import random
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Edge, FallingEdge, RisingEdge, Timer
from cocotb.utils import get_sim_time

SEED = int(os.environ.get("SEED", 0))
HERE = Path(__file__).parent
RESULTS = HERE.parents[1] / "results" / "rd_pipeline" / "rd_latencies.json"

SCREEN_W, SCREEN_H = 632, 256
CLK_NS = 10
HOLD = 20                  # clocks per sample: a pixel is held this long, so that every pipeline has settled
MAX_LATENCY = HOLD - 2     # longest latency that is looked for (the window of a measurement is HOLD clocks)
STREAM_LEN = 1500
POOL_WINDOW = 300          # pixels of the pool taken from the interesting window
POOL_ANY = 100             # ... and from the whole screen

# game_renderer's layer order: the index in rd_timings.sv
LAYERS = [
    ("rd_sky",               "sky_out",   (120, 30, 392, 180)),
    ("rd_horizon_generator", "hor_out",   (120, 24, 392, 30)),
    ("rd_dino",              "dino_out",  (110, 0, 100, 70)),
    ("rd_obstacles",         "obs_out",   (120, 0, 392, 100)),
    ("rd_score",             "score_out", (385, 231, 150, 20)),
    ("rd_overlay",           "ovl_out",   (260, 85, 240, 85)),
]
FAKE_OK = ("fake_pipelined", "fk_ok_out", 3)
FAKE_BROKEN = [("fake_broken_state", "fk_state_out"),
               ("fake_broken_stall", "fk_stall_out"),
               ("fake_broken_latency", "fk_lat_out")]

# the scene (texture codes of dino_pkg: DINO_RUN 1, CACTUS_LARGE_1 4, CACTUS_SMALL_1 7, PTERODACTYL 9, NONE 31)
FRAC = 6
COORD_W, TEXTURE_W = 16, 5
GAME_GAMEOVER = 2


class PipelineError(AssertionError):
    """The renderer is not pipelined correctly."""


def val(sig, name: str) -> int:
    try:
        return int(sig.value)
    except ValueError as exc:
        raise AssertionError(f"{name} is not a valid value: {sig.value}") from exc


def render_word(tex: int, x: int, y: int) -> int:
    return (tex << (2 * COORD_W)) | ((x << FRAC) << COORD_W) | (y << FRAC)


async def setup(dut):
    """Clock, reset, a static scene with something to see in every renderer, the horizon scrolled so
    that its tiles differ."""
    random.seed(SEED)
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns", impl="gpi").start())
    dut.rst.value = 1
    dut.px.value = 0
    dut.py.value = 0
    dut.tick.value = 0
    dut.speed.value = 300
    dut.game_state.value = GAME_GAMEOVER
    dut.dino_render.value = render_word(1, 130, 0)
    obs = [render_word(4, 170, 10), render_word(7, 290, 10), render_word(9, 380, 50),
           render_word(31, 0, 10), render_word(31, 0, 10)]
    dut.obs_render.value = sum(o << (i * (TEXTURE_W + 2 * COORD_W)) for i, o in enumerate(obs))
    dut.score.value = 123
    dut.hiscore.value = 4567
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 3)
    for _ in range(250):                                    # scroll the horizon / sky (state, then static again)
        await FallingEdge(dut.clk)
        dut.tick.value = 1
        await FallingEdge(dut.clk)
        dut.tick.value = 0
    await ClockCycles(dut.clk, 3)


# --------------------------------------------------------------------------- #
# The checker
# --------------------------------------------------------------------------- #

def key_of(word: int):
    """(valid, transparent, color); the color of a transparent pixel does not matter."""
    valid, trnsp, color = (word >> 3) & 1, (word >> 2) & 1, word & 3
    return (valid, trnsp, 0 if trnsp else color)


async def put(dut, p):
    dut.px.value, dut.py.value = p


async def reference_outputs(dut, out: str, pixels):
    """{pixel: key} with every pixel held for HOLD clocks."""
    sig = getattr(dut, out)
    ref = {}
    for p in pixels:
        if p in ref:
            continue
        await FallingEdge(dut.clk)
        await put(dut, p)
        await ClockCycles(dut.clk, HOLD)
        await FallingEdge(dut.clk)
        ref[p] = key_of(val(sig, out))
    return ref


async def after_rising(dut):
    """Just after a rising clock edge (1 ns): the point where the inputs are changed, so that a registered
    output follows after a whole number of clocks."""
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")


async def measure_latency(dut, out: str, a, b, ref):
    """Hold `b` for HOLD clocks, change the input to `a` just after a rising edge and time every change of the
    output during the next HOLD clocks. Returns (first change, last change) in clocks after the input change
    (None, None if the output never changed); the output must end up as the reference of `a`."""
    sig = getattr(dut, out)
    await after_rising(dut)
    await put(dut, b)
    await ClockCycles(dut.clk, HOLD)
    await after_rising(dut)
    times = []

    async def watch():
        while True:
            await Edge(sig)
            times.append(get_sim_time("ns"))

    task = cocotb.start_soon(watch())
    t0 = get_sim_time("ns")
    await put(dut, a)
    await ClockCycles(dut.clk, HOLD)
    task.cancel()
    final = key_of(val(sig, out))
    if final != ref[a]:
        raise PipelineError(f"{out}: the output is {final} {HOLD} clocks after pixel {a} was applied, expected {ref[a]}")
    if not times:
        return None, None
    return round((times[0] - t0) / CLK_NS), round((times[-1] - t0) / CLK_NS)


async def stream_check(dut, out: str, seq, ref, latency: int):
    """Back-to-back pixels: the output `latency` clocks after pixel i must be the reference of it."""
    sig = getattr(dut, out)
    await FallingEdge(dut.clk)
    await put(dut, seq[0])
    await ClockCycles(dut.clk, HOLD)
    got = []
    for t in range(len(seq) + latency):
        await FallingEdge(dut.clk)
        got.append(key_of(val(sig, out)))             # the pixel put `latency` falling edges ago
        if t < len(seq):
            await put(dut, seq[t])
    bad = []
    for i, p in enumerate(seq):
        if got[i + latency] != ref[p]:
            bad.append(i)
    if bad:
        i = bad[0]
        raise PipelineError(
            f"{len(bad)} of {len(seq)} streamed pixels differ from the same pixels held alone (latency {latency}); "
            f"first: pixel #{i} {seq[i]} gave {got[i + latency]}, alone it gives {ref[seq[i]]} "
            f"(previous pixel {seq[i - 1] if i else None}) -- not pipelined: it stalls, repeats or mixes pixels")


async def make_pool(dut, out: str, window, rnd):
    """Pixels to test with: opaque and transparent ones found by a coarse scan of the window (a few
    clocks per pixel, only to find candidates: the real references are measured later), plus random
    pixels of the whole screen."""
    sig = getattr(dut, out)
    x0, y0, w, h = window
    opaque, transp = [], []
    await FallingEdge(dut.clk)
    for y in range(y0, y0 + h, 3):
        for x in range(x0, x0 + w, 3):
            await put(dut, (x, y))
            await ClockCycles(dut.clk, 4)
            await FallingEdge(dut.clk)
            k = key_of(val(sig, out))
            if k[0]:
                (transp if k[1] else opaque).append((x, y))
    # the neighbours of the opaque pixels: the edges of the shapes, where both kinds are close together
    near = {(x + dx, y + dy) for x, y in opaque for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2)
            if 0 <= x + dx < SCREEN_W and 0 <= y + dy < SCREEN_H}
    opaque = sorted(near)
    rnd.shuffle(opaque)
    rnd.shuffle(transp)
    pool = opaque[:POOL_WINDOW // 2] + transp[:POOL_WINDOW // 2]
    pool += [(rnd.randrange(SCREEN_W), rnd.randrange(SCREEN_H)) for _ in range(POOL_ANY)]
    return pool


async def analyze(dut, name: str, out: str, window, strict_latency: bool = True):
    """Check that renderer `name` is pipelined correctly; returns {"latency": L, ...} or raises PipelineError.
    With strict_latency=False a latency that varies with the pixel is not an error here (the shortest one is
    used), so that the stream check can be tried on its own."""
    rnd = random.Random(SEED * 1000 + sum(map(ord, name)))
    pool = await make_pool(dut, out, window, rnd)
    ref = await reference_outputs(dut, out, pool)
    opaque = [p for p, k in ref.items() if k[0] and not k[1]]
    transp = [p for p, k in ref.items() if k[0] and k[1]]
    assert len(opaque) >= 10 and len(transp) >= 10, (
        f"{name}: only {len(opaque)} opaque and {len(transp)} transparent pixels in the pool -- vacuous")
    invalid = [p for p, k in ref.items() if not k[0]]
    if invalid:
        raise PipelineError(f"{name}: o_valid is low for held pixels, e.g. {invalid[0]}")

    pairs = []
    for _ in range(12):
        a, b = rnd.choice(opaque), rnd.choice(transp)
        pairs += [(a, b), (b, a)]
    pairs += [tuple(rnd.sample(list(ref), 2)) for _ in range(12)]
    pairs = [(a, b) for a, b in pairs if ref[a] != ref[b]]
    meas = [await measure_latency(dut, out, a, b, ref) for a, b in pairs]
    if any(f is None for f, _ in meas):
        raise PipelineError(f"{name}: the output did not react to some pixels within {HOLD} clocks")
    lats = [last for _, last in meas]
    if max(lats) > MAX_LATENCY:
        raise PipelineError(f"{name}: latency of {max(lats)} clocks, more than the {MAX_LATENCY} that is looked for")
    if strict_latency:
        multi = [(f, last) for f, last in meas if f != last]
        if multi:
            raise PipelineError(f"{name}: the output changes at several clock edges for one pixel "
                                f"(first change after {multi[0][0]}, last after {multi[0][1]} clocks)")
        if len(set(lats)) != 1:
            raise PipelineError(f"{name}: the latency depends on the pixel: {sorted(set(lats))} clocks over {len(lats)} pixel pairs")
    latency = min(lats)

    seq = [rnd.choice(pool) for _ in range(STREAM_LEN)]
    await stream_check(dut, out, seq, ref, latency)
    return {"latency": latency, "pairs": len(pairs), "opaque": len(opaque), "transparent": len(transp)}


# --------------------------------------------------------------------------- #
# The checker on the fake renderers
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_checker_accepts_a_correct_pipeline(dut):
    """The fake renderer with a correct 3 stage pipeline passes and its latency is counted as 3."""
    await setup(dut)
    name, out, latency = FAKE_OK
    res = await analyze(dut, name, out, (0, 0, SCREEN_W, SCREEN_H))
    assert res["latency"] == latency, f"{name}: latency {res['latency']}, it has {latency} stages"


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_checker_rejects_broken_pipelines(dut):
    """Every broken fake renderer (state carried between pixels, a stall every 4th clock, a latency that
    depends on the pixel) is reported as not pipelined -- by the full check, and also by the stream check
    alone (a latency that varies is ignored there), so neither part of the checker is carried by the other."""
    await setup(dut)
    whole = (0, 0, SCREEN_W, SCREEN_H)
    for name, out in FAKE_BROKEN:
        try:
            res = await analyze(dut, name, out, whole)
        except PipelineError as exc:
            dut._log.info("%s rejected: %s", name, exc)
        else:
            raise AssertionError(f"{name} is broken but the checker accepted it: {res}")
        try:
            res = await analyze(dut, name, out, whole, strict_latency=False)
        except PipelineError as exc:
            assert "streamed pixels differ" in str(exc), f"{name}: rejected, but not by the stream check: {exc}"
        else:
            raise AssertionError(f"{name} is broken but the stream check alone accepted it: {res}")


# --------------------------------------------------------------------------- #
# The renderers
# --------------------------------------------------------------------------- #

async def check_layer(dut, index: int):
    name, out, window = LAYERS[index]
    await setup(dut)
    try:
        res = await analyze(dut, name, out, window)
    except PipelineError as exc:
        raise AssertionError(f"{name} is not pipelined correctly: {exc}") from exc
    dut._log.info("%s: pipelined, latency %d clocks (%d pixel pairs)", name, res["latency"], res["pairs"])


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_pipeline_rd_sky(dut):
    """rd_sky takes a pixel on every clock and gives its result a fixed number of clocks later."""
    await check_layer(dut, 0)


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_pipeline_rd_horizon_generator(dut):
    """rd_horizon_generator takes a pixel on every clock and gives its result a fixed number of clocks later."""
    await check_layer(dut, 1)


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_pipeline_rd_dino(dut):
    """rd_dino takes a pixel on every clock and gives its result a fixed number of clocks later."""
    await check_layer(dut, 2)


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_pipeline_rd_obstacles(dut):
    """rd_obstacles takes a pixel on every clock and gives its result a fixed number of clocks later."""
    await check_layer(dut, 3)


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_pipeline_rd_score(dut):
    """rd_score takes a pixel on every clock and gives its result a fixed number of clocks later."""
    await check_layer(dut, 4)


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_pipeline_rd_overlay(dut):
    """rd_overlay takes a pixel on every clock and gives its result a fixed number of clocks later."""
    await check_layer(dut, 5)


@cocotb.test(timeout_time=200, timeout_unit="ms")
async def test_export_latencies(dut):
    """Count the pipeline length of every rd_* renderer and write them (in game_renderer's layer order) to
    sim/results/rd_pipeline/rd_latencies.json, the input of scripts/update_rd_timings.py. A renderer that
    is not pipelined correctly has no latency (null) in the file and fails this test."""
    await setup(dut)
    latencies, problems = {}, []
    for name, out, window in LAYERS:
        try:
            latencies[name] = (await analyze(dut, name, out, window))["latency"]
        except PipelineError as exc:
            latencies[name] = None
            problems.append(f"{name}: {exc}")
    data = {
        "layers": [name for name, _, _ in LAYERS],             # the index of a layer is its position here
        "latency": latencies,
        "pipelined": {name: latencies[name] is not None for name in latencies},
        "max_latency": max((v for v in latencies.values() if v is not None), default=None),
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(data, indent=2) + "\n")
    dut._log.info("latencies %s -> %s", latencies, RESULTS)
    assert not problems, "not pipelined correctly: " + "; ".join(problems)

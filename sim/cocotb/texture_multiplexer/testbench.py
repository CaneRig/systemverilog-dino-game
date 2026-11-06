"""Tests for texture_multiplexer and texture_band_multiplexer.

texture_multiplexer: the three hit tests (full AABB, vertical only, horizontal only), signed and
fractional origins, lowest-index priority, per-object routing, one-clock registered outputs, reset,
and a randomised comparison against a Python model.

texture_band_multiplexer (tests named test_band_*): the object is chosen by the row band of the
pixel, only that object is tested (horizontally), the same origin / output / reset checks.

The wrapper instantiates all three INTERSECT_MODE variants and the band multiplexer on the same
inputs; the outputs of the modes are concatenated (mode 0 in the low slice), the band multiplexer
has its own. step() returns {mode: Out} for the three modes plus {BAND: Out}."""

import os
import random
from typing import NamedTuple

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

CLK_PERIOD_NS = 10
SEED = int(os.environ.get("SEED", 0))

AABB, VERTICAL, HORIZONTAL = 0, 1, 2
MODES = (AABB, VERTICAL, HORIZONTAL)
BAND = "band"                      # key of the band multiplexer in the results
MODE_NAMES = {AABB: "AABB", VERTICAL: "VERTICAL", HORIZONTAL: "HORIZONTAL", BAND: "BAND"}

# Defaults only: configure() replaces them with what the wrapper reports.
COORD_WIDTH = 16
SCREEN_COORD_WIDTH = 11
FRAC = 6
OBJECT_COUNT = 4
FRAME_WIDTH = 3
TEX_W = 20
TEX_H = 12
BAND_LO = 40
BAND_H = 20

# Origin placed here misses every pixel the directed tests use, in every mode.
FAR_X, FAR_Y = 400, 200


class Out(NamedTuple):
    px: int
    py: int
    tx: int
    ty: int
    frame: int
    valid: int


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def getint(sig, name: str) -> int:
    try:
        return int(sig.value)
    except ValueError as exc:
        raise ValueError(f"{name} is not 0/1 (value {sig.value!r})") from exc


def check(name: str, got, exp, ctx: str = ""):
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: got {got}, expected {exp}")


def configure(dut):
    global COORD_WIDTH, SCREEN_COORD_WIDTH, FRAC, OBJECT_COUNT, FRAME_WIDTH, TEX_W, TEX_H, BAND_LO, BAND_H
    COORD_WIDTH = getint(dut.dbg_coord_width, "dbg_coord_width")
    SCREEN_COORD_WIDTH = getint(dut.dbg_screen_coord_width, "dbg_screen_coord_width")
    FRAC = getint(dut.dbg_frac_width, "dbg_frac_width")
    OBJECT_COUNT = getint(dut.dbg_object_count, "dbg_object_count")
    FRAME_WIDTH = getint(dut.dbg_frame_width, "dbg_frame_width")
    TEX_W = getint(dut.dbg_tex_width, "dbg_tex_width")
    TEX_H = getint(dut.dbg_tex_height, "dbg_tex_height")
    BAND_LO = getint(dut.dbg_band_lo, "dbg_band_lo")
    BAND_H = getint(dut.dbg_band_h, "dbg_band_h")


def enc(whole: int, frac: int = 0) -> int:
    """Fixed point origin from a (possibly negative) integer part and a fraction."""
    return ((whole << FRAC) | frac) & ((1 << COORD_WIDTH) - 1)


def whole_of(raw: int) -> int:
    """Floor of the signed fixed point value."""
    if raw >= 1 << (COORD_WIDTH - 1):
        raw -= 1 << COORD_WIDTH
    return raw >> FRAC


def pack(vals: list[int], width: int) -> int:
    out = 0
    for i, v in enumerate(vals):
        out |= (v & ((1 << width) - 1)) << (i * width)
    return out


def field(vec: int, m: int, width: int) -> int:
    return (vec >> (m * width)) & ((1 << width) - 1)


def far_objects() -> tuple[list[int], list[int], list[int]]:
    """Every object parked where it cannot be hit; frames are distinct."""
    return ([enc(FAR_X)] * OBJECT_COUNT, [enc(FAR_Y)] * OBJECT_COUNT,
            [(i + 1) % (1 << FRAME_WIDTH) for i in range(OBJECT_COUNT)])


def model(mode: int, px: int, py: int, txs, tys, frames) -> Out:
    """Reference: the first object whose test passes wins."""
    for i in range(OBJECT_COUNT):
        dx = px - whole_of(txs[i])
        dy = py - whole_of(tys[i])
        hit_x = 0 <= dx < TEX_W
        hit_y = 0 <= dy < TEX_H
        hit = {AABB: hit_x and hit_y, VERTICAL: hit_y, HORIZONTAL: hit_x}[mode]
        if hit:
            return Out(px, py, txs[i], tys[i], frames[i], 1)
    return Out(px, py, 0, 0, 0, 0)


async def drive(dut, px, py, txs, tys, frames, rst: int = 0):
    dut.rst.value = rst
    dut.px.value = px
    dut.py.value = py
    dut.txs.value = pack(txs, COORD_WIDTH)
    dut.tys.value = pack(tys, COORD_WIDTH)
    dut.frames.value = pack(frames, FRAME_WIDTH)


def sample(dut) -> dict:
    o_px, o_py = getint(dut.o_px, "o_px"), getint(dut.o_py, "o_py")
    o_tx, o_ty = getint(dut.o_tx, "o_tx"), getint(dut.o_ty, "o_ty")
    o_fr, o_v = getint(dut.o_frame, "o_frame"), getint(dut.o_valid, "o_valid")
    res = {m: Out(field(o_px, m, SCREEN_COORD_WIDTH), field(o_py, m, SCREEN_COORD_WIDTH),
                  field(o_tx, m, COORD_WIDTH), field(o_ty, m, COORD_WIDTH),
                  field(o_fr, m, FRAME_WIDTH), (o_v >> m) & 1) for m in MODES}
    res[BAND] = Out(getint(dut.b_o_px, "b_o_px"), getint(dut.b_o_py, "b_o_py"),
                    getint(dut.b_o_tx, "b_o_tx"), getint(dut.b_o_ty, "b_o_ty"),
                    getint(dut.b_o_frame, "b_o_frame"), getint(dut.b_o_valid, "b_o_valid"))
    return res


async def step(dut, px, py, txs, tys, frames, rst: int = 0) -> dict[int, Out]:
    """Present one input set for one clock and return the registered outputs
    right after that clock edge."""
    await FallingEdge(dut.clk)
    await drive(dut, px, py, txs, tys, frames, rst)
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    return sample(dut)


def expect(res: dict[int, Out], exp: dict[int, Out], ctx: str = ""):
    for m in MODES:
        check(f"{MODE_NAMES[m]} output", res[m], exp[m], ctx)


async def setup(dut):
    await Timer(1, "ns")                       # let the continuous dbg_* assigns settle
    configure(dut)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start())
    txs, tys, frames = far_objects()
    await drive(dut, 0, 0, txs, tys, frames, rst=1)
    for _ in range(3):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    random.seed(SEED)


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

@cocotb.test()
async def test_reset_state(dut):
    """After reset every output is zero and invalid."""
    await setup(dut)
    for m, o in sample(dut).items():
        check(f"{MODE_NAMES[m]} reset output", o, Out(0, 0, 0, 0, 0, 0))


@cocotb.test()
async def test_pixel_passthrough(dut):
    """o_px / o_py are the registered inputs -- with different values, so a
    swapped or constant coordinate cannot pass -- and a miss zeroes the rest."""
    await setup(dut)
    txs, tys, frames = far_objects()
    for px, py in [(100, 37), (37, 100), (1, 2), (2, 1), (511, 255)]:
        res = await step(dut, px, py, txs, tys, frames)
        expect(res, {m: Out(px, py, 0, 0, 0, 0) for m in MODES}, f"px={px} py={py}")


@cocotb.test()
async def test_one_clock_latency(dut):
    """Outputs change on the clock edge only, one clock after the inputs."""
    await setup(dut)
    txs, tys, frames = far_objects()
    txs[0], tys[0] = enc(50), enc(40)
    first = await step(dut, 55, 45, txs, tys, frames)
    check("valid after 1 clock", first[AABB].valid, 1)

    await FallingEdge(dut.clk)
    await drive(dut, 300, 150, txs, tys, frames)       # a miss
    await Timer(2, "ns")                               # combinationally visible by now
    still = sample(dut)
    check("outputs held before the edge", still[AABB], first[AABB])
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    check("outputs after the edge", sample(dut)[AABB].valid, 0)


@cocotb.test()
async def test_rect_edges(dut):
    """Pixels one outside / on / on / one outside of every rect edge, per mode."""
    await setup(dut)
    ox, oy = 50, 40
    txs, tys, frames = far_objects()
    txs[0], tys[0], frames[0] = enc(ox), enc(oy), 5
    xs = [ox - 1, ox, ox + TEX_W - 1, ox + TEX_W]
    ys = [oy - 1, oy, oy + TEX_H - 1, oy + TEX_H]
    for px in xs:
        for py in ys:
            in_x = ox <= px < ox + TEX_W
            in_y = oy <= py < oy + TEX_H
            hit = {AABB: in_x and in_y, VERTICAL: in_y, HORIZONTAL: in_x}
            res = await step(dut, px, py, txs, tys, frames)
            for m in MODES:
                exp = Out(px, py, txs[0], tys[0], 5, 1) if hit[m] else Out(px, py, 0, 0, 0, 0)
                check(f"{MODE_NAMES[m]} px={px} py={py}", res[m], exp)


@cocotb.test()
async def test_axis_isolation(dut):
    """AABB needs both axes, VERTICAL ignores x, HORIZONTAL ignores y."""
    await setup(dut)
    txs, tys, frames = far_objects()
    txs[0], tys[0], frames[0] = enc(50), enc(40), 6
    hit0 = (txs[0], tys[0], 6)

    # x far outside, y inside
    res = await step(dut, 500, 45, txs, tys, frames)
    check("AABB, x outside", res[AABB].valid, 0)
    check("VERTICAL, y inside", res[VERTICAL], Out(500, 45, *hit0, 1))
    check("HORIZONTAL, x outside", res[HORIZONTAL].valid, 0)

    # y far outside, x inside
    res = await step(dut, 55, 250, txs, tys, frames)
    check("AABB, y outside", res[AABB].valid, 0)
    check("VERTICAL, y outside", res[VERTICAL].valid, 0)
    check("HORIZONTAL, x inside", res[HORIZONTAL], Out(55, 250, *hit0, 1))

    # both inside
    res = await step(dut, 55, 45, txs, tys, frames)
    for m in MODES:
        check(f"{MODE_NAMES[m]} both inside", res[m], Out(55, 45, *hit0, 1))


@cocotb.test()
async def test_fractional_origin(dut):
    """The fraction is dropped (floor) for the test but kept in o_tx / o_ty."""
    await setup(dut)
    txs, tys, frames = far_objects()
    full = (1 << FRAC) - 1
    txs[0], tys[0], frames[0] = enc(50, full), enc(40, full), 2     # 50.98, 40.98

    res = await step(dut, 50, 40, txs, tys, frames)                 # floor -> inside
    expect(res, {m: Out(50, 40, txs[0], tys[0], 2, 1) for m in MODES}, "first pixel")
    res = await step(dut, 49, 40, txs, tys, frames)                 # not rounded up
    check("AABB left of origin", res[AABB].valid, 0)
    check("HORIZONTAL left of origin", res[HORIZONTAL].valid, 0)
    res = await step(dut, 50, 39, txs, tys, frames)
    check("AABB below origin", res[AABB].valid, 0)
    check("VERTICAL below origin", res[VERTICAL].valid, 0)
    res = await step(dut, 50 + TEX_W - 1, 40 + TEX_H - 1, txs, tys, frames)   # last pixel
    expect(res, {m: Out(50 + TEX_W - 1, 40 + TEX_H - 1, txs[0], tys[0], 2, 1) for m in MODES},
           "last pixel")
    res = await step(dut, 50 + TEX_W, 40, txs, tys, frames)
    check("AABB right of the rect", res[AABB].valid, 0)


@cocotb.test()
async def test_negative_origin(dut):
    """Origins left of / below the screen (negative) must not wrap around."""
    await setup(dut)
    txs, tys, frames = far_objects()

    for whole, last_hit in [(-5, TEX_W - 5 - 1), (-(TEX_W - 1), 0), (-TEX_W, -1), (-1, TEX_W - 2)]:
        txs[0], tys[0], frames[0] = enc(whole), enc(0), 4
        for px in (0, 1, last_hit, last_hit + 1):
            if px < 0:
                continue
            res = await step(dut, px, 5, txs, tys, frames)
            inside = 0 <= px - whole < TEX_W
            check(f"AABB origin {whole}, px={px}", res[AABB].valid, int(inside))
            check(f"HORIZONTAL origin {whole}, px={px}", res[HORIZONTAL].valid, int(inside))

    for whole in (-4, -(TEX_H - 1), -TEX_H):
        txs[0], tys[0], frames[0] = enc(0), enc(whole), 4
        for py in (0, 1, TEX_H + whole - 1, TEX_H + whole):
            if py < 0:
                continue
            res = await step(dut, 5, py, txs, tys, frames)
            inside = 0 <= py - whole < TEX_H
            check(f"AABB origin y {whole}, py={py}", res[AABB].valid, int(inside))
            check(f"VERTICAL origin y {whole}, py={py}", res[VERTICAL].valid, int(inside))

    # most negative representable integer part: the rect is far off screen
    lowest = -(1 << (COORD_WIDTH - FRAC - 1))
    txs[0], tys[0] = enc(lowest), enc(lowest)
    res = await step(dut, 0, 0, txs, tys, frames)
    expect(res, {m: Out(0, 0, 0, 0, 0, 0) for m in MODES}, "lowest origin")


@cocotb.test()
async def test_priority(dut):
    """Overlapping rects: the lowest index wins; the next one takes over once it misses."""
    await setup(dut)
    txs = [enc(50), enc(52), enc(54), enc(56)][:OBJECT_COUNT]
    tys = [enc(40), enc(41), enc(42), enc(43)][:OBJECT_COUNT]
    frames = [(i + 1) % (1 << FRAME_WIDTH) for i in range(OBJECT_COUNT)]
    px, py = 60, 45                                  # inside all of them

    for winner in range(OBJECT_COUNT):
        res = await step(dut, px, py, txs, tys, frames)
        expect(res, {m: Out(px, py, txs[winner], tys[winner], frames[winner], 1) for m in MODES},
               f"winner {winner}")
        txs[winner], tys[winner] = enc(FAR_X), enc(FAR_Y)     # knock it out

    res = await step(dut, px, py, txs, tys, frames)
    expect(res, {m: Out(px, py, 0, 0, 0, 0) for m in MODES}, "nothing left")

    # only some of them hit, not the first
    txs, tys, frames = far_objects()
    for i in (1, OBJECT_COUNT - 1):
        txs[i], tys[i] = enc(50), enc(40)
    res = await step(dut, px, py, txs, tys, frames)
    expect(res, {m: Out(px, py, txs[1], tys[1], frames[1], 1) for m in MODES}, "objects 1 and last")


@cocotb.test()
async def test_each_object_routed(dut):
    """Every object index (including the last) reaches the output on its own."""
    await setup(dut)
    for i in range(OBJECT_COUNT):
        txs, tys, frames = far_objects()
        txs[i], tys[i] = enc(100 + 3 * i, 7), enc(60 + i, 9)
        frames[i] = (1 << FRAME_WIDTH) - 1 - i                 # includes the all-ones frame
        px, py = 100 + 3 * i + 2, 60 + i + 2
        res = await step(dut, px, py, txs, tys, frames)
        expect(res, {m: Out(px, py, txs[i], tys[i], frames[i], 1) for m in MODES}, f"object {i}")


@cocotb.test()
async def test_reset_clears_outputs(dut):
    """Reset overrides a hit: all outputs are zero on the next edge."""
    await setup(dut)
    txs, tys, frames = far_objects()
    txs[0], tys[0], frames[0] = enc(50), enc(40), 7
    res = await step(dut, 55, 45, txs, tys, frames)
    check("hit before reset", res[AABB].valid, 1)
    res = await step(dut, 55, 45, txs, tys, frames, rst=1)
    expect(res, {m: Out(0, 0, 0, 0, 0, 0) for m in MODES}, "during reset")
    res = await step(dut, 55, 45, txs, tys, frames)
    check("hit after reset", res[AABB].valid, 1)


@cocotb.test()
async def test_random_vs_model(dut):
    """Random objects biased towards the pixel, a new input set every clock."""
    await setup(dut)
    rnd = random.Random(SEED)
    px_max = (1 << SCREEN_COORD_WIDTH) - 1
    lo, hi = -(1 << (COORD_WIDTH - FRAC - 1)), (1 << (COORD_WIDTH - FRAC - 1)) - 1
    hits = {m: 0 for m in MODES}

    for it in range(4000):
        px, py = rnd.randint(0, 600), rnd.randint(0, 300)
        if it % 50 == 0:
            px, py = rnd.randint(0, px_max), rnd.randint(0, px_max)
        txs, tys, frames = [], [], []
        for _ in range(OBJECT_COUNT):
            kind = rnd.random()
            if kind < 0.5:                       # around the pixel, hit or just miss
                tx = px - rnd.randint(-3, TEX_W + 2)
                ty = py - rnd.randint(-3, TEX_H + 2)
                tx, ty = max(lo, min(hi, tx)), max(lo, min(hi, ty))
                txs.append(enc(tx, rnd.randrange(1 << FRAC)))
                tys.append(enc(ty, rnd.randrange(1 << FRAC)))
            elif kind < 0.8:                     # one axis near, the other anywhere
                if rnd.random() < 0.5:
                    txs.append(enc(max(lo, min(hi, px - rnd.randint(-3, TEX_W + 2))), rnd.randrange(1 << FRAC)))
                    tys.append(rnd.getrandbits(COORD_WIDTH))
                else:
                    txs.append(rnd.getrandbits(COORD_WIDTH))
                    tys.append(enc(max(lo, min(hi, py - rnd.randint(-3, TEX_H + 2))), rnd.randrange(1 << FRAC)))
            else:
                txs.append(rnd.getrandbits(COORD_WIDTH))
                tys.append(rnd.getrandbits(COORD_WIDTH))
            frames.append(rnd.getrandbits(FRAME_WIDTH))
        res = await step(dut, px, py, txs, tys, frames)
        for m in MODES:
            exp = model(m, px, py, txs, tys, frames)
            hits[m] += exp.valid
            check(f"{MODE_NAMES[m]} iteration {it}", res[m], exp,
                  f"px={px} py={py} txs={txs} tys={tys} frames={frames}")

    for m in MODES:      # the stimulus must exercise both outcomes
        assert 200 < hits[m] < 3800, f"{MODE_NAMES[m]}: {hits[m]} hits of 4000, stimulus is skewed"


# =========================================================================== #
# texture_band_multiplexer
#
# Object i owns the rows [BAND_LO + i*BAND_H, BAND_LO + (i+1)*BAND_H) and its sprite stays in them.
# The band of the pixel is found first, then only that object is tested, horizontally. Its valid flag
# means "in the band and in the horizontal range": the texture bounds the vertical range itself.
# =========================================================================== #

def band_of(py: int):
    for i in range(OBJECT_COUNT):
        if BAND_LO + i * BAND_H <= py < BAND_LO + (i + 1) * BAND_H:
            return i
    return None


def band_model(px, py, txs, tys, frames) -> Out:
    b = band_of(py)
    if b is None:
        return Out(px, py, 0, 0, 0, 0)
    dx = px - whole_of(txs[b])
    # the selected object is output whether or not x hits
    return Out(px, py, txs[b], tys[b], frames[b], int(0 <= dx < TEX_W))


def band_objects() -> tuple[list[int], list[int], list[int]]:
    """Distinct origins, one per band, sprites inside their bands."""
    txs = [enc(100 + 50 * i, i) for i in range(OBJECT_COUNT)]
    tys = [enc(BAND_LO + i * BAND_H + 2, 5) for i in range(OBJECT_COUNT)]
    frames = [(i + 1) % (1 << FRAME_WIDTH) for i in range(OBJECT_COUNT)]
    return txs, tys, frames


@cocotb.test()
async def test_band_pixel_passthrough(dut):
    """o_px / o_py are the registered inputs -- also outside of all bands, where the rest is zero."""
    await setup(dut)
    txs, tys, frames = band_objects()
    for px, py in [(7, 3), (3, 7), (500, BAND_LO - 1), (501, 250)]:
        res = (await step(dut, px, py, txs, tys, frames))[BAND]
        check(f"px={px} py={py}", res, Out(px, py, 0, 0, 0, 0))


@cocotb.test()
async def test_band_selects_object(dut):
    """A pixel in band i is tested against object i only: x inside object i hits, x inside
    another object's range does not."""
    await setup(dut)
    txs, tys, frames = band_objects()
    for b in range(OBJECT_COUNT):
        py = BAND_LO + b * BAND_H + 5
        for o in range(OBJECT_COUNT):
            px = 100 + 50 * o + 3                # inside object o's x range
            res = (await step(dut, px, py, txs, tys, frames))[BAND]
            check(f"band {b}, x of object {o}", res, Out(px, py, txs[b], tys[b], frames[b], int(o == b)))


@cocotb.test()
async def test_band_edges(dut):
    """First / last row of every band and the rows just outside of it: the owner of the row is tested."""
    await setup(dut)
    txs, tys, frames = band_objects()
    for b in range(OBJECT_COUNT):
        px = 100 + 50 * b + 1                    # inside object b's x range
        for py in (BAND_LO + b * BAND_H - 1, BAND_LO + b * BAND_H,
                   BAND_LO + (b + 1) * BAND_H - 1, BAND_LO + (b + 1) * BAND_H):
            res = (await step(dut, px, py, txs, tys, frames))[BAND]
            owner = band_of(py)
            exp = (Out(px, py, 0, 0, 0, 0) if owner is None
                   else Out(px, py, txs[owner], tys[owner], frames[owner], int(owner == b)))
            check(f"band {b} py={py} (owner {owner})", res, exp)


@cocotb.test()
async def test_band_outside_all_bands(dut):
    await setup(dut)
    txs, tys, frames = band_objects()
    top = BAND_LO + OBJECT_COUNT * BAND_H
    for py in (0, 1, BAND_LO - 1, top, top + 1, 250):
        res = (await step(dut, 105, py, txs, tys, frames))[BAND]
        check(f"py={py}", res, Out(105, py, 0, 0, 0, 0))


@cocotb.test()
async def test_band_x_edges_and_fraction(dut):
    """One pixel left / on / on / right of the sprite; the fraction is floored."""
    await setup(dut)
    for frac in (0, (1 << FRAC) - 1):
        txs, tys, frames = band_objects()
        txs[1] = enc(200, frac)
        py = BAND_LO + BAND_H + 5
        for px, hit in [(199, 0), (200, 1), (200 + TEX_W - 1, 1), (200 + TEX_W, 0)]:
            res = (await step(dut, px, py, txs, tys, frames))[BAND]
            check(f"frac {frac} px={px}", res, Out(px, py, txs[1], tys[1], frames[1], hit))


@cocotb.test()
async def test_band_negative_origin(dut):
    """An origin left of the screen must not wrap around."""
    await setup(dut)
    py = BAND_LO + 5
    for whole in (-5, -(TEX_W - 1), -TEX_W, -300):
        txs, tys, frames = band_objects()
        txs[0] = enc(whole)
        for px in (0, 1, TEX_W + whole - 1, TEX_W + whole):
            if px < 0:
                continue
            res = (await step(dut, px, py, txs, tys, frames))[BAND]
            check(f"origin {whole} px={px}", res.valid, int(0 <= px - whole < TEX_W))


@cocotb.test()
async def test_band_one_clock_latency(dut):
    await setup(dut)
    txs, tys, frames = band_objects()
    first = (await step(dut, 103, BAND_LO + 5, txs, tys, frames))[BAND]
    check("hit", first.valid, 1)
    await FallingEdge(dut.clk)
    await drive(dut, 500, BAND_LO + 5, txs, tys, frames)
    await Timer(2, "ns")
    check("held before the edge", sample(dut)[BAND], first)
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    check("valid after the edge", sample(dut)[BAND].valid, 0)


@cocotb.test()
async def test_band_reset_clears_outputs(dut):
    await setup(dut)
    txs, tys, frames = band_objects()
    res = (await step(dut, 103, BAND_LO + 5, txs, tys, frames))[BAND]
    check("hit before reset", res.valid, 1)
    res = (await step(dut, 103, BAND_LO + 5, txs, tys, frames, rst=1))[BAND]
    check("during reset", res, Out(0, 0, 0, 0, 0, 0))


@cocotb.test()
async def test_band_random_vs_model(dut):
    await setup(dut)
    rnd = random.Random(SEED)
    hits = 0
    top = BAND_LO + OBJECT_COUNT * BAND_H
    for it in range(3000):
        py = rnd.randint(BAND_LO - 5, top + 5) if rnd.random() < 0.8 else rnd.randint(0, (1 << SCREEN_COORD_WIDTH) - 1)
        px = rnd.randint(0, 600)
        txs, tys, frames = [], [], []
        for _ in range(OBJECT_COUNT):
            if rnd.random() < 0.6:
                txs.append(enc(max(-512, min(511, px - rnd.randint(-3, TEX_W + 2))), rnd.randrange(1 << FRAC)))
            else:
                txs.append(rnd.getrandbits(COORD_WIDTH))
            tys.append(rnd.getrandbits(COORD_WIDTH))
            frames.append(rnd.getrandbits(FRAME_WIDTH))
        res = (await step(dut, px, py, txs, tys, frames))[BAND]
        exp = band_model(px, py, txs, tys, frames)
        hits += exp.valid
        check(f"iteration {it}", res, exp, f"px={px} py={py} txs={txs} tys={tys} frames={frames}")
    assert 300 < hits < 2700, f"{hits} hits of 3000, stimulus is skewed"

"""Tests for texture_band_multiplexer: the object is chosen by the row band of the pixel,
only that object is tested (horizontally), signed and fractional origins, one-clock
registered outputs, reset, and a randomised comparison against a Python model."""

import os
import random
from typing import NamedTuple

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

CLK_PERIOD_NS = 10
SEED = int(os.environ.get("SEED", 0))

# Defaults only: configure() replaces them with what the wrapper reports.
COORD_WIDTH = 16
SCREEN_COORD_WIDTH = 11
FRAC = 6
OBJECT_COUNT = 3
FRAME_WIDTH = 2
BAND_LO = 40
BAND_H = 20
TEX_W = 16


class Out(NamedTuple):
    px: int
    py: int
    tx: int
    ty: int
    frame: int
    valid: int


def getint(sig, name: str) -> int:
    try:
        return int(sig.value)
    except ValueError as exc:
        raise ValueError(f"{name} is not 0/1 (value {sig.value!r})") from exc


def check(name: str, got, exp, ctx: str = ""):
    assert got == exp, f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: got {got}, expected {exp}"


def configure(dut):
    global COORD_WIDTH, SCREEN_COORD_WIDTH, FRAC, OBJECT_COUNT, FRAME_WIDTH, BAND_LO, BAND_H, TEX_W
    COORD_WIDTH = getint(dut.dbg_coord_width, "dbg_coord_width")
    SCREEN_COORD_WIDTH = getint(dut.dbg_screen_coord_width, "dbg_screen_coord_width")
    FRAC = getint(dut.dbg_frac_width, "dbg_frac_width")
    OBJECT_COUNT = getint(dut.dbg_object_count, "dbg_object_count")
    FRAME_WIDTH = getint(dut.dbg_frame_width, "dbg_frame_width")
    BAND_LO = getint(dut.dbg_band_lo, "dbg_band_lo")
    BAND_H = getint(dut.dbg_band_h, "dbg_band_h")
    TEX_W = getint(dut.dbg_tex_width, "dbg_tex_width")


def enc(whole: int, frac: int = 0) -> int:
    return ((whole << FRAC) | frac) & ((1 << COORD_WIDTH) - 1)


def whole_of(raw: int) -> int:
    if raw >= 1 << (COORD_WIDTH - 1):
        raw -= 1 << COORD_WIDTH
    return raw >> FRAC


def pack(vals, width):
    out = 0
    for i, v in enumerate(vals):
        out |= (v & ((1 << width) - 1)) << (i * width)
    return out


def band_of(py: int):
    for i in range(OBJECT_COUNT):
        if BAND_LO + i * BAND_H <= py < BAND_LO + (i + 1) * BAND_H:
            return i
    return None


def model(px, py, txs, tys, frames) -> Out:
    b = band_of(py)
    if b is None:
        return Out(px, py, 0, 0, 0, 0)
    dx = px - whole_of(txs[b])
    # the outputs of the selected object are given whether or not x hits
    return Out(px, py, txs[b], tys[b], frames[b], int(0 <= dx < TEX_W))


async def step(dut, px, py, txs, tys, frames, rst: int = 0) -> Out:
    """One input set for one clock; returns the registered outputs right after the edge."""
    await FallingEdge(dut.clk)
    dut.rst.value = rst
    dut.px.value = px
    dut.py.value = py
    dut.txs.value = pack(txs, COORD_WIDTH)
    dut.tys.value = pack(tys, COORD_WIDTH)
    dut.frames.value = pack(frames, FRAME_WIDTH)
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    return sample(dut)


def sample(dut) -> Out:
    return Out(getint(dut.o_px, "o_px"), getint(dut.o_py, "o_py"), getint(dut.o_tx, "o_tx"),
               getint(dut.o_ty, "o_ty"), getint(dut.o_frame, "o_frame"), getint(dut.o_valid, "o_valid"))


def objects():
    """Distinct origins, one per band, sprites inside their bands."""
    txs = [enc(100 + 50 * i, i) for i in range(OBJECT_COUNT)]
    tys = [enc(BAND_LO + i * BAND_H + 2, 5) for i in range(OBJECT_COUNT)]
    frames = [(i + 1) % (1 << FRAME_WIDTH) for i in range(OBJECT_COUNT)]
    return txs, tys, frames


async def setup(dut):
    await Timer(1, "ns")
    configure(dut)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start())
    txs, tys, frames = objects()
    dut.rst.value = 1
    dut.px.value = 0
    dut.py.value = 0
    dut.txs.value = pack(txs, COORD_WIDTH)
    dut.tys.value = pack(tys, COORD_WIDTH)
    dut.frames.value = pack(frames, FRAME_WIDTH)
    for _ in range(3):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst.value = 0


@cocotb.test()
async def test_reset_state(dut):
    await setup(dut)
    check("reset output", sample(dut), Out(0, 0, 0, 0, 0, 0))


@cocotb.test()
async def test_band_selects_object(dut):
    """A pixel in band i is tested against object i only: x inside object i hits, x inside
    another object's range does not."""
    await setup(dut)
    txs, tys, frames = objects()
    for b in range(OBJECT_COUNT):
        py = BAND_LO + b * BAND_H + 5
        for o in range(OBJECT_COUNT):
            px = 100 + 50 * o + 3                # inside object o's x range
            res = await step(dut, px, py, txs, tys, frames)
            exp = Out(px, py, txs[b], tys[b], frames[b], int(o == b))
            check(f"band {b}, x of object {o}", res, exp)


@cocotb.test()
async def test_band_edges(dut):
    """First / last row of every band hit, the rows just outside of the whole range do not."""
    await setup(dut)
    txs, tys, frames = objects()
    for b in range(OBJECT_COUNT):
        px = 100 + 50 * b + 1
        for py, inside in [(BAND_LO + b * BAND_H - 1, b > 0),               # last row of the band below
                           (BAND_LO + b * BAND_H, True),
                           (BAND_LO + (b + 1) * BAND_H - 1, True),
                           (BAND_LO + (b + 1) * BAND_H, b < OBJECT_COUNT - 1)]:   # first row of the band above
            res = await step(dut, px, py, txs, tys, frames)
            owner = band_of(py)
            if inside:
                # in a neighbouring band the pixel is tested against the neighbour's x
                exp_valid = int(owner == b)
                check(f"band {b} py={py} owner", owner is not None, True)
                check(f"band {b} py={py} valid", res.valid, exp_valid)
            else:
                check(f"py={py} outside of all bands", res, Out(px, py, 0, 0, 0, 0))


@cocotb.test()
async def test_outside_all_bands(dut):
    await setup(dut)
    txs, tys, frames = objects()
    top = BAND_LO + OBJECT_COUNT * BAND_H
    for py in (0, 1, BAND_LO - 1, top, top + 1, 250):
        res = await step(dut, 105, py, txs, tys, frames)
        check(f"py={py}", res, Out(105, py, 0, 0, 0, 0))


@cocotb.test()
async def test_x_edges_and_fraction(dut):
    """One pixel left / on / on / right of the sprite; the fraction is floored."""
    await setup(dut)
    for frac in (0, (1 << FRAC) - 1):
        txs, tys, frames = objects()
        txs[1] = enc(200, frac)
        py = BAND_LO + BAND_H + 5
        for px, hit in [(199, 0), (200, 1), (200 + TEX_W - 1, 1), (200 + TEX_W, 0)]:
            res = await step(dut, px, py, txs, tys, frames)
            check(f"frac {frac} px={px}", res, Out(px, py, txs[1], tys[1], frames[1], hit))


@cocotb.test()
async def test_negative_origin(dut):
    """An origin left of the screen must not wrap around."""
    await setup(dut)
    py = BAND_LO + 5
    for whole in (-5, -(TEX_W - 1), -TEX_W, -300):
        txs, tys, frames = objects()
        txs[0] = enc(whole)
        for px in (0, 1, TEX_W + whole - 1, TEX_W + whole):
            if px < 0:
                continue
            res = await step(dut, px, py, txs, tys, frames)
            check(f"origin {whole} px={px}", res.valid, int(0 <= px - whole < TEX_W))


@cocotb.test()
async def test_one_clock_latency(dut):
    await setup(dut)
    txs, tys, frames = objects()
    first = await step(dut, 103, BAND_LO + 5, txs, tys, frames)
    check("hit", first.valid, 1)
    await FallingEdge(dut.clk)
    dut.px.value = 500
    await Timer(2, "ns")
    check("held before the edge", sample(dut), first)
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    check("valid after the edge", sample(dut).valid, 0)


@cocotb.test()
async def test_reset_clears_outputs(dut):
    await setup(dut)
    txs, tys, frames = objects()
    res = await step(dut, 103, BAND_LO + 5, txs, tys, frames)
    check("hit before reset", res.valid, 1)
    res = await step(dut, 103, BAND_LO + 5, txs, tys, frames, rst=1)
    check("during reset", res, Out(0, 0, 0, 0, 0, 0))


@cocotb.test()
async def test_random_vs_model(dut):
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
        res = await step(dut, px, py, txs, tys, frames)
        exp = model(px, py, txs, tys, frames)
        hits += exp.valid
        check(f"iteration {it}", res, exp, f"px={px} py={py} txs={txs} tys={tys} frames={frames}")
    assert 300 < hits < 2700, f"{hits} hits of 3000, stimulus is skewed"

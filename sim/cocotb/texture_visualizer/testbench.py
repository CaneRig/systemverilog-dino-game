"""Tests for every tex_* texture module: reset, consistency, out-of-bounds
sampling, and looped/random frame indexing.

Headless by default. Set TEX_GUI=1 to launch the pygame viewer in a separate
process, pick a texture from the list and step through its frames.
"""

import json
import os
import random
import subprocess
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

HERE = Path(__file__).parent


def _load_modules() -> list[dict]:
    """Read the manifest and fail loudly if the RTL has moved on since."""
    path = HERE / "modules.json"
    if not path.exists():
        raise RuntimeError(f"{path.name} missing -- run {HERE.name}/run.py")
    mods = json.loads(path.read_text())
    try:
        sys.path.insert(0, str(HERE))
        import gen_dut
        live = [m["name"] for m in gen_dut.find()]
    except Exception:
        return mods                      # can't re-scan; trust the manifest
    if live != [m["name"] for m in mods]:
        raise RuntimeError(
            "dut.sv is stale: RTL has "
            f"{live}\nbut this build was elaborated with "
            f"{[m['name'] for m in mods]}\n"
            f"Re-run with: python3 sim/cocotb/{HERE.name}/run.py"
        )
    return mods


MODS = _load_modules()

CLK_PERIOD_NS = 10
SEED = int(os.environ.get("SEED", 0))
GUI = os.environ.get("TEX_GUI", "0") == "1"

# Sprite origin, in whole pixels. Large enough that a texture coordinate of
# -MARGIN still maps to a non-negative (unsigned) screen coordinate.
BASE = 512
MARGIN = 4
FRAC = 8  # dino_pkg::FRACTIONAL_PART_WIDTH

# Pixel codes shared with viewer.py
TRANSPARENT, C_NONE, C_BG, C_FG = 0, 1, 2, 3


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def val(sig, name: str) -> int:
    """int() of a signal, with the signal name in the error on X/Z."""
    try:
        return int(sig.value)
    except ValueError as e:
        raise ValueError(f"{name} is X/Z: {sig.value}") from e


def check(name: str, got, exp, ctx: str = "") -> None:
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: "
        f"got {got}, expected {exp}"
    )


async def setup(dut, *, seed: int = SEED):
    """Start the clock, apply reset, leave the dut idle."""
    random.seed(seed)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, units="ns").start())
    dut.rst.value = 1
    dut.i_valid.value = 0
    dut.sel.value = 0
    dut.i_frame.value = 0
    dut.i_px.value = 0
    dut.i_py.value = 0
    dut.i_tx.value = BASE << FRAC
    dut.i_ty.value = BASE << FRAC
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)


async def sample(dut, sel: int, frame: int, u: int, v: int) -> tuple[int, int, int]:
    """Sample texture-space texel (u, v). Returns (valid, color, trnsp)."""
    await FallingEdge(dut.clk)
    dut.sel.value = sel
    dut.i_frame.value = frame
    dut.i_valid.value = 1
    dut.i_px.value = BASE + u
    dut.i_py.value = BASE + v
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    return (val(dut.o_valid, "o_valid"),
            val(dut.o_color, "o_color"),
            val(dut.o_trnsp, "o_trnsp"))


def code(color: int, trnsp: int) -> int:
    return TRANSPARENT if trnsp else (C_NONE, C_BG, C_FG)[min(color, 2)]


async def grab(dut, idx: int, frame: int, margin: int = MARGIN) -> list[list[int]]:
    """Render one frame of texture `idx` into a grid of pixel codes."""
    m = MODS[idx]
    rows = []
    for v in range(-margin, m["height"] + margin):
        row = []
        for u in range(-margin, m["width"] + margin):
            _, c, t = await sample(dut, idx, frame, u, v)
            row.append(code(c, t))
        rows.append(row)
    return rows


def nframes(m: dict) -> int:
    return 1 << m["frame_bits"] if m["frame_bits"] else 1


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

@cocotb.test()
async def test_reset(dut):
    """Reset forces o_valid low and o_trnsp high on every texture."""
    await setup(dut)
    for idx, m in enumerate(MODS):
        await FallingEdge(dut.clk)
        dut.rst.value = 1
        dut.sel.value = idx
        dut.i_valid.value = 1
        await ClockCycles(dut.clk, 2)
        await FallingEdge(dut.clk)
        check("o_valid", val(dut.o_valid, "o_valid"), 0, f"{m['name']} in reset")
        check("o_trnsp", val(dut.o_trnsp, "o_trnsp"), 1, f"{m['name']} in reset")
        dut.rst.value = 0
        await ClockCycles(dut.clk, 2)


@cocotb.test()
async def test_valid_gating(dut):
    """o_valid tracks i_valid with one cycle of latency."""
    await setup(dut)
    for idx, m in enumerate(MODS):
        for want in (1, 0, 1, 1, 0):
            await FallingEdge(dut.clk)
            dut.sel.value = idx
            dut.i_valid.value = want
            dut.i_px.value = BASE
            dut.i_py.value = BASE
            await RisingEdge(dut.clk)
            await FallingEdge(dut.clk)
            check("o_valid", val(dut.o_valid, "o_valid"), want,
                  f"{m['name']}, i_valid={want}")


@cocotb.test()
async def test_consistency(dut):
    """Re-sampling the same texel returns the same pixel."""
    await setup(dut)
    for idx, m in enumerate(MODS):
        first = await grab(dut, idx, 0, margin=1)
        again = await grab(dut, idx, 0, margin=1)
        check("frame", again, first, f"{m['name']} resampled")
        dut._log.info(f"{m['name']}: consistent over {len(first)} rows")


@cocotb.test()
async def test_out_of_bounds(dut):
    """Texels far outside the sprite are transparent, in both directions."""
    await setup(dut)
    span = 300
    for idx, m in enumerate(MODS):
        v = m["height"] // 2
        for u in list(range(-span, -span + 20)) + list(range(span - 20, span)):
            _, c, t = await sample(dut, idx, 0, u, v)
            check("o_trnsp", t, 1, f"{m['name']} at u={u}, v={v}")
        # and vertically
        u = m["width"] // 2
        for v2 in (-span, -1, m["height"], span):
            _, c, t = await sample(dut, idx, 0, u, v2)
            check("o_trnsp", t, 1, f"{m['name']} at u={u}, v={v2}")


@cocotb.test()
async def test_frames_looped(dut):
    """Looping through frames in order reproduces each frame identically."""
    await setup(dut)
    for idx, m in enumerate(MODS):
        n = nframes(m)
        first = [await grab(dut, idx, f, margin=1) for f in range(n)]
        second = [await grab(dut, idx, f, margin=1) for f in range(n)]
        for f in range(n):
            check("frame", second[f], first[f], f"{m['name']} frame {f}, second pass")
        dut._log.info(f"{m['name']}: {n} frame(s) stable over two passes")


@cocotb.test()
async def test_frames_random(dut):
    """Random frame order gives the same image as sequential order."""
    await setup(dut)
    for idx, m in enumerate(MODS):
        n = nframes(m)
        ref = {f: await grab(dut, idx, f, margin=1) for f in range(n)}
        for i in range(30):
            f = random.randrange(n)
            got = await grab(dut, idx, f, margin=1)
            check("frame", got, ref[f], f"{m['name']} frame {f}, iter {i}, seed {SEED}")


@cocotb.test()
async def test_reset_mid_operation(dut):
    """Reset asserted mid-sweep clears the outputs and the sweep recovers."""
    await setup(dut)
    for idx, m in enumerate(MODS):
        ref = await grab(dut, idx, 0, margin=1)
        await sample(dut, idx, 0, 0, 0)
        await FallingEdge(dut.clk)
        dut.rst.value = 1
        await ClockCycles(dut.clk, 2)
        await FallingEdge(dut.clk)
        check("o_valid", val(dut.o_valid, "o_valid"), 0, f"{m['name']} mid-sweep reset")
        dut.rst.value = 0
        await ClockCycles(dut.clk, 2)
        after = await grab(dut, idx, 0, margin=1)
        check("frame", after, ref, f"{m['name']} after mid-sweep reset")


@cocotb.test(timeout_time=600, timeout_unit="sec")
async def test_viewer(dut):
    """Interactive pygame viewer; skipped unless TEX_GUI=1."""
    if not GUI:
        dut._log.info("TEX_GUI unset, skipping viewer")
        return

    proc = subprocess.Popen(
        [sys.executable, os.environ.get("TEX_VIEWER", str(HERE / "viewer.py"))],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
    )

    def send(obj) -> None:
        proc.stdin.write(json.dumps(obj) + "\n")
        proc.stdin.flush()

    await setup(dut)
    send({"type": "modules", "mods": MODS})

    for _ in range(10000):
        line = proc.stdout.readline()
        if not line:
            break
        req = json.loads(line)
        if req["cmd"] == "quit":
            break
        if req["cmd"] == "open":
            idx, frame = req["idx"], req.get("frame", 0)
            m = MODS[idx]
            dut._log.info(f"viewer: rendering {m['name']} frame {frame}")
            send({"type": "image", "idx": idx, "name": m["name"], "frame": frame,
                  "margin": MARGIN, "pixels": await grab(dut, idx, frame)})

    proc.stdin.close()
    proc.wait(timeout=10)
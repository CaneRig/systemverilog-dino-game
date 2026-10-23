"""Tests for vga_signal_generator: the 640x480 @ 60 Hz timing (800x525 clocks per frame), the active
low sync pulses, the picture window and the game coordinates ((0, 0) at the bottom-left, the picture
centered on the visible area, its first column is game column NO_RENDER_X_BORDERS).

Assumed DUT (dut.sv): clk / rst in; x, y, new_frame, in_render, hs, vs out (one clock after the
internal pixel counters, all aligned); the package constants come from the dbg_* ports.

One frame is recorded clock by clock from the first new_frame pulse (the first pixel of a frame) and
every property is checked against that record.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly

CLK_PERIOD_NS = 40            # 25 MHz pixel clock

H_TOTAL, V_TOTAL = 800, 525
H_VISIBLE, V_VISIBLE = 640, 480
H_PORCH, V_PORCH = 16, 10
H_PULSE, V_PULSE = 96, 2
FRAME = H_TOTAL * V_TOTAL


def val(sig, name: str) -> int:
    try:
        return int(sig.value)
    except ValueError as exc:
        raise AssertionError(f"{name} is not a valid value: {sig.value}") from exc


async def setup(dut):
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, unit="ns", impl="gpi").start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0


async def record(dut, clocks: int):
    """Per clock (sampled at the falling edge): (x, y, new_frame, in_render, hs, vs)."""
    out = []
    for _ in range(clocks):
        await FallingEdge(dut.clk)
        out.append((val(dut.x, "x"), val(dut.y, "y"), val(dut.new_frame, "new_frame"),
                    val(dut.in_render, "in_render"), val(dut.hs, "hs"), val(dut.vs, "vs")))
    return out


async def consts(dut):
    await ReadOnly()
    c = {"w": val(dut.dbg_screen_width, "dbg_screen_width"),
         "wp": val(dut.dbg_screen_width_pure, "dbg_screen_width_pure"),
         "h": val(dut.dbg_screen_heigh, "dbg_screen_heigh"),
         "border": val(dut.dbg_no_render_x_borders, "dbg_no_render_x_borders")}
    await FallingEdge(dut.clk)
    return c


def frame_from_first_pulse(rec):
    """The pulse positions and the records of one whole frame, from the first new_frame pulse
    (pixel 0, 0) on."""
    starts = [i for i, r in enumerate(rec) if r[2]]
    assert len(starts) >= 2, f"{len(starts)} new_frame pulses in {len(rec)} clocks"
    return starts, rec[starts[0]:starts[0] + FRAME]


@cocotb.test(timeout_time=2, timeout_unit="sec")
async def test_reset_levels(dut):
    """In reset the outputs are idle: sync lines high (inactive), not in the picture, no new frame."""
    await setup(dut)
    dut.rst.value = 1
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    got = (val(dut.hs, "hs"), val(dut.vs, "vs"), val(dut.in_render, "in_render"),
           val(dut.new_frame, "new_frame"))
    assert got == (1, 1, 0, 0), f"(hs, vs, in_render, new_frame) in reset: {got}, expected (1, 1, 0, 0)"
    dut.rst.value = 0


@cocotb.test(timeout_time=120, timeout_unit="sec")
async def test_frame_timing_and_sync(dut):
    """new_frame is one clock wide every 800 x 525 clocks; hs is low for exactly 96 clocks at x = 656
    of every line, vs for exactly 2 lines at y = 490; in_render covers the centered picture only."""
    await setup(dut)
    c = await consts(dut)
    rec = await record(dut, 2 * FRAME + 10)
    starts, fr = frame_from_first_pulse(rec)
    assert starts[1] - starts[0] == FRAME, f"new_frame period {starts[1] - starts[0]} clocks, expected {FRAME}"
    assert all(not rec[s + 1][2] for s in starts[:2]), "new_frame is wider than one clock"

    spacing_x, spacing_y = (H_VISIBLE - c["wp"]) // 2, (V_VISIBLE - c["h"]) // 2
    hs_low_x = range(H_VISIBLE + H_PORCH, H_VISIBLE + H_PORCH + H_PULSE)
    vs_low_y = range(V_VISIBLE + V_PORCH, V_VISIBLE + V_PORCH + V_PULSE)
    picture = 0
    for i, (x, y, nf, inr, hs, vs) in enumerate(fr):
        px, py = i % H_TOTAL, i // H_TOTAL                      # the VGA pixel of this clock
        assert hs == (0 if px in hs_low_x else 1), \
            f"hs={hs} at VGA pixel ({px}, {py}), low expected for x in {hs_low_x}"
        assert vs == (0 if py in vs_low_y else 1), \
            f"vs={vs} at VGA pixel ({px}, {py}), low expected for y in {vs_low_y}"
        in_pic = spacing_x <= px < spacing_x + c["wp"] and spacing_y <= py < spacing_y + c["h"]
        assert inr == int(in_pic), (
            f"in_render={inr} at VGA pixel ({px}, {py}), the picture is x {spacing_x}.."
            f"{spacing_x + c['wp'] - 1}, y {spacing_y}..{spacing_y + c['h'] - 1}")
        picture += inr
    assert picture == c["wp"] * c["h"], f"{picture} picture pixels, expected {c['wp'] * c['h']}"


@cocotb.test(timeout_time=120, timeout_unit="sec")
async def test_game_coordinates(dut):
    """Inside the picture x runs border .. SCREEN_WIDTH - 1 left to right and y runs SCREEN_HEIGH - 1 .. 0
    from the top line down ((0, 0) is the bottom-left); outside it x = y = 0."""
    await setup(dut)
    c = await consts(dut)
    rec = await record(dut, 2 * FRAME + 10)
    _, fr = frame_from_first_pulse(rec)
    spacing_x, spacing_y = (H_VISIBLE - c["wp"]) // 2, (V_VISIBLE - c["h"]) // 2
    seen = set()
    for i, (x, y, nf, inr, hs, vs) in enumerate(fr):
        px, py = i % H_TOTAL, i // H_TOTAL
        if inr:
            ex, ey = px - spacing_x + c["border"], (c["h"] - 1) - (py - spacing_y)
            assert (x, y) == (ex, ey), \
                f"game pixel ({x}, {y}) at VGA pixel ({px}, {py}), expected ({ex}, {ey})"
            seen.add((x, y))
        else:
            assert (x, y) == (0, 0), \
                f"outside the picture ({px}, {py}) the game pixel is ({x}, {y}), expected (0, 0)"
    xs, ys = [p[0] for p in seen], [p[1] for p in seen]
    assert min(xs) == c["border"] and max(xs) == c["w"] - 1, f"x range {min(xs)}..{max(xs)}"
    assert min(ys) == 0 and max(ys) == c["h"] - 1, f"y range {min(ys)}..{max(ys)}"
    assert len(seen) == c["wp"] * c["h"], f"{len(seen)} distinct game pixels, expected {c['wp'] * c['h']}"


@cocotb.test(timeout_time=60, timeout_unit="sec")
async def test_reset_restarts_the_frame(dut):
    """A reset in the middle of a frame restarts the scan: a new frame starts right after the release and the next one a whole frame later."""
    await setup(dut)
    await ClockCycles(dut.clk, 12345)
    await FallingEdge(dut.clk)
    dut.rst.value = 1
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    rec = await record(dut, FRAME + 10)
    starts = [i for i, r in enumerate(rec) if r[2]]
    # the scan starts at pixel (0, 0) right after the release, and the next frame starts FRAME clocks later
    assert len(starts) == 2 and starts[0] <= 2, f"new_frame pulses after the reset at clocks {starts}"
    assert starts[1] - starts[0] == FRAME,         f"second new_frame {starts[1] - starts[0]} clocks after the first, expected {FRAME}"

"""Interactive front-end for game_logic.

    python test.py game_logic_interactive

The window runs in its own process (gui_proc.py) and exchanges one JSON line per
frame with this testbench through gui_link.GuiLink. pygame is never imported
into the simulator's embedded interpreter: that interpreter runs testcases on
cocotb's scheduler thread, and SDL will not create a window off the main thread.

Keys: UP = jump, DOWN = duck, ENTER = pause, R = reset, C = collider overlay,
D = debug panel, ESC = quit.
"""

import os
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

sys.path.insert(0, str(Path(__file__).parent))

from decode import (  # noqa: E402
    GAME_GAMEOVER,
    GAME_IDLE,
    GAME_PAUSED,
    raw_snapshot,
    sig,
)
from gui_link import GuiClosed, GuiLink  # noqa: E402

CLK_PERIOD_NS = 10

# Clock cycles around each game tick. The design has registered stages
# (aabb_test -> collision_tester -> game_state_controller), so a tick needs a
# few idle cycles before its consequences are visible.
CYCLES_PER_TICK = 8


async def setup(dut):
    """Start the clock, apply reset, leave the DUT idle with all keys released."""
    cocotb.start_soon(Clock(dut.i_clk, CLK_PERIOD_NS, units="ns").start())
    dut.i_rst.value = 1
    dut.i_tick.value = 0
    dut.i_jump.value = 0
    dut.i_duck.value = 0
    dut.i_pause.value = 0
    await ClockCycles(dut.i_clk, 5)
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await ClockCycles(dut.i_clk, 3)


async def pulse_reset(dut):
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 1
    await ClockCycles(dut.i_clk, 4)
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await ClockCycles(dut.i_clk, 3)


async def tick(dut):
    """Pulse the game tick once, then let the registered stages settle.

    game_logic never connects gametick_generator.o_tick, so the internal
    game_tick net is undriven; dut.sv forces it from i_tick.
    """
    await FallingEdge(dut.i_clk)
    dut.i_tick.value = 1
    await FallingEdge(dut.i_clk)
    dut.i_tick.value = 0
    await ClockCycles(dut.i_clk, CYCLES_PER_TICK - 1)


@cocotb.test()
async def test_interactive(dut):
    """Playable pygame front-end: UP jump, DOWN duck, ENTER pause, R reset."""
    max_frames = int(os.environ.get("MAX_FRAMES", 60 * 60 * 10))  # 10 minutes

    await setup(dut)
    link = GuiLink(log=dut._log)
    dut._log.info(
        "interactive session started -- UP jump, DOWN duck, ENTER pause, "
        "R reset, C colliders, D debug panel, ESC quit"
    )

    keys = {"jump": 0, "duck": 0, "pause": 0, "reset": 0}
    reason = f"frame budget of {max_frames} reached"

    try:
        for _ in range(max_frames):
            if keys["reset"]:
                await pulse_reset(dut)

            await FallingEdge(dut.i_clk)
            dut.i_jump.value = keys["jump"]
            dut.i_duck.value = keys["duck"]
            dut.i_pause.value = keys["pause"]

            # One game tick per displayed frame, unless the FSM says the world
            # is frozen -- that mirrors should_play gating the tick generator.
            frozen = sig(dut.o_game_state, "o_game_state") in (
                GAME_IDLE, GAME_PAUSED, GAME_GAMEOVER
            )
            if frozen:
                await ClockCycles(dut.i_clk, CYCLES_PER_TICK)
            else:
                await tick(dut)

            # ENTER arrives as a one-frame pulse; drop it again so the edge
            # detector in game_state_controller sees a real 0->1->0 sequence.
            if keys["pause"]:
                await FallingEdge(dut.i_clk)
                dut.i_pause.value = 0
                await ClockCycles(dut.i_clk, 2)

            await ReadOnly()
            frame = raw_snapshot(dut)
            await RisingEdge(dut.i_clk)

            # Blocks until the GUI has drawn the frame and paced itself to
            # 60 fps, which is what keeps the simulation at real-time speed.
            keys = link.exchange(frame)
    except GuiClosed as exc:
        reason = str(exc)
    finally:
        link.close()

    dut._log.info("interactive session ended after %d frames (%s)",
                  link.frames, reason)

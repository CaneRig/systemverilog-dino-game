"""Tests for game_state_controller: FSM transitions, pause, game over, session reset."""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer

CLK_PERIOD_NS = 10
SETTLE_NS = 1  # let non-blocking updates settle before sampling
SEED = int(os.environ.get("SEED", 0))

IDLE = "GAME_IDLE"
RUNNING = "GAME_RUNNING"
PAUSED = "GAME_PAUSED"
GAMEOVER = "GAME_GAMEOVER"

ALL_STATES = (IDLE, RUNNING, PAUSED, GAMEOVER)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def get_int(sig, name: str) -> int:
    """int(sig.value) with an X/Z error that names the offending signal."""
    try:
        return int(sig.value)
    except ValueError as exc:
        raise AssertionError(
            f"{name} is X/Z (raw = {sig.value!r}) - the output is undriven or "
            f"uninitialised, so no value can be checked"
        ) from exc


def read_state(dut) -> str:
    """Decode o_state into a game_state_t name, independent of the encoding."""
    decode = {
        IDLE: int(dut.o_is_idle.value),
        RUNNING: int(dut.o_is_running.value),
        PAUSED: int(dut.o_is_paused.value),
        GAMEOVER: int(dut.o_is_gameover.value),
    }
    hot = [name for name, val in decode.items() if val]
    if len(hot) != 1:
        raise AssertionError(
            f"o_state does not decode to exactly one game_state_t value: "
            f"raw o_state = {dut.o_state.value!r}, decode = {decode}"
        )
    return hot[0]


def read_outputs(dut) -> dict:
    return {
        "state": read_state(dut),
        "paused": get_int(dut.o_paused, "o_paused"),
        "session_rst": get_int(dut.o_session_rst, "o_session_rst"),
    }


def check(name: str, got, exp, ctx: str = ""):
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: "
        f"got {got}, expected {exp} [seed {SEED}]"
    )


def stim_str(jump, duck, pause, gameover) -> str:
    return (
        f"i_jump={jump} i_duck={duck} i_pause={pause} i_gameover={gameover}"
    )


async def apply_reset(dut):
    """Pulse i_rst with all inputs low and leave the DUT idle."""
    await FallingEdge(dut.i_clk)
    dut.i_jump.value = 0
    dut.i_duck.value = 0
    dut.i_pause.value = 0
    dut.i_gameover.value = 0
    dut.i_rst.value = 1
    await ClockCycles(dut.i_clk, 3)
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await ClockCycles(dut.i_clk, 2)
    await Timer(SETTLE_NS, units="ns")


async def setup(dut, *, seed: int = SEED):
    """Start the clock, apply reset, leave the DUT idle with all inputs low."""
    random.seed(seed)
    dut.i_jump.value = 0
    dut.i_duck.value = 0
    dut.i_pause.value = 0
    dut.i_gameover.value = 0
    dut.i_rst.value = 1
    cocotb.start_soon(Clock(dut.i_clk, CLK_PERIOD_NS, units="ns").start())
    await apply_reset(dut)


async def step(dut, jump=0, duck=0, pause=0, gameover=0, n: int = 1) -> dict:
    """Drive inputs on the falling edge, advance n clocks, sample after the rise."""
    for _ in range(n):
        await FallingEdge(dut.i_clk)
        dut.i_jump.value = jump
        dut.i_duck.value = duck
        dut.i_pause.value = pause
        dut.i_gameover.value = gameover
        await RisingEdge(dut.i_clk)
        await Timer(SETTLE_NS, units="ns")
    return read_outputs(dut)


async def expect_step(dut, exp_state, *, jump=0, duck=0, pause=0, gameover=0,
                      exp_paused=None, exp_session_rst=None, ctx=""):
    """One clock of stimulus, then check the whole output vector."""
    stim = stim_str(jump, duck, pause, gameover)
    where = f"{stim}{', ' + ctx if ctx else ''}"
    out = await step(dut, jump=jump, duck=duck, pause=pause, gameover=gameover)
    check("o_state", out["state"], exp_state, where)
    if exp_paused is None:
        exp_paused = int(exp_state == PAUSED)
    check("o_paused", out["paused"], exp_paused, where)
    if exp_session_rst is not None:
        check("o_session_rst", out["session_rst"], exp_session_rst, where)
    return out


async def goto_running(dut):
    """IDLE -> RUNNING via a one-cycle jump pulse, then release the input."""
    await step(dut, jump=1)
    await step(dut)  # inputs low again


async def goto_gameover(dut):
    await goto_running(dut)
    await step(dut, gameover=1)
    await step(dut)


async def goto_paused(dut):
    await goto_running(dut)
    await step(dut, pause=1)
    await step(dut)


# --------------------------------------------------------------------------- #
# Reference model (no model/ file was supplied for this module)
# --------------------------------------------------------------------------- #

class GameStateModel:
    """Intended behaviour of game_state_controller, one call == one clock edge.

    i_jump / i_duck / i_pause are edge events (only a 0->1 transition acts),
    i_gameover is a level. o_paused is `state == GAME_PAUSED` and
    o_session_rst is a one-cycle pulse coincident with the
    GAME_GAMEOVER -> GAME_RUNNING move.
    """

    def __init__(self):
        self.state = IDLE
        self.session_rst = 0
        self.prev = {"jump": 0, "duck": 0, "pause": 0}

    def reset(self):
        self.state = IDLE
        self.session_rst = 0
        self.prev = {"jump": 0, "duck": 0, "pause": 0}
        return self.outputs()

    def outputs(self) -> dict:
        return {
            "state": self.state,
            "paused": int(self.state == PAUSED),
            "session_rst": self.session_rst,
        }

    def step(self, jump=0, duck=0, pause=0, gameover=0) -> dict:
        jump_evt = jump & ~self.prev["jump"] & 1
        duck_evt = duck & ~self.prev["duck"] & 1
        pause_evt = pause & ~self.prev["pause"] & 1
        self.prev = {"jump": jump, "duck": duck, "pause": pause}

        nxt = self.state
        pulse = 0

        if self.state == IDLE:
            if jump_evt or duck_evt or pause_evt:
                nxt = RUNNING
        elif self.state == PAUSED:
            if pause_evt:
                nxt = RUNNING
        elif self.state == GAMEOVER:
            if jump_evt or duck_evt:
                nxt = RUNNING
                pulse = 1
        elif self.state == RUNNING:
            if pause_evt:
                nxt = PAUSED
            if gameover:  # collision wins over pause in the same cycle
                nxt = GAMEOVER

        self.state = nxt
        self.session_rst = pulse
        return self.outputs()


# --------------------------------------------------------------------------- #
# Reset
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_reset(dut):
    """After reset every output is driven to its idle value."""
    await setup(dut)
    raw = dut.o_state.value
    assert raw.is_resolvable, f"o_state is X/Z after reset (raw = {raw!r})"
    out = read_outputs(dut)
    check("o_state", out["state"], IDLE, "immediately after reset")
    check("o_paused", out["paused"], 0, "immediately after reset")
    check("o_session_rst", out["session_rst"], 0, "immediately after reset")


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_idle_holds_without_stimulus(dut):
    """GAME_IDLE is stable while no button is pressed."""
    await setup(dut)
    for cycle in range(10):
        await expect_step(dut, IDLE, ctx=f"cycle {cycle}")


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_state_changes_only_on_clock_edge(dut):
    """o_state is registered: it moves on i_clk, never combinationally on inputs."""
    await setup(dut)

    await FallingEdge(dut.i_clk)
    dut.i_jump.value = 1
    await Timer(CLK_PERIOD_NS // 4, units="ns")
    check("o_state", read_state(dut), IDLE, "i_jump high, before the rising edge")

    await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, units="ns")
    check("o_state", read_state(dut), RUNNING, "i_jump high, after one rising edge")


# --------------------------------------------------------------------------- #
# Transitions out of GAME_IDLE
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_idle_starts_on_jump(dut):
    """i_jump in GAME_IDLE starts the game."""
    await setup(dut)
    await expect_step(dut, RUNNING, jump=1)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_idle_starts_on_duck(dut):
    """i_duck in GAME_IDLE starts the game."""
    await setup(dut)
    await expect_step(dut, RUNNING, duck=1)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_idle_starts_on_pause(dut):
    """i_pause in GAME_IDLE starts the game (as coded in the RTL)."""
    await setup(dut)
    await expect_step(dut, RUNNING, pause=1)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_idle_ignores_gameover(dut):
    """i_gameover has no effect while the game has not started."""
    await setup(dut)
    for cycle in range(5):
        await expect_step(dut, IDLE, gameover=1, ctx=f"cycle {cycle}")


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_idle_start_no_session_reset(dut):
    """Starting from GAME_IDLE does not pulse o_session_rst."""
    await setup(dut)
    await expect_step(dut, RUNNING, jump=1, exp_session_rst=0)
    await expect_step(dut, RUNNING, exp_session_rst=0, ctx="cycle after start")


# --------------------------------------------------------------------------- #
# GAME_RUNNING
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_running_to_paused(dut):
    """i_pause in GAME_RUNNING pauses the game and raises o_paused."""
    await setup(dut)
    await goto_running(dut)
    await expect_step(dut, PAUSED, pause=1, exp_paused=1)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_running_to_gameover(dut):
    """i_gameover in GAME_RUNNING ends the session."""
    await setup(dut)
    await goto_running(dut)
    await expect_step(dut, GAMEOVER, gameover=1, exp_session_rst=0)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_running_ignores_jump_and_duck(dut):
    """Jump/duck do not change the game state while running."""
    await setup(dut)
    await goto_running(dut)
    await expect_step(dut, RUNNING, jump=1)
    await expect_step(dut, RUNNING, duck=1)
    await expect_step(dut, RUNNING, jump=1, duck=1)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_gameover_wins_over_pause(dut):
    """i_pause and i_gameover in the same cycle resolve to GAME_GAMEOVER."""
    await setup(dut)
    await goto_running(dut)
    await expect_step(dut, GAMEOVER, pause=1, gameover=1, exp_paused=0)


# --------------------------------------------------------------------------- #
# GAME_PAUSED
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_paused_resumes_on_pause(dut):
    """A second i_pause pulse resumes the game."""
    await setup(dut)
    await goto_paused(dut)
    await expect_step(dut, RUNNING, pause=1, exp_paused=0, exp_session_rst=0)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_paused_holds_on_jump_duck_gameover(dut):
    """Only i_pause leaves GAME_PAUSED; other inputs are ignored."""
    await setup(dut)
    await goto_paused(dut)
    await expect_step(dut, PAUSED, jump=1, exp_paused=1)
    await expect_step(dut, PAUSED, duck=1, exp_paused=1)
    await expect_step(dut, PAUSED, gameover=1, exp_paused=1)
    await expect_step(dut, PAUSED, jump=1, duck=1, gameover=1, exp_paused=1)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_paused_survives_gameover_pulse(dut):
    """A collision reported while paused must not end the session later."""
    await setup(dut)
    await goto_paused(dut)
    await expect_step(dut, PAUSED, gameover=1, exp_paused=1)
    await expect_step(dut, RUNNING, pause=1, exp_paused=0)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_pause_held_high_does_not_oscillate(dut):
    """Holding i_pause must pause once, not toggle RUNNING/PAUSED every cycle."""
    await setup(dut)
    await goto_running(dut)
    await expect_step(dut, PAUSED, pause=1, exp_paused=1, ctx="first cycle of held i_pause")
    for cycle in range(1, 6):
        await expect_step(dut, PAUSED, pause=1, exp_paused=1,
                          ctx=f"i_pause held for {cycle + 1} cycles")


# --------------------------------------------------------------------------- #
# GAME_GAMEOVER and the session reset pulse
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_gameover_holds_without_stimulus(dut):
    """GAME_GAMEOVER is stable until the player restarts."""
    await setup(dut)
    await goto_gameover(dut)
    for cycle in range(8):
        await expect_step(dut, GAMEOVER, exp_session_rst=0, ctx=f"cycle {cycle}")


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_gameover_ignores_pause(dut):
    """i_pause does not restart the game from GAME_GAMEOVER."""
    await setup(dut)
    await goto_gameover(dut)
    await expect_step(dut, GAMEOVER, pause=1, exp_session_rst=0)


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_gameover_restart_on_jump(dut):
    """i_jump restarts the game and pulses o_session_rst for exactly one cycle."""
    await setup(dut)
    await goto_gameover(dut)
    await expect_step(dut, RUNNING, jump=1, exp_session_rst=1)
    await expect_step(dut, RUNNING, exp_session_rst=0, ctx="cycle after restart")
    await expect_step(dut, RUNNING, exp_session_rst=0, ctx="two cycles after restart")


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_gameover_restart_on_duck(dut):
    """i_duck restarts the game and pulses o_session_rst for exactly one cycle."""
    await setup(dut)
    await goto_gameover(dut)
    await expect_step(dut, RUNNING, duck=1, exp_session_rst=1)
    await expect_step(dut, RUNNING, exp_session_rst=0, ctx="cycle after restart")


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_session_rst_pulse_with_input_held(dut):
    """o_session_rst stays one cycle wide even if i_jump is held high."""
    await setup(dut)
    await goto_gameover(dut)
    await expect_step(dut, RUNNING, jump=1, exp_session_rst=1)
    for cycle in range(1, 5):
        await expect_step(dut, RUNNING, jump=1, exp_session_rst=0,
                          ctx=f"i_jump held for {cycle + 1} cycles")


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_session_rst_repeats_every_restart(dut):
    """Every game-over -> restart produces a fresh o_session_rst pulse."""
    await setup(dut)
    await goto_running(dut)
    for round_idx in range(4):
        await expect_step(dut, GAMEOVER, gameover=1, exp_session_rst=0,
                          ctx=f"round {round_idx}")
        await expect_step(dut, RUNNING, jump=1, exp_session_rst=1,
                          ctx=f"round {round_idx}")
        await expect_step(dut, RUNNING, exp_session_rst=0, ctx=f"round {round_idx}")


# --------------------------------------------------------------------------- #
# Back-to-back and mid-operation reset
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_back_to_back_transitions(dut):
    """A new transition on every clock, with no idle cycle in between."""
    await setup(dut)
    await expect_step(dut, RUNNING, jump=1, ctx="idle -> running")
    await expect_step(dut, PAUSED, pause=1, ctx="running -> paused")
    # i_pause must fall for one cycle before it can be pressed again
    await expect_step(dut, PAUSED, pause=0, ctx="i_pause released while paused")
    await expect_step(dut, RUNNING, pause=1, ctx="paused -> running")
    await expect_step(dut, GAMEOVER, gameover=1, ctx="running -> gameover")
    await expect_step(dut, RUNNING, duck=1, exp_session_rst=1, ctx="gameover -> running")
    await expect_step(dut, GAMEOVER, gameover=1, exp_session_rst=0,
                      ctx="running -> gameover again")


@cocotb.test(timeout_time=20, timeout_unit="us")
async def test_all_inputs_simultaneously(dut):
    """All four inputs asserted at once still yields one well-defined next state."""
    await setup(dut)
    await expect_step(dut, RUNNING, jump=1, duck=1, pause=1, gameover=1,
                      ctx="from idle")
    await expect_step(dut, GAMEOVER, jump=1, duck=1, pause=1, gameover=1,
                      ctx="from running")


@cocotb.test(timeout_time=30, timeout_unit="us")
async def test_reset_mid_operation(dut):
    """Asserting i_rst from any state returns the FSM to GAME_IDLE."""
    await setup(dut)

    for target, go in (
        (RUNNING, goto_running),
        (PAUSED, goto_paused),
        (GAMEOVER, goto_gameover),
    ):
        await go(dut)
        check("o_state", read_state(dut), target, "before mid-operation reset")

        await FallingEdge(dut.i_clk)
        dut.i_rst.value = 1
        await RisingEdge(dut.i_clk)
        await Timer(SETTLE_NS, units="ns")
        out = read_outputs(dut)
        check("o_state", out["state"], IDLE, f"i_rst asserted in {target}")
        check("o_paused", out["paused"], 0, f"i_rst asserted in {target}")
        check("o_session_rst", out["session_rst"], 0, f"i_rst asserted in {target}")

        await FallingEdge(dut.i_clk)
        dut.i_rst.value = 0
        await ClockCycles(dut.i_clk, 2)
        await Timer(SETTLE_NS, units="ns")
        check("o_state", read_state(dut), IDLE, f"after releasing i_rst from {target}")


@cocotb.test(timeout_time=30, timeout_unit="us")
async def test_reset_during_session_rst_pulse(dut):
    """i_rst asserted while o_session_rst is high clears the pulse."""
    await setup(dut)
    await goto_gameover(dut)
    await expect_step(dut, RUNNING, jump=1, exp_session_rst=1)

    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 1
    await RisingEdge(dut.i_clk)
    await Timer(SETTLE_NS, units="ns")
    out = read_outputs(dut)
    check("o_state", out["state"], IDLE, "i_rst during o_session_rst pulse")
    check("o_session_rst", out["session_rst"], 0, "i_rst during o_session_rst pulse")
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 0


# --------------------------------------------------------------------------- #
# Exhaustive and randomised comparison against the reference model
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_exhaustive_input_combinations_per_state(dut):
    """All 16 input combinations checked from each of the four states."""
    await setup(dut)
    entries = {
        IDLE: None,
        RUNNING: goto_running,
        PAUSED: goto_paused,
        GAMEOVER: goto_gameover,
    }

    for state in ALL_STATES:
        for combo in range(16):
            jump = (combo >> 0) & 1
            duck = (combo >> 1) & 1
            pause = (combo >> 2) & 1
            gameover = (combo >> 3) & 1

            # fresh reset for every combination, then walk to the start state
            await apply_reset(dut)
            enter = entries[state]
            if enter is not None:
                await enter(dut)
            check("o_state", read_state(dut), state, "entering the start state")

            model = GameStateModel()
            model.state = state
            exp = model.step(jump=jump, duck=duck, pause=pause, gameover=gameover)

            ctx = f"from {state}, {stim_str(jump, duck, pause, gameover)}"
            out = await step(dut, jump=jump, duck=duck, pause=pause, gameover=gameover)
            check("o_state", out["state"], exp["state"], ctx)
            check("o_paused", out["paused"], exp["paused"], ctx)
            check("o_session_rst", out["session_rst"], exp["session_rst"], ctx)


@cocotb.test(timeout_time=500, timeout_unit="us")
async def test_random_against_model(dut):
    """1000 random cycles compared cycle-by-cycle with the reference model."""
    await setup(dut)
    model = GameStateModel()
    model.reset()

    history = []
    for i in range(1000):
        jump = int(random.random() < 0.20)
        duck = int(random.random() < 0.20)
        pause = int(random.random() < 0.10)
        gameover = int(random.random() < 0.05)

        exp = model.step(jump=jump, duck=duck, pause=pause, gameover=gameover)
        out = await step(dut, jump=jump, duck=duck, pause=pause, gameover=gameover)

        history.append((i, stim_str(jump, duck, pause, gameover), out["state"]))
        history = history[-5:]
        ctx = (
            f"iteration {i}, seed {SEED}, "
            f"{stim_str(jump, duck, pause, gameover)}, "
            f"last cycles: {history}"
        )
        check("o_state", out["state"], exp["state"], ctx)
        check("o_paused", out["paused"], exp["paused"], ctx)
        check("o_session_rst", out["session_rst"], exp["session_rst"], ctx)

    dut._log.info("1000 random cycles matched the reference model (seed %d)", SEED)


@cocotb.test(timeout_time=500, timeout_unit="us")
async def test_random_with_periodic_reset(dut):
    """600 random cycles with reset injected at random points."""
    await setup(dut, seed=SEED + 1)
    model = GameStateModel()
    model.reset()

    for i in range(600):
        if random.random() < 0.02:
            await FallingEdge(dut.i_clk)
            dut.i_jump.value = 0
            dut.i_duck.value = 0
            dut.i_pause.value = 0
            dut.i_gameover.value = 0
            dut.i_rst.value = 1
            await RisingEdge(dut.i_clk)
            await Timer(SETTLE_NS, units="ns")
            exp = model.reset()
            out = read_outputs(dut)
            ctx = f"iteration {i}, seed {SEED}, i_rst asserted"
            check("o_state", out["state"], exp["state"], ctx)
            check("o_paused", out["paused"], exp["paused"], ctx)
            check("o_session_rst", out["session_rst"], exp["session_rst"], ctx)

            # the recovery clock edge after i_rst falls is a real cycle:
            # give it to the model too, with all inputs low
            await FallingEdge(dut.i_clk)
            dut.i_rst.value = 0
            await RisingEdge(dut.i_clk)
            await Timer(SETTLE_NS, units="ns")
            exp = model.step()
            out = read_outputs(dut)
            ctx = f"iteration {i}, seed {SEED}, cycle after i_rst release"
            check("o_state", out["state"], exp["state"], ctx)
            check("o_paused", out["paused"], exp["paused"], ctx)
            check("o_session_rst", out["session_rst"], exp["session_rst"], ctx)
            continue

        jump = int(random.random() < 0.20)
        duck = int(random.random() < 0.20)
        pause = int(random.random() < 0.10)
        gameover = int(random.random() < 0.05)

        exp = model.step(jump=jump, duck=duck, pause=pause, gameover=gameover)
        out = await step(dut, jump=jump, duck=duck, pause=pause, gameover=gameover)
        ctx = f"iteration {i}, seed {SEED}, {stim_str(jump, duck, pause, gameover)}"
        check("o_state", out["state"], exp["state"], ctx)
        check("o_paused", out["paused"], exp["paused"], ctx)
        check("o_session_rst", out["session_rst"], exp["session_rst"], ctx)
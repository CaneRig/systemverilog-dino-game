"""Tests for collision_tester: per-obstacle AABB reduction, valid masking and
enabling, two-cycle output latency, reset, and a randomised model comparison."""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

CLK_PERIOD_NS = 10
SEED = int(os.environ.get("SEED", 0))

# --------------------------------------------------------------------------- #
# Mirror of dino_pkg
# --------------------------------------------------------------------------- #
COORD_WIDTH = 14  # 8 + FRACTIONAL_PART_WIDTH(6)
COLLIDER_WIDTH = 4 * COORD_WIDTH  # rect_t: min_x, max_x, min_y, max_y
OBSTICLE_COUNT = 5
COORD_MAX = (1 << COORD_WIDTH) - 1
ALL_VALID = (1 << OBSTICLE_COUNT) - 1

GAME_IDLE, GAME_RUNNING, GAME_GAMEOVER, GAME_PAUSED = 0, 1, 2, 3
STATE_NAMES = {
    GAME_IDLE: "GAME_IDLE",
    GAME_RUNNING: "GAME_RUNNING",
    GAME_GAMEOVER: "GAME_GAMEOVER",
    GAME_PAUSED: "GAME_PAUSED",
}

# collision_tester has two register stages between a rectangle changing and
# o_collide reacting: aabb_test registers `collided`, collision_tester registers
# `o_collide`. i_valid_collider is faster than that -- it enables the aabb_test
# register *and* masks its output combinationally, so it reaches o_collide in a
# single cycle.
SETTLE = 2


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def getint(sig, name: str) -> int:
    """int(sig.value) with a useful message when the signal is X/Z."""
    try:
        return int(sig.value)
    except ValueError as exc:
        raise ValueError(f"{name} is not 0/1 (value {sig.value!r})") from exc


def check(name: str, got, exp, ctx: str = ""):
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: "
        f"got {got}, expected {exp}"
    )


class Rect:
    """A rect_t: an inclusive axis-aligned box."""

    __slots__ = ("min_x", "max_x", "min_y", "max_y")

    def __init__(self, min_x, max_x, min_y, max_y):
        self.min_x, self.max_x = min_x, max_x
        self.min_y, self.max_y = min_y, max_y

    @classmethod
    def from_box(cls, x, y, w, h):
        """Bottom-left corner + size -> rect, with the clamp at COORD_MAX (the box dino_controller builds)."""
        return cls(x, min(x + w, COORD_MAX), y, min(y + h, COORD_MAX))

    def packed(self) -> int:
        """rect_t is packed {min_x, max_x, min_y, max_y}, min_x most significant."""
        return (
            (self.min_x << (3 * COORD_WIDTH))
            | (self.max_x << (2 * COORD_WIDTH))
            | (self.min_y << COORD_WIDTH)
            | self.max_y
        )

    def __repr__(self):
        return (f"Rect(x={self.min_x}..{self.max_x}, "
                f"y={self.min_y}..{self.max_y})")


def overlaps(a: Rect, b: Rect) -> bool:
    """Reference model of aabb_test's combinational core.

    aabb_test rejects on strict `>` / `<`, so boxes that merely touch collide.
    """
    right = a.min_x > b.max_x
    left = a.max_x < b.min_x
    above = a.min_y > b.max_y
    below = a.max_y < b.min_y
    return not (right or left or above or below)


class Model:
    """Cycle-accurate reference model of collision_tester.

    Both register stages are modelled explicitly because aabb_test's register
    has an enable: collided[i] only reloads on cycles where
    i_valid_collider[i] is high, and holds its previous value otherwise.
    """

    def __init__(self):
        self.collided = 0
        self.o_collide = 0

    def step(self, dino, obstacles, valid, rst=0):
        """Advance one posedge. Read o_collide / collided for the new state."""
        # Combinational, evaluated on the pre-edge register contents.
        is_collided = int(bool(self.collided & valid))

        if rst:
            self.collided = 0
            self.o_collide = 0
            return

        collided = 0
        for i in range(OBSTICLE_COUNT):
            if (valid >> i) & 1:
                bit = int(overlaps(dino, obstacles[i]))
            else:
                bit = (self.collided >> i) & 1  # enable low: hold
            collided |= bit << i
        self.collided = collided
        self.o_collide = is_collided


def pack_obstacles(obstacles) -> int:
    """Element 0 of a packed [N-1:0] array occupies the low-order bits."""
    word = 0
    for i, rect in enumerate(obstacles):
        word |= rect.packed() << (i * COLLIDER_WIDTH)
    return word


# Obstacle filler parked in the top-right corner; IDLE_DINO sits at the origin
# so the idle stimulus overlaps nothing (a rect always overlaps itself, so the
# dino and the filler must not be the same rectangle).
FAR_AWAY = Rect(COORD_MAX - 1, COORD_MAX, COORD_MAX - 1, COORD_MAX)
IDLE_DINO = Rect(0, 0, 0, 0)
DINO = Rect.from_box(10, 0, 20, 21)  # DINO_X_POS with DIM_DINO_STANDING
HIT = Rect.from_box(15, 5, 8, 8)     # sits inside DINO


def drive(dut, dino, obstacles, valid, state=GAME_RUNNING):
    """Apply one complete stimulus. Call on a falling edge."""
    dut.dino_collider.value = dino.packed()
    dut.obsticles.value = pack_obstacles(obstacles)
    dut.valid_collider.value = valid
    dut.state.value = state


def only(index, rect, filler=FAR_AWAY):
    """Obstacle list with `rect` in slot `index` and `filler` everywhere else."""
    return [rect if i == index else filler for i in range(OBSTICLE_COUNT)]


async def setup(dut, *, seed: int = SEED):
    """Start the clock, apply reset, return a Model synchronised with the dut."""
    random.seed(seed)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start())
    dut.rst.value = 1
    drive(dut, IDLE_DINO, [FAR_AWAY] * OBSTICLE_COUNT, 0, GAME_IDLE)
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)
    return Model()


async def cycle(dut, model, dino, obstacles, valid,
                *, state=GAME_RUNNING, rst=0, ctx=""):
    """Drive one cycle and check every output against the model.

    Stimulus is applied on the falling edge, sampled by the following rising
    edge, and both registers are compared in the postponed region.
    """
    await FallingEdge(dut.clk)
    dut.rst.value = rst
    drive(dut, dino, obstacles, valid, state)
    model.step(dino, obstacles, valid, rst)
    await RisingEdge(dut.clk)
    await ReadOnly()

    detail = f"{ctx}, " if ctx else ""
    detail += (f"dino {dino}, valid={valid:0{OBSTICLE_COUNT}b}, "
               f"rst={rst}, state={STATE_NAMES[state]}")
    check("collided", getint(dut.collided_out, "collided"), model.collided, detail)
    check("o_collide", getint(dut.collide, "o_collide"), model.o_collide, detail)
    return model.o_collide


async def steady(dut, model, dino, obstacles, valid,
                 *, state=GAME_RUNNING, n=SETTLE, ctx=""):
    """Hold one stimulus for n cycles; returns the settled o_collide."""
    got = 0
    for k in range(n):
        got = await cycle(dut, model, dino, obstacles, valid,
                          state=state, ctx=f"{ctx}, hold cycle {k + 1}/{n}")
    return got


async def idle(dut, model, *, n=SETTLE):
    """Return the dut to the non-colliding idle stimulus."""
    return await steady(dut, model, IDLE_DINO, [FAR_AWAY] * OBSTICLE_COUNT,
                        ALL_VALID, n=n, ctx="idle")


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

@cocotb.test()
async def test_reset(dut):
    """Both register stages clear on reset and stay clear while it is held."""
    model = await setup(dut)
    check("o_collide", getint(dut.collide, "o_collide"), 0, "just after reset")
    check("collided", getint(dut.collided_out, "collided"), 0, "just after reset")

    # A guaranteed collision must not sneak through while rst is high.
    for c in range(5):
        await cycle(dut, model, DINO, [DINO] * OBSTICLE_COUNT, ALL_VALID,
                    rst=1, ctx=f"rst held high, cycle {c}, every obstacle "
                               f"identical to the dino collider")
        check("o_collide", getint(dut.collide, "o_collide"), 0,
              f"rst held high, cycle {c}, every obstacle overlapping")
        check("collided", getint(dut.collided_out, "collided"), 0,
              f"rst held high, cycle {c}, every obstacle overlapping")


@cocotb.test()
async def test_no_collision_when_disjoint(dut):
    """Fully separated rectangles never assert o_collide."""
    model = await setup(dut)
    obstacles = [Rect.from_box(200 + 40 * i, 100, 10, 10)
                 for i in range(OBSTICLE_COUNT)]
    got = await steady(dut, model, DINO, obstacles, ALL_VALID,
                       ctx=f"obstacles {obstacles} all clear of the dino")
    check("o_collide", got, 0, f"dino {DINO} versus disjoint {obstacles}")


@cocotb.test()
async def test_collision_identical_rects(dut):
    """A rectangle identical to the dino's collider is a collision."""
    model = await setup(dut)
    got = await steady(dut, model, DINO, only(0, DINO), 0b00001,
                       ctx="obstacle[0] identical to the dino collider")
    check("o_collide", got, 1, f"obstacle[0] == dino collider == {DINO}")


@cocotb.test()
async def test_each_obstacle_slot_detects(dut):
    """Every one of the OBSTICLE_COUNT slots can raise a collision on its own."""
    model = await setup(dut)
    for i in range(OBSTICLE_COUNT):
        await idle(dut, model)
        got = await steady(dut, model, DINO, only(i, HIT), 1 << i,
                           ctx=f"only obstacle[{i}] valid")
        check("o_collide", got, 1,
              f"only obstacle[{i}] = {HIT} overlapping the dino and valid")
        check("collided", (getint(dut.collided_out, "collided") >> i) & 1, 1,
              f"collided[{i}] with obstacle[{i}] = {HIT}")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_valid_mask_gates_collision(dut):
    """o_collide follows i_valid_collider[i] for a lone overlapping obstacle."""
    model = await setup(dut)
    for i in range(OBSTICLE_COUNT):
        for valid in range(1 << OBSTICLE_COUNT):
            # Clear the held collided register between sub-cases so each one
            # starts from a known state.
            await idle(dut, model)
            exp = (valid >> i) & 1
            got = await steady(dut, model, DINO, only(i, HIT), valid,
                               ctx=f"obstacle[{i}] overlapping, "
                                   f"valid={valid:05b}")
            check("o_collide", got, exp,
                  f"obstacle[{i}] = {HIT} overlaps the dino, "
                  f"valid_collider={valid:05b}")


@cocotb.test()
async def test_all_obstacles_collide(dut):
    """Several simultaneous overlaps still produce a single asserted o_collide."""
    model = await setup(dut)
    obstacles = [Rect.from_box(10 + i, 0, 5, 5) for i in range(OBSTICLE_COUNT)]
    for valid in (0b11111, 0b10101, 0b01010, 0b00001, 0b10000):
        await idle(dut, model)
        got = await steady(dut, model, DINO, obstacles, valid,
                           ctx=f"every obstacle overlaps, valid={valid:05b}")
        check("o_collide", got, 1,
              f"all obstacles overlap the dino, valid_collider={valid:05b}")

    await idle(dut, model)
    got = await steady(dut, model, DINO, obstacles, 0,
                       ctx="every obstacle overlaps but nothing is valid")
    check("o_collide", got, 0,
          "all obstacles overlap the dino but valid_collider=00000")


@cocotb.test()
async def test_output_latency_is_two_cycles(dut):
    """A new rectangle takes exactly two cycles to reach o_collide."""
    model = await setup(dut)
    await idle(dut, model)

    for c in range(SETTLE):
        got = await cycle(dut, model, DINO, only(0, HIT), 0b00001,
                          ctx=f"collision applied {c + 1} cycle(s) ago")
        exp = 1 if c == SETTLE - 1 else 0
        check("o_collide", got, exp,
              f"{c + 1} cycle(s) after obstacle[0] became {HIT}; the aabb_test "
              f"register plus the o_collide register give SETTLE={SETTLE}")


@cocotb.test()
async def test_edge_touching(dut):
    """Boxes sharing an edge or a corner collide: aabb_test rejects on > and <."""
    model = await setup(dut)

    # DINO sits on the ground (min_y = 0), so a raised dino is needed to probe
    # the `above` comparison from below.
    raised = Rect.from_box(10, 30, 20, 21)

    # Each of the four rejection terms in aabb_test is probed at its exact
    # boundary and one unit past it.
    cases = [
        (DINO, Rect(DINO.max_x, DINO.max_x + 5, 0, 5), 1,
         f"shares the dino's right edge x={DINO.max_x} (left term)"),
        (DINO, Rect(DINO.max_x + 1, DINO.max_x + 5, 0, 5), 0,
         f"starts one unit past the dino's right edge x={DINO.max_x}"),
        (DINO, Rect(5, DINO.min_x, 0, 5), 1,
         f"shares the dino's left edge x={DINO.min_x} (right term)"),
        (DINO, Rect(5, DINO.min_x - 1, 0, 5), 0,
         f"ends one unit before the dino's left edge x={DINO.min_x}"),
        (DINO, Rect(15, 20, DINO.max_y, DINO.max_y + 5), 1,
         f"shares the dino's top edge y={DINO.max_y} (below term)"),
        (DINO, Rect(15, 20, DINO.max_y + 1, DINO.max_y + 5), 0,
         f"starts one unit above the dino's top edge y={DINO.max_y}"),
        (raised, Rect(15, 20, 25, raised.min_y), 1,
         f"shares the raised dino's bottom edge y={raised.min_y} (above term)"),
        (raised, Rect(15, 20, 25, raised.min_y - 1), 0,
         f"ends one unit below the raised dino's bottom edge y={raised.min_y}"),
        (DINO, Rect(DINO.max_x, DINO.max_x + 3, DINO.max_y, DINO.max_y + 3), 1,
         "touches the dino at one corner only"),
        (DINO, Rect(15, 20, DINO.max_y + 2, DINO.max_y + 8), 0,
         "overlaps in x but is clear in y"),
        (DINO, Rect(DINO.max_x + 2, DINO.max_x + 8, 0, 5), 0,
         "overlaps in y but is clear in x"),
    ]

    for dino, rect, exp, why in cases:
        await idle(dut, model)
        got = await steady(dut, model, dino, only(0, rect), 0b00001, ctx=why)
        check("o_collide", got, exp, f"obstacle {rect} {why}, dino {dino}")


@cocotb.test()
async def test_boundary_coordinates(dut):
    """Zero-size rects, the origin and the saturated COORD_MAX corner behave."""
    model = await setup(dut)

    point = Rect(0, 0, 0, 0)
    got = await steady(dut, model, point, only(0, point), 0b00001,
                       ctx="point rect at the origin against itself")
    check("o_collide", got, 1,
          "degenerate zero-size rect at the origin against an identical one")

    await idle(dut, model)
    got = await steady(dut, model, point, only(0, Rect(1, 1, 0, 0)), 0b00001,
                       ctx="adjacent point rects")
    check("o_collide", got, 0, "point at (0,0) versus point at (1,0)")

    # a box is clamped at COORD_MAX, so a full-size box saturates rather than wrapping.
    full = Rect.from_box(0, 0, COORD_MAX, COORD_MAX)
    check("clamped max_x", full.max_x, COORD_MAX, "box saturation model")
    corner = Rect(COORD_MAX, COORD_MAX, COORD_MAX, COORD_MAX)

    await idle(dut, model)
    got = await steady(dut, model, full, only(OBSTICLE_COUNT - 1, corner),
                       1 << (OBSTICLE_COUNT - 1),
                       ctx="full-extent dino against the COORD_MAX corner")
    check("o_collide", got, 1,
          f"full-extent dino {full} versus the COORD_MAX corner point {corner}")

    await idle(dut, model)
    got = await steady(dut, model, point, only(0, corner), 0b00001,
                       ctx="origin point against the COORD_MAX corner")
    check("o_collide", got, 0,
          f"origin point {point} versus the COORD_MAX corner point {corner}")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_back_to_back(dut):
    """A new stimulus every cycle, no idle gaps, tracked against the model."""
    model = await setup(dut)
    pattern = [1, 1, 0, 1, 0, 0, 1, 1, 1, 0, 1, 0]
    for i, colliding in enumerate(pattern):
        await cycle(dut, model, DINO,
                    only(0, HIT if colliding else FAR_AWAY), 0b00001,
                    ctx=f"back-to-back cycle {i}, pattern={pattern}")

    # Settle, then the final value must match the last stimulus of the burst.
    got = await steady(dut, model, DINO,
                       only(0, HIT if pattern[-1] else FAR_AWAY), 0b00001,
                       ctx="drain after the back-to-back burst")
    check("o_collide", got, pattern[-1],
          f"settled value after back-to-back pattern={pattern}")


@cocotb.test()
async def test_reset_mid_operation(dut):
    """Reset asserted on a latched collision clears both stages at once."""
    model = await setup(dut)
    got = await steady(dut, model, DINO, only(2, HIT), 0b00100,
                       ctx="collision on obstacle[2] before the reset")
    check("o_collide", got, 1, "collision latched before the mid-operation reset")

    # Synchronous reset, stimulus deliberately left colliding.
    await cycle(dut, model, DINO, only(2, HIT), 0b00100, rst=1,
                ctx="reset raised on top of a live collision")
    check("o_collide", getint(dut.collide, "o_collide"), 0,
          "one clock after rst was raised on top of a live collision")
    check("collided", getint(dut.collided_out, "collided"), 0,
          "one clock after rst was raised on top of a live collision")

    got = await steady(dut, model, DINO, only(2, HIT), 0b00100,
                       ctx="reset released, stimulus unchanged")
    check("o_collide", got, 1,
          "collision re-detected after reset was released, stimulus unchanged")


@cocotb.test()
async def test_state_input_is_ignored(dut):
    """i_state has no effect: collisions are reported in every game state."""
    model = await setup(dut)
    results = {}
    for state in (GAME_IDLE, GAME_RUNNING, GAME_GAMEOVER, GAME_PAUSED):
        await idle(dut, model)
        results[state] = await steady(dut, model, DINO, only(0, HIT), 0b00001,
                                      state=state,
                                      ctx=f"colliding in {STATE_NAMES[state]}")

    dut._log.info("o_collide per game state: %s",
                  {STATE_NAMES[s]: v for s, v in results.items()})
    for state, got in results.items():
        check("o_collide", got, results[GAME_RUNNING],
              f"same colliding stimulus in {STATE_NAMES[state]} as in "
              f"GAME_RUNNING -- i_state is unconnected inside collision_tester")


@cocotb.test()
async def test_collided_holds_while_invalid(dut):
    """i_valid_collider[i] is an enable, so collided[i] keeps its stale value."""
    model = await setup(dut)

    got = await steady(dut, model, DINO, only(0, HIT), 0b00001,
                       ctx="obstacle[0] overlapping and valid")
    check("o_collide", got, 1, f"obstacle[0] = {HIT} overlapping and valid")

    # Drop the valid bit: the output masks off, but collided[0] is frozen at 1.
    got = await steady(dut, model, DINO, only(0, HIT), 0b00000, n=3,
                       ctx="valid dropped while still overlapping")
    check("o_collide", got, 0, "valid_collider=00000 masks the collision off")
    check("collided", getint(dut.collided_out, "collided") & 1, 1,
          "collided[0] is frozen at 1 because its enable i_valid_collider[0] "
          "is low -- it is not cleared")

    # Move the obstacle away while the enable is still low.
    await steady(dut, model, DINO, only(0, FAR_AWAY), 0b00000, n=3,
                 ctx="obstacle moved away while the enable is low")
    check("collided", getint(dut.collided_out, "collided") & 1, 1,
          "collided[0] still 1 after the obstacle moved away, because the "
          "enable stayed low")

    # Re-enabling produces one cycle of stale collision on o_collide. On that
    # same edge the aabb_test register reloads with the true (non-overlapping)
    # result, but is_collided was computed from its pre-edge contents.
    got = await cycle(dut, model, DINO, only(0, FAR_AWAY), 0b00001,
                      ctx="first cycle after re-enabling a stale collided bit")
    check("o_collide", got, 1,
          "o_collide reports a stale collision for one cycle: the frozen "
          "collided[0]=1 was ANDed with the freshly restored "
          "i_valid_collider[0] on the same edge that reloaded the register")
    check("collided", getint(dut.collided_out, "collided") & 1, 0,
          "collided[0] reloads with the non-overlapping result on the first "
          "enabled cycle")

    got = await steady(dut, model, DINO, only(0, FAR_AWAY), 0b00001,
                       ctx="settling after the stale pulse")
    check("o_collide", got, 0, "o_collide returns low once collided[0] reloaded")


@cocotb.test(timeout_time=500, timeout_unit="us")
async def test_random_vs_model(dut):
    """600 random stimuli compared cycle-by-cycle against the reference model."""
    model = await setup(dut)
    iterations = 600

    def random_rect():
        # Half the cases hug the dino so the boundary logic is exercised.
        if random.random() < 0.5:
            x = random.randint(max(0, DINO.min_x - 12), DINO.max_x + 12)
            y = random.randint(0, DINO.max_y + 12)
            w, h = random.randint(0, 24), random.randint(0, 24)
        else:
            x = random.randint(0, COORD_MAX)
            y = random.randint(0, COORD_MAX)
            w, h = random.randint(0, 64), random.randint(0, 64)
        return Rect.from_box(x, y, w, h)

    hits = 0
    resets = 0
    for i in range(iterations):
        rst = int(random.random() < 0.02)
        resets += rst
        hits += await cycle(
            dut, model,
            random_rect(),
            [random_rect() for _ in range(OBSTICLE_COUNT)],
            random.getrandbits(OBSTICLE_COUNT),
            state=random.choice([GAME_IDLE, GAME_RUNNING,
                                 GAME_GAMEOVER, GAME_PAUSED]),
            rst=rst,
            ctx=f"iteration {i}, seed {SEED}",
        )

    dut._log.info("random test: %d/%d cycles collided, %d resets (seed %d)",
                  hits, iterations, resets, SEED)
    assert 0 < hits < iterations, (
        f"degenerate stimulus: {hits}/{iterations} collisions with seed {SEED}; "
        f"the random test would not be discriminating"
    )
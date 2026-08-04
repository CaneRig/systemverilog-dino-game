"""Tests for dino_controller.

Covers reset, tick gating, every RUN/JUMP/DUCK/DROP transition, the jump
trajectory, speed acceleration/saturation, the renderer and collider outputs,
mid-operation reset, back-to-back ticks, and two randomised comparisons:

  * ``test_random_matches_rtl_as_written`` - against a bit-exact mirror of the
    RTL, including its unsigned-arithmetic quirks.  This is a characterisation
    test: it passes today and locks the current behaviour down.
  * ``test_random_matches_reference`` - against the intended behaviour derived
    from model/model.py (signed velocity, landing tested on the *updated* y).
    This one fails on the current RTL; see the reply/notes for the four
    defects it points at.

model/model.py is not imported: its interface does not match the RTL (float
maths instead of fixed point, and it registers the key inputs so the FSM reacts
one tick late).  The reference model below re-implements its semantics in the
RTL's fixed-point domain instead.
"""

import os
import random
from dataclasses import dataclass

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly
from fxpmath import Fxp

CLK_PERIOD_NS = 10
SEED = int(os.environ.get("SEED", 0))

RUN, JUMP, DUCK, DROP = 0, 1, 2, 3
STATE_NAMES = {RUN: "DINO_RUN", JUMP: "DINO_JUMP", DUCK: "DINO_DUCK", DROP: "DINO_DROP"}


# --------------------------------------------------------------------------- #
# Low level helpers
# --------------------------------------------------------------------------- #

def get(sig, name: str) -> int:
    """int(sig.value) with an X/Z error that names the signal."""
    try:
        return int(sig.value)
    except ValueError as exc:  # X or Z in the vector
        raise ValueError(f"signal {name} is not 2-state: {sig.value!s}") from exc


def word(n_word: int, n_frac: int, *, signed: bool) -> Fxp:
    """An empty fixed-point word template matching an RTL vector.

    `overflow="wrap"` reproduces two's-complement truncation on assignment and
    `rounding="floor"` reproduces `>>>`, so an Fxp built from this template
    behaves like the corresponding `logic [n_word-1:0]` register.
    """
    return Fxp(
        None,
        signed=signed,
        n_word=n_word,
        n_frac=n_frac,
        overflow="wrap",
        rounding="floor",
    )


def check(dut, name: str, got, exp, ctx: str = ""):
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: "
        f"got {got}, expected {exp}"
    )


# --------------------------------------------------------------------------- #
# Configuration read out of dino_pkg through the wrapper
# --------------------------------------------------------------------------- #

CFG_FIELDS = (
    "coord_width",
    "speed_width",
    "collider_width",
    "render_width",
    "fractional_part_width",
    "initial_speed",
    "max_speed",
    "acceleration",
    "initial_jump_velocity",
    "gravity",
    "min_jump_height",
    "max_jump_height",
    "drop_velocity",
    "speed_drop_coefficient",
    "dino_x_pos",
    "dino_width",
    "dino_height_standing",
    "dino_height_duck",
    "tex_dino_run",
    "tex_dino_duck",
)


@dataclass(frozen=True)
class Cfg:
    coord_width: int
    speed_width: int
    collider_width: int
    render_width: int
    fractional_part_width: int
    initial_speed: int
    max_speed: int
    acceleration: int
    initial_jump_velocity: int
    gravity: int  # raw COORD_WIDTH-wide two's complement pattern
    min_jump_height: int
    max_jump_height: int
    drop_velocity: int
    speed_drop_coefficient: int
    dino_x_pos: int
    dino_width: int
    dino_height_standing: int
    dino_height_duck: int
    tex_dino_run: int
    tex_dino_duck: int

    @property
    def mask(self) -> int:
        return (1 << self.coord_width) - 1

    def signed_coord(self, raw: int) -> Fxp:
        """Interpret a raw COORD_WIDTH pattern as a signed fixed-point value."""
        x = word(self.coord_width, self.fractional_part_width, signed=True)
        x.set_val(int(raw) & self.mask, raw=True)
        return x

    @property
    def gravity_signed(self) -> int:
        return int(self.signed_coord(self.gravity).raw())

    def fx(self, raw: int) -> float:
        return float(self.signed_coord(raw))


async def read_cfg(dut) -> Cfg:
    await ReadOnly()
    values = {f: get(getattr(dut, f"cfg_{f}"), f"cfg_{f}") for f in CFG_FIELDS}
    return Cfg(**values)


# --------------------------------------------------------------------------- #
# Stimulus / sampling
# --------------------------------------------------------------------------- #

@dataclass
class Snap:
    y: int
    speed: int
    v: int
    state: int
    rmh: int
    ducking: int
    height: int
    collision: int
    render_x: int
    render_y: int
    render_tex: int
    drop_step: int

    def describe(self, cfg: Cfg) -> str:
        return (
            f"state={STATE_NAMES.get(self.state, self.state)} "
            f"y={self.y} ({cfg.fx(self.y):+.3f}) "
            f"v={self.v} ({cfg.fx(self.v):+.3f}) "
            f"speed={self.speed} rmh={self.rmh} ducking={self.ducking}"
        )


async def sample(dut) -> Snap:
    """Sample every observed signal in the read-only phase of the current step.

    Must not be called twice without an intervening edge: awaiting ReadOnly
    while already in the ReadOnly phase is an illegal transition in cocotb.
    """
    await ReadOnly()
    return Snap(
        y=get(dut.o_ypos, "o_ypos"),
        speed=get(dut.o_speed, "o_speed"),
        v=get(dut.dbg_v, "dbg_v"),
        state=get(dut.dbg_state, "dbg_state"),
        rmh=get(dut.dbg_reached_min_height, "dbg_reached_min_height"),
        ducking=get(dut.dbg_ducking, "dbg_ducking"),
        height=get(dut.dbg_dino_height, "dbg_dino_height"),
        collision=get(dut.o_collision, "o_collision"),
        render_x=get(dut.dbg_render_x, "dbg_render_x"),
        render_y=get(dut.dbg_render_y, "dbg_render_y"),
        render_tex=get(dut.dbg_render_texture, "dbg_render_texture"),
        drop_step=get(dut.dbg_drop_step, "dbg_drop_step"),
    )


async def setup(dut, *, seed: int = SEED) -> Cfg:
    """Start the clock, apply the synchronous reset, return the package config."""
    random.seed(seed)
    cocotb.start_soon(Clock(dut.i_clk, CLK_PERIOD_NS, unit="ns").start())
    dut.i_rst.value = 1
    dut.i_tick.value = 0
    dut.i_jump.value = 0
    dut.i_duck.value = 0
    await ClockCycles(dut.i_clk, 5)
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await ClockCycles(dut.i_clk, 2)
    cfg = await read_cfg(dut)
    # read_cfg samples in the ReadOnly phase; step off it so that the caller's
    # first sample() is not an illegal ReadOnly-inside-ReadOnly transition.
    await ClockCycles(dut.i_clk, 1)
    return cfg


async def do_tick(dut, jump: bool = False, duck: bool = False, n: int = 1):
    """Drive the inputs on a falling edge and apply n one-clock game ticks.

    Returns after the falling edge that follows the capturing rising edge, so a
    sample() taken immediately afterwards observes the post-tick registers.
    """
    for _ in range(n):
        await FallingEdge(dut.i_clk)
        dut.i_jump.value = int(jump)
        dut.i_duck.value = int(duck)
        dut.i_tick.value = 1
        await FallingEdge(dut.i_clk)
        dut.i_tick.value = 0


async def idle_clocks(dut, n: int = 1):
    """Advance n clocks with i_tick low (lets the sprite registers settle)."""
    await ClockCycles(dut.i_clk, n)


# --------------------------------------------------------------------------- #
# Models
# --------------------------------------------------------------------------- #

# Semantics of dino_controller as currently written.  Both models below share a
# single implementation of the FSM: these two knobs are the whole difference
# between "what the RTL does" and "what model.py intends", so re-syncing the
# characterisation model after an RTL change is a one-line edit here.
RTL_COORD_SIGNED = False      # `logic [COORD_WIDTH-1:0] y, v` -> unsigned compares
RTL_LANDS_ON_Y_NEXT = False   # `if (y <= 0)` tests the registered y, not y_next


class Domain:
    """The fixed-point number system the DUT computes in.

    Every constant is rebuilt from the raw bit pattern the wrapper exports, so
    the models inherit the package's real widths - including any truncation
    that happened at the constant's declaration.
    """

    def __init__(self, cfg: Cfg, *, signed: bool):
        f = cfg.fractional_part_width
        self.cfg = cfg
        self.signed = signed
        self._coord = word(cfg.coord_width, f, signed=signed)
        self._prod = word(cfg.coord_width + cfg.speed_width, 2 * f, signed=signed)
        self._speed = word(cfg.speed_width, f, signed=False)  # o_speed is unsigned

        self.zero = self.coord(0)
        self.gravity = self.coord(cfg.gravity)
        self.min_jump_height = self.coord(cfg.min_jump_height)
        self.max_jump_height = self.coord(cfg.max_jump_height)
        self.drop_velocity = self.coord(cfg.drop_velocity)
        self.initial_jump_velocity = self.coord(cfg.initial_jump_velocity)
        self.speed_drop_coefficient = self.coord(cfg.speed_drop_coefficient)
        self.initial_speed = self.speed(cfg.initial_speed)
        self.max_speed = self.speed(cfg.max_speed)
        self.acceleration = self.speed(cfg.acceleration)

    # ---- constructors ---------------------------------------------------- #

    def coord(self, raw: int) -> Fxp:
        """A COORD_WIDTH word built from a raw bit pattern."""
        x = self._coord.copy()
        x.set_val(int(raw) & self.cfg.mask, raw=True)
        return x

    def speed(self, raw: int) -> Fxp:
        """A SPEED_WIDTH word built from a raw bit pattern."""
        x = self._speed.copy()
        x.set_val(int(raw), raw=True)
        return x

    # ---- operators ------------------------------------------------------- #

    def store(self, value) -> Fxp:
        """Assign into a COORD_WIDTH register; wraps exactly like the RTL."""
        x = self._coord.copy()
        x.set_val(value)
        return x

    def drop_step(self, v: Fxp) -> Fxp:
        """(PROD_WIDTH'(v) * PROD_WIDTH'(SPEED_DROP_COEFFICIENT)) >> FRAC."""
        p = self._prod.copy()
        p.set_val(v * self.speed_drop_coefficient)
        return self.store(p)

    def jump_velocity(self, speed: Fxp) -> Fxp:
        """INTIAL_JUMP_VELOCITY - speed/10, with the RTL's integer division."""
        divided = self.coord(int(speed.raw()) // 10)
        return self.store(self.initial_jump_velocity - divided)

    def accelerate(self, speed: Fxp) -> Fxp:
        """add_saturation(speed, ACCELERATION), clamped at MAX_SPEED."""
        return self.speed(
            min(int(speed.raw()) + int(self.acceleration.raw()),
                int(self.max_speed.raw()))
        )


class DinoModel:
    """The dino FSM, in the RTL's statement order.

    Signedness is carried by the Domain rather than by special cases here, so
    `y <= 0` collapses to `y == 0` and `v > DROP_VELOCITY` is true for a
    descending dino purely because the words are unsigned - which is exactly
    why the RTL misbehaves.
    """

    def __init__(self, cfg: Cfg, *, signed: bool, land_on_y_next: bool):
        self.dom = Domain(cfg, signed=signed)
        self.land_on_y_next = land_on_y_next
        self.reset()

    def reset(self):
        d = self.dom
        self.speed = d.initial_speed
        self.y = d.coord(0)
        self.v = d.coord(0)
        self.state = RUN
        self.rmh = 0
        self.ducking = 0

    # ---- raw views, for comparison against the DUT ------------------------ #

    @property
    def y_raw(self) -> int:
        return int(self.y.raw()) & self.dom.cfg.mask

    @property
    def v_raw(self) -> int:
        return int(self.v.raw()) & self.dom.cfg.mask

    @property
    def speed_raw(self) -> int:
        return int(self.speed.raw())

    # ---- the FSM ---------------------------------------------------------- #

    def _landed(self, y_next: Fxp) -> bool:
        """`if (y <= 0)` - on an unsigned Domain this can only mean y == 0."""
        y = y_next if self.land_on_y_next else self.y
        return bool(y <= self.dom.zero)

    def step(self, jump: bool, duck: bool):
        d = self.dom
        state_n, v_n, y_n = self.state, self.v, self.y
        rmh_n, duck_n = self.rmh, self.ducking

        if self.state == RUN:
            if jump:
                v_n = d.jump_velocity(self.speed)
                state_n = JUMP
            if duck:
                state_n = DUCK

        elif self.state == JUMP:
            y_n = d.store(self.y + self.v)
            v_n = d.store(self.v + d.gravity)
            if self.y >= d.min_jump_height:
                rmh_n = 1
            if (not jump) or self.y >= d.max_jump_height:
                if self.rmh and self.v > d.drop_velocity:
                    v_n = d.drop_velocity.copy()
            if duck:
                state_n = DROP
                v_n = d.coord(0)
            if self._landed(y_n):
                y_n, v_n, rmh_n = d.coord(0), d.coord(0), 0
                state_n = DUCK if duck else RUN

        elif self.state == DUCK:
            duck_n = int(bool(duck))
            if not duck:
                state_n = RUN

        elif self.state == DROP:
            y_n = d.store(self.y + d.drop_step(self.v))
            v_n = d.store(self.v + d.gravity)
            rmh_n = 1
            if self._landed(y_n):
                y_n, v_n, rmh_n = d.coord(0), d.coord(0), 0
                state_n = DUCK if duck else RUN

        self.speed = d.accelerate(self.speed)
        self.state, self.v, self.y = state_n, v_n, y_n
        self.rmh, self.ducking = rmh_n, duck_n


def MirrorModel(cfg: Cfg) -> DinoModel:
    """Characterisation model: dino_controller exactly as written."""
    return DinoModel(cfg, signed=RTL_COORD_SIGNED, land_on_y_next=RTL_LANDS_ON_Y_NEXT)


def ReferenceModel(cfg: Cfg) -> DinoModel:
    """Intended behaviour from model/model.py: signed maths, landing on y_next."""
    return DinoModel(cfg, signed=True, land_on_y_next=True)


def compare(dut, cfg: Cfg, snap: Snap, model: DinoModel, ctx: str):
    """Compare a sample against a model state."""
    detail = f"{ctx}; dut: {snap.describe(cfg)}; model: y={model.y} v={model.v}"
    check(dut, "state", STATE_NAMES.get(snap.state), STATE_NAMES.get(model.state), detail)
    check(dut, "o_ypos", snap.y, model.y_raw, detail)
    check(dut, "v", snap.v, model.v_raw, detail)
    check(dut, "o_speed", snap.speed, model.speed_raw, detail)
    check(dut, "reached_min_height", snap.rmh, model.rmh, detail)
    check(dut, "ducking", snap.ducking, model.ducking, detail)


# --------------------------------------------------------------------------- #
# Reset and tick gating
# --------------------------------------------------------------------------- #

@cocotb.test()
async def test_reset(dut):
    """Reset forces the dino to the ground, running, at INITIAL_SPEED."""
    cfg = await setup(dut)
    s = await sample(dut)
    ctx = "immediately after reset release"
    check(dut, "o_ypos", s.y, 0, ctx)
    check(dut, "o_speed", s.speed, cfg.initial_speed, ctx)
    check(dut, "v", s.v, 0, ctx)
    check(dut, "state", STATE_NAMES.get(s.state), "DINO_RUN", ctx)
    check(dut, "reached_min_height", s.rmh, 0, ctx)
    check(dut, "ducking", s.ducking, 0, ctx)
    check(dut, "dino_height", s.height, cfg.dino_height_standing, ctx)
    check(dut, "render texture", s.render_tex, cfg.tex_dino_run, ctx)
    check(dut, "render x", s.render_x, cfg.dino_x_pos, ctx)
    check(dut, "render y", s.render_y, 0, ctx)
    dut._log.info("cfg read from dino_pkg: %s", cfg)


@cocotb.test()
async def test_package_constants_are_self_consistent(dut):
    """dino_pkg constants must be correctly signed, ordered, and fit COORD_WIDTH."""
    cfg = await setup(dut)
    signed_max = (1 << (cfg.coord_width - 1)) - 1

    assert cfg.gravity_signed < 0, (
        f"GRAVITY must be negative for `v + GRAVITY` to decelerate a rising "
        f"dino: got raw {cfg.gravity} = {cfg.fx(cfg.gravity):+.3f} "
        f"(COORD_WIDTH={cfg.coord_width}); expected roughly "
        f"{-0.6:.3f} i.e. raw {(-38) & cfg.mask}"
    )
    assert cfg.min_jump_height < cfg.max_jump_height, (
        f"MIN_JUMP_HEIGHT must be below MAX_JUMP_HEIGHT: got "
        f"MIN={cfg.min_jump_height} ({cfg.fx(cfg.min_jump_height):.2f}), "
        f"MAX={cfg.max_jump_height} ({cfg.fx(cfg.max_jump_height):.2f}) - "
        f"a MAX below MIN arms the apex clamp before reached_min_height can set"
    )
    assert cfg.max_jump_height <= signed_max, (
        f"MAX_JUMP_HEIGHT={cfg.max_jump_height} does not fit a signed "
        f"COORD_WIDTH={cfg.coord_width} word (max {signed_max}); y needs the "
        f"sign bit to detect landing, so the trajectory wraps before the apex"
    )
    assert cfg.initial_jump_velocity > abs(cfg.gravity_signed), (
        f"INTIAL_JUMP_VELOCITY={cfg.initial_jump_velocity} must exceed one "
        f"gravity step {abs(cfg.gravity_signed)} or no jump can start"
    )
    apex = (cfg.initial_jump_velocity ** 2) // (2 * abs(cfg.gravity_signed))
    dut._log.info(
        "analytic apex from v0=%.2f, g=%.2f: %.2f (MIN=%.2f, MAX=%.2f)",
        cfg.fx(cfg.initial_jump_velocity),
        cfg.fx(cfg.gravity),
        apex / float(1 << cfg.fractional_part_width),
        cfg.fx(cfg.min_jump_height),
        cfg.fx(cfg.max_jump_height),
    )


@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_no_update_without_tick(dut):
    """With i_tick low no register moves, however the inputs wiggle."""
    cfg = await setup(dut)
    before = await sample(dut)
    for i in range(20):
        await FallingEdge(dut.i_clk)
        dut.i_jump.value = i % 2
        dut.i_duck.value = (i // 2) % 2
        dut.i_tick.value = 0
    after = await sample(dut)
    ctx = "20 clocks of jump/duck toggling with i_tick low"
    check(dut, "o_ypos", after.y, before.y, ctx)
    check(dut, "o_speed", after.speed, before.speed, ctx)
    check(dut, "v", after.v, before.v, ctx)
    check(dut, "state", after.state, before.state, ctx)
    check(dut, "ducking", after.ducking, before.ducking, ctx)


@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_reset_during_operation(dut):
    """Reset asserted mid-game restores every register, with i_tick low."""
    cfg = await setup(dut)
    await do_tick(dut, duck=True, n=4)      # into DINO_DUCK, speed advanced
    mid = await sample(dut)
    assert mid.state == DUCK, (
        f"setup failed: expected DINO_DUCK before reset, got "
        f"{STATE_NAMES.get(mid.state)} ({mid.describe(cfg)})"
    )
    assert mid.speed != cfg.initial_speed or cfg.acceleration == 0, (
        f"setup failed: speed did not advance in 4 ticks (got {mid.speed}, "
        f"INITIAL_SPEED={cfg.initial_speed}, ACCELERATION={cfg.acceleration})"
    )

    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 1
    dut.i_tick.value = 0                    # reset must not need a game tick
    await ClockCycles(dut.i_clk, 2)
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 0
    dut.i_duck.value = 0
    await ClockCycles(dut.i_clk, 1)

    s = await sample(dut)
    ctx = "reset asserted while ducking, i_tick held low"
    check(dut, "o_ypos", s.y, 0, ctx)
    check(dut, "v", s.v, 0, ctx)
    check(dut, "o_speed", s.speed, cfg.initial_speed, ctx)
    check(dut, "state", STATE_NAMES.get(s.state), "DINO_RUN", ctx)
    check(dut, "ducking", s.ducking, 0, ctx)
    check(dut, "reached_min_height", s.rmh, 0, ctx)
    check(dut, "dino_height", s.height, cfg.dino_height_standing, ctx)


# --------------------------------------------------------------------------- #
# Speed
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_speed_increments_once_per_tick(dut):
    """o_speed advances by ACCELERATION on every game tick and only then."""
    cfg = await setup(dut)
    prev = (await sample(dut)).speed
    for i in range(8):
        await do_tick(dut)
        s = await sample(dut)
        exp = min(prev + cfg.acceleration, cfg.max_speed)
        check(dut, "o_speed", s.speed, exp, f"tick {i + 1}, previous speed {prev}")
        prev = s.speed


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_speed_saturates_at_max_speed(dut):
    """o_speed rises monotonically and saturates at MAX_SPEED, never above."""
    cfg = await setup(dut)
    if cfg.acceleration == 0:
        dut._log.warning("ACCELERATION is 0 - saturation cannot be exercised")
        return

    ticks = (cfg.max_speed - cfg.initial_speed + cfg.acceleration - 1) // cfg.acceleration
    ticks = min(ticks + 4, 4000)
    prev = cfg.initial_speed
    saturated = False
    for i in range(ticks):
        await do_tick(dut)
        s = await sample(dut)
        assert s.speed >= prev, (
            f"o_speed decreased at tick {i + 1}: got {s.speed}, previous {prev} "
            f"(MAX_SPEED={cfg.max_speed})"
        )
        assert s.speed <= cfg.max_speed, (
            f"o_speed overshot MAX_SPEED at tick {i + 1}: got {s.speed}, "
            f"limit {cfg.max_speed}, previous {prev}"
        )
        saturated = saturated or s.speed == cfg.max_speed
        prev = s.speed
    check(dut, "o_speed", prev, cfg.max_speed, f"after {ticks} ticks from reset")
    assert saturated


# --------------------------------------------------------------------------- #
# FSM transitions
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_run_enters_jump_with_speed_scaled_velocity(dut):
    """i_jump in DINO_RUN arms v = INTIAL_JUMP_VELOCITY - speed/10 and jumps."""
    cfg = await setup(dut)
    speed_before = (await sample(dut)).speed
    await do_tick(dut, jump=True)
    s = await sample(dut)
    dom = Domain(cfg, signed=RTL_COORD_SIGNED)
    exp_v = int(dom.jump_velocity(dom.speed(speed_before)).raw()) & cfg.mask
    ctx = f"one tick with i_jump=1 from reset, speed={speed_before}"
    check(dut, "state", STATE_NAMES.get(s.state), "DINO_JUMP", ctx)
    check(dut, "v", s.v, exp_v, ctx)
    check(dut, "o_ypos", s.y, 0, ctx)  # y only moves once inside DINO_JUMP


@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_run_enters_duck(dut):
    """i_duck in DINO_RUN moves to DINO_DUCK without disturbing y or v."""
    cfg = await setup(dut)
    await do_tick(dut, duck=True)
    s = await sample(dut)
    ctx = "one tick with i_duck=1 from reset"
    check(dut, "state", STATE_NAMES.get(s.state), "DINO_DUCK", ctx)
    check(dut, "o_ypos", s.y, 0, ctx)
    check(dut, "v", s.v, 0, ctx)


@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_duck_flag_asserts_one_tick_after_the_state(dut):
    """`ducking` is registered inside DINO_DUCK, so it lags entry by one tick."""
    cfg = await setup(dut)
    await do_tick(dut, duck=True)
    first = await sample(dut)
    check(dut, "ducking", first.ducking, 0, "first tick of i_duck (entering DINO_DUCK)")
    await do_tick(dut, duck=True)
    second = await sample(dut)
    check(dut, "state", STATE_NAMES.get(second.state), "DINO_DUCK", "second tick of i_duck")
    check(dut, "ducking", second.ducking, 1, "second tick of i_duck")


@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_duck_release_returns_to_run(dut):
    """Releasing i_duck leaves DINO_DUCK and clears `ducking` on the same tick."""
    cfg = await setup(dut)
    await do_tick(dut, duck=True, n=2)
    held = await sample(dut)
    check(dut, "ducking", held.ducking, 1, "two ticks of i_duck")
    await do_tick(dut, duck=False)
    s = await sample(dut)
    ctx = "i_duck released after two ticks"
    check(dut, "state", STATE_NAMES.get(s.state), "DINO_RUN", ctx)
    check(dut, "ducking", s.ducking, 0, ctx)


@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_simultaneous_jump_and_duck_from_run(dut):
    """Duck wins the state race in DINO_RUN, but the jump velocity is still armed.

    This mirrors model.py (both `if`s execute, the duck assignment is last), so
    it is characterised rather than flagged: DINO_DUCK is entered with a stale
    non-zero v left in the register.
    """
    cfg = await setup(dut)
    speed_before = (await sample(dut)).speed
    await do_tick(dut, jump=True, duck=True)
    s = await sample(dut)
    dom = Domain(cfg, signed=RTL_COORD_SIGNED)
    exp_v = int(dom.jump_velocity(dom.speed(speed_before)).raw()) & cfg.mask
    ctx = "single tick with i_jump=1 and i_duck=1 from DINO_RUN"
    check(dut, "state", STATE_NAMES.get(s.state), "DINO_DUCK", ctx)
    check(dut, "v", s.v, exp_v, ctx)


# --------------------------------------------------------------------------- #
# Jump trajectory  (bug exposure - see notes in the reply)
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_jump_leaves_the_ground(dut):
    """A held jump must lift the dino: o_ypos > 0 within a few ticks.

    FAILS: DINO_JUMP tests `if (y <= 0)` against the *registered* y, which is
    still 0 on the first tick after the transition, so every jump is cancelled
    before y is ever written.
    """
    cfg = await setup(dut)
    await do_tick(dut, jump=True)          # RUN -> JUMP, v armed
    trace = []
    for i in range(6):
        await do_tick(dut, jump=True)
        s = await sample(dut)
        trace.append(f"tick {i + 1}: {s.describe(cfg)}")
        if s.y > 0:
            dut._log.info("airborne after %d ticks: %s", i + 1, s.describe(cfg))
            return
    raise AssertionError(
        "o_ypos never left 0 while i_jump was held: got 0, expected > 0 after "
        "at most 6 ticks in DINO_JUMP.\n  " + "\n  ".join(trace)
    )


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_duck_in_air_enters_drop_state(dut):
    """i_duck while airborne must enter DINO_DROP with v cleared.

    FAILS for the same root cause as test_jump_leaves_the_ground: the dino is
    never airborne, so DINO_DROP is unreachable from the primary inputs.
    """
    cfg = await setup(dut)
    await do_tick(dut, jump=True)
    airborne = None
    for _ in range(6):
        await do_tick(dut, jump=True)
        s = await sample(dut)
        if s.y > 0 and s.state == JUMP:
            airborne = s
            break
    assert airborne is not None, (
        "could not reach an airborne DINO_JUMP state: o_ypos stayed 0 for 6 "
        f"ticks of held i_jump (last sample: {s.describe(cfg)})"
    )
    await do_tick(dut, jump=True, duck=True)
    s = await sample(dut)
    ctx = f"i_duck asserted while airborne at y={airborne.y}"
    check(dut, "state", STATE_NAMES.get(s.state), "DINO_DROP", ctx)
    check(dut, "v", s.v, 0, ctx)


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_held_jump_trajectory_matches_reference(dut):
    """Full held-jump arc - rise, apex, land - against the reference model.

    FAILS on the first tick in DINO_JUMP; the reference lifts the dino, the RTL
    cancels the jump.  Once the landing compare is fixed this test also covers
    the apex clamp and the descent.
    """
    cfg = await setup(dut)
    ref = ReferenceModel(cfg)
    landed = False
    for i in range(120):
        jump = not landed
        await do_tick(dut, jump=jump)
        ref.step(jump=jump, duck=False)
        s = await sample(dut)
        compare(dut, cfg, s, ref, f"held-jump tick {i + 1}")
        assert s.y <= cfg.max_jump_height + abs(cfg.gravity_signed) * 2, (
            f"o_ypos {s.y} exceeded MAX_JUMP_HEIGHT {cfg.max_jump_height} at "
            f"tick {i + 1} ({s.describe(cfg)})"
        )
        if ref.state == RUN and i > 2:
            landed = True
            break
    assert landed, (
        f"reference model did not complete a jump in 120 ticks "
        f"(MIN_JUMP_HEIGHT={cfg.min_jump_height}, MAX={cfg.max_jump_height})"
    )


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_reached_min_height_tracks_min_jump_height(dut):
    """reached_min_height sets exactly when the registered y passes MIN_JUMP_HEIGHT.

    FAILS while the jump is cancelled on tick one: y never reaches
    MIN_JUMP_HEIGHT, so the flag never sets.
    """
    cfg = await setup(dut)
    await do_tick(dut, jump=True)
    prev_y = 0
    peak_y = 0
    for i in range(60):
        await do_tick(dut, jump=True)
        s = await sample(dut)
        peak_y = max(peak_y, s.y)
        if prev_y >= cfg.min_jump_height and s.state == JUMP:
            check(
                dut,
                "reached_min_height",
                s.rmh,
                1,
                f"tick {i + 1}, previous y={prev_y} >= MIN_JUMP_HEIGHT={cfg.min_jump_height}",
            )
            dut._log.info("min height flagged at tick %d (%s)", i + 1, s.describe(cfg))
            return
        if s.state == JUMP:
            check(
                dut,
                "reached_min_height",
                s.rmh,
                0,
                f"tick {i + 1}, previous y={prev_y} < MIN_JUMP_HEIGHT={cfg.min_jump_height}",
            )
        prev_y = s.y
    raise AssertionError(
        f"reached_min_height never asserted in 60 ticks of held i_jump: "
        f"MIN_JUMP_HEIGHT={cfg.min_jump_height}, highest y reached={peak_y} "
        f"(MAX_JUMP_HEIGHT={cfg.max_jump_height}, GRAVITY={cfg.gravity_signed})"
    )


# --------------------------------------------------------------------------- #
# Sprite / renderer / collider outputs
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=50, timeout_unit="us")
async def test_sprite_follows_ducking(dut):
    """dino_height and the render texture switch with the `ducking` register."""
    cfg = await setup(dut)
    await do_tick(dut, duck=True, n=2)
    await idle_clocks(dut, 1)  # sprite registers are clocked, not tick gated
    s = await sample(dut)
    ctx = "two ticks of i_duck, one idle clock"
    check(dut, "ducking", s.ducking, 1, ctx)
    check(dut, "dino_height", s.height, cfg.dino_height_duck, ctx)
    check(dut, "render texture", s.render_tex, cfg.tex_dino_duck, ctx)

    await do_tick(dut, duck=False)
    await idle_clocks(dut, 1)
    s = await sample(dut)
    ctx = "i_duck released, one idle clock"
    check(dut, "ducking", s.ducking, 0, ctx)
    check(dut, "dino_height", s.height, cfg.dino_height_standing, ctx)
    check(dut, "render texture", s.render_tex, cfg.tex_dino_run, ctx)


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_render_fields_track_position(dut):
    """o_render always carries DINO_X_POS and the current o_ypos."""
    cfg = await setup(dut)
    for i in range(20):
        jump = i % 3 == 0
        duck = i % 5 == 0
        await do_tick(dut, jump=jump, duck=duck)
        s = await sample(dut)
        ctx = f"tick {i + 1}, jump={int(jump)}, duck={int(duck)}"
        check(dut, "render x", s.render_x, cfg.dino_x_pos, ctx)
        check(dut, "render y", s.render_y, s.y, ctx)


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_collision_is_a_function_of_position_and_height(dut):
    """o_collision is X-free and identical whenever (y, height) repeats."""
    cfg = await setup(dut)
    seen = {}
    for i in range(30):
        duck = (i // 4) % 2 == 0
        await do_tick(dut, duck=duck)
        await idle_clocks(dut, 1)
        s = await sample(dut)
        key = (s.y, s.height)
        if key in seen:
            check(
                dut,
                "o_collision",
                s.collision,
                seen[key],
                f"tick {i + 1}, repeated (y={s.y}, height={s.height})",
            )
        else:
            seen[key] = s.collision
    assert len(seen) >= 2, (
        "collider never saw more than one (y, height) pair - stimulus did not "
        f"change the sprite: {sorted(seen)}"
    )


# --------------------------------------------------------------------------- #
# Back-to-back ticks and randomised comparisons
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_back_to_back_ticks(dut):
    """i_tick held high updates the FSM every clock, with no idle cycle."""
    cfg = await setup(dut)
    model = MirrorModel(cfg)
    await FallingEdge(dut.i_clk)
    dut.i_duck.value = 1
    dut.i_tick.value = 1
    for i in range(12):
        await FallingEdge(dut.i_clk)
        model.step(jump=False, duck=True)
    dut.i_tick.value = 0
    s = await sample(dut)
    ctx = "12 consecutive clocks with i_tick=1 and i_duck=1"
    check(dut, "state", STATE_NAMES.get(s.state), STATE_NAMES.get(model.state), ctx)
    check(dut, "o_speed", s.speed, model.speed, ctx)
    check(dut, "ducking", s.ducking, model.ducking, ctx)


@cocotb.test(timeout_time=500, timeout_unit="us")
async def test_random_matches_rtl_as_written(dut):
    """1000 random ticks against a bit-exact mirror of the RTL (characterisation)."""
    cfg = await setup(dut)
    model = MirrorModel(cfg)
    collisions = {}
    for i in range(1000):
        jump = random.random() < 0.30
        duck = random.random() < 0.15
        await do_tick(dut, jump=jump, duck=duck)
        model.step(jump=jump, duck=duck)
        s = await sample(dut)
        compare(
            dut,
            cfg,
            s,
            model,
            f"iteration {i}, jump={int(jump)}, duck={int(duck)}, seed={SEED}",
        )
        check(dut, "render x", s.render_x, cfg.dino_x_pos, f"iteration {i}, seed={SEED}")
        check(dut, "render y", s.render_y, s.y, f"iteration {i}, seed={SEED}")
        key = (s.y, s.height)
        if key in collisions:
            check(
                dut,
                "o_collision",
                s.collision,
                collisions[key],
                f"iteration {i}, repeated (y={s.y}, height={s.height}), seed={SEED}",
            )
        else:
            collisions[key] = s.collision
    dut._log.info("mirror comparison finished, %d distinct collider inputs", len(collisions))


@cocotb.test(timeout_time=500, timeout_unit="us")
async def test_random_matches_reference(dut):
    """1000 random ticks against the intended (model.py) behaviour.

    FAILS at the first jump: see the notes on the unsigned landing compare, the
    unsigned `v > DROP_VELOCITY` compare and the unsigned drop-step product.
    """
    cfg = await setup(dut)
    ref = ReferenceModel(cfg)
    for i in range(1000):
        jump = random.random() < 0.30
        duck = random.random() < 0.15
        await do_tick(dut, jump=jump, duck=duck)
        ref.step(jump=jump, duck=duck)
        s = await sample(dut)
        compare(
            dut,
            cfg,
            s,
            ref,
            f"iteration {i}, jump={int(jump)}, duck={int(duck)}, seed={SEED}",
        )
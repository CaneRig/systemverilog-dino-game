"""Tests for obsticle_generator: spawn rules, scrolling, retirement, gap and
type randomisation, collider/renderer encoding, and a cycle-accurate comparison
against a fixed-point reference model of model.py's ObsticleGenerator."""

import os
import random
from dataclasses import dataclass

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly

CLK_PERIOD_NS = 10
SEED = int(os.environ.get("SEED", 0))

# --------------------------------------------------------------------------- #
# Geometry
#
# None of the bus geometry is hardcoded: the values below are only defaults and
# are replaced in configure() with what the toplevel reports. COORD_WIDTH,
# FRACTIONAL_PART_WIDTH, SCREEN_WIDTH and the speed constants are read from the
# dbg_* echoes in dut.sv; the field widths are derived from the port widths
# themselves. Changing dino_pkg therefore needs no edit here.
# --------------------------------------------------------------------------- #

FRAC = 6                       # FRACTIONAL_PART_WIDTH
MANT = 1 << FRAC               # MANTISSA
COORD_W = 14                   # COORD_WIDTH
COORD_MAX = (1 << COORD_W) - 1
COLLIDER_W = 4 * COORD_W
TEXTURE_W = 5
RENDER_W = TEXTURE_W + 2 * COORD_W
XW = 19                        # internal x / gap width in the RTL
TEX_NONE = (1 << TEXTURE_W) - 1
N_SLOTS = 5

SCREEN_W = 240
SCREEN_FX = SCREEN_W * MANT
GATED = True

INITIAL_SPEED = 5 * MANT
MAX_SPEED = 13 * MANT
ACCELERATION = 1
PTERO_MIN_SPEED = 5 * MANT              # 5.0 px/tick

RND_W = 16                     # random bits the RTL consumes per draw

# The spawn decision and the gap are computed by a free-running pipeline (6 stages at most) from
# registered state and i_speed, and read when i_tick arrives, so every tick has to come this many
# clocks after the previous tick / the last speed change (the real game tick is ~60 Hz).
PIPE_SETTLE = 8

# texture_t encoding
TEX_CACTUS_LARGE_1 = 4
TEX_CACTUS_LARGE_2 = 5
TEX_CACTUS_LARGE_3 = 6
TEX_CACTUS_SMALL_1 = 7
TEX_CACTUS_SMALL_2 = 8
TEX_PTERODACTYL = 9


def configure(dut):
    """Read the bus geometry and the dino_pkg constants back from the toplevel."""
    global FRAC, MANT, COORD_W, COORD_MAX, COLLIDER_W, TEXTURE_W, RENDER_W
    global XW, TEX_NONE, N_SLOTS, SCREEN_W, SCREEN_FX, GATED
    global INITIAL_SPEED, MAX_SPEED, ACCELERATION, PTERO_MIN_SPEED

    N_SLOTS = len(dut.obsticles_valid)
    COLLIDER_W = len(dut.obsticles) // N_SLOTS
    COORD_W = COLLIDER_W // 4                       # rect_t has four coordinates
    RENDER_W = len(dut.renderers) // N_SLOTS
    TEXTURE_W = RENDER_W - 2 * COORD_W              # renderer_t = {texture, x, y}
    XW = len(dut.dbg_obs_x) // N_SLOTS

    COORD_MAX = (1 << COORD_W) - 1
    TEX_NONE = (1 << TEXTURE_W) - 1

    FRAC = sig_int(dut.dbg_frac_w, "dbg_frac_w")
    MANT = 1 << FRAC
    SCREEN_W = sig_int(dut.dbg_screen_w, "dbg_screen_w")
    SCREEN_FX = SCREEN_W * MANT
    GATED = bool(sig_int(dut.dbg_speed_gated, "dbg_speed_gated"))

    INITIAL_SPEED = sig_int(dut.dbg_initial_speed, "dbg_initial_speed")
    MAX_SPEED = sig_int(dut.dbg_max_speed, "dbg_max_speed")
    ACCELERATION = sig_int(dut.dbg_acceleration, "dbg_acceleration")
    PTERO_MIN_SPEED = 5 * MANT

    assert TEXTURE_W > 0, (
        f"implausible renderer geometry: got RENDER_WIDTH={RENDER_W} with "
        f"COORD_WIDTH={COORD_W}, expected RENDER_WIDTH > 2*COORD_WIDTH")
    assert SCREEN_W * MANT <= COORD_MAX, (
        f"SCREEN_WIDTH does not fit the coordinate format: got {SCREEN_W} px in "
        f"Q{COORD_W - FRAC}.{FRAC}, which tops out at {COORD_MAX // MANT} px")


@dataclass(frozen=True)
class ObsType:
    tex: int
    w: int
    h: int
    y: int
    min_gap: int
    min_speed: int


# The obstacle table of obsticle_generator (the function tables at the top of the RTL), sorted
# by min_speed. Heights / widths are in pixels. The three pterodactyls share width and height; they
# differ in flight height: 40, 20 and (duck height + 2) = 30 px.
LARGE_MIN_SPEED = 4 * MANT
LARGE_X3_MIN_SPEED = MANT * 25 // 6
TABLE = (
    ObsType(TEX_CACTUS_SMALL_1, 11, 19, 0, 100, 0),
    ObsType(TEX_CACTUS_SMALL_2, 20, 19, 0, 100, 0),
    ObsType(TEX_CACTUS_LARGE_1, 16, 22, 0, 100, LARGE_MIN_SPEED),
    ObsType(TEX_CACTUS_LARGE_2, 30, 22, 0, 100, LARGE_MIN_SPEED),
    ObsType(TEX_CACTUS_LARGE_3, 40, 22, 0, 100, LARGE_X3_MIN_SPEED),
    ObsType(TEX_PTERODACTYL, 20, 23, 40, 150, PTERO_MIN_SPEED),
    ObsType(TEX_PTERODACTYL, 20, 23, 20, 150, PTERO_MIN_SPEED),
    ObsType(TEX_PTERODACTYL, 20, 23, 30, 150, PTERO_MIN_SPEED),
)
N_TYPES = len(TABLE)
PTERO_IDS = tuple(i for i, t in enumerate(TABLE) if t.tex == TEX_PTERODACTYL)


def w_fx(type_id: int) -> int:
    return TABLE[type_id].w << FRAC


# --------------------------------------------------------------------------- #
# Low level helpers
# --------------------------------------------------------------------------- #

def sig_int(sig, name: str) -> int:
    """int(sig.value) with a useful message when the signal carries X/Z."""
    try:
        return int(sig.value)
    except ValueError as exc:
        raise ValueError(f"{name} is not resolvable: {sig.value!r}") from exc


def to_signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def field_of(word: int, offset: int, width: int) -> int:
    return (word >> offset) & ((1 << width) - 1)


def unpack_collider(word: int, slot: int):
    """rect_t = {min_x, max_x, min_y, max_y}, min_x in the MSBs."""
    v = field_of(word, slot * COLLIDER_W, COLLIDER_W)
    return (
        field_of(v, 3 * COORD_W, COORD_W),   # min_x
        field_of(v, 2 * COORD_W, COORD_W),   # max_x
        field_of(v, 1 * COORD_W, COORD_W),   # min_y
        field_of(v, 0, COORD_W),             # max_y
    )


def unpack_renderer(word: int, slot: int):
    """renderer_t = {texture, x, y}, texture in the MSBs."""
    v = field_of(word, slot * RENDER_W, RENDER_W)
    return (
        field_of(v, 2 * COORD_W, TEXTURE_W),  # texture
        field_of(v, COORD_W, COORD_W),        # x
        field_of(v, 0, COORD_W),              # y
    )


def clamp_coord(value: int) -> int:
    """The saturation the RTL applies when narrowing the internal x to COORD_WIDTH."""
    if value < 0:
        return 0
    if value > COORD_MAX:
        return COORD_MAX
    return value


def expected_collider(x: int, type_id: int):
    t = TABLE[type_id]
    return (
        clamp_coord(x),
        clamp_coord(x + w_fx(type_id)),
        t.y << FRAC,
        (t.y + t.h) << FRAC,
    )


def expected_renderer(x: int, type_id: int, active: bool):
    if not active:
        return (TEX_NONE, 0, 0)
    return (TABLE[type_id].tex, clamp_coord(x), TABLE[type_id].y << FRAC)


def check(name: str, got, exp, ctx: str = ""):
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: got {got}, expected {exp}"
    )


# --------------------------------------------------------------------------- #
# Snapshots
# --------------------------------------------------------------------------- #

@dataclass
class Decision:
    """Everything the DUT computes combinationally for the upcoming tick."""
    spawn_now: int
    free_found: int
    free_idx: int
    sel_type: int
    max_type_idx: int
    rnd_type: int
    rnd_gap: int
    gap_min: int
    new_gap: int


@dataclass
class State:
    """Registered state plus the outputs derived from it."""
    x: list
    type: list
    gap: list
    active: list
    last_idx: int
    colliders: list
    renderers: list


def snap_decision(dut) -> Decision:
    return Decision(
        spawn_now=sig_int(dut.dbg_spawn_now, "dbg_spawn_now"),
        free_found=sig_int(dut.dbg_free_found, "dbg_free_found"),
        free_idx=sig_int(dut.dbg_free_idx, "dbg_free_idx"),
        sel_type=sig_int(dut.dbg_sel_type, "dbg_sel_type"),
        max_type_idx=sig_int(dut.dbg_max_type_idx, "dbg_max_type_idx"),
        rnd_type=sig_int(dut.dbg_rnd_type, "dbg_rnd_type"),
        rnd_gap=sig_int(dut.dbg_rnd_gap, "dbg_rnd_gap"),
        gap_min=sig_int(dut.dbg_gap_min, "dbg_gap_min"),
        new_gap=sig_int(dut.dbg_new_gap, "dbg_new_gap"),
    )


def snap_state(dut) -> State:
    n = len(dut.obsticles_valid)
    xs = sig_int(dut.dbg_obs_x, "dbg_obs_x")
    ts = sig_int(dut.dbg_obs_type, "dbg_obs_type")
    gs = sig_int(dut.dbg_obs_gap, "dbg_obs_gap")
    valid = sig_int(dut.obsticles_valid, "obsticles_valid")
    col = sig_int(dut.obsticles, "obsticles")
    ren = sig_int(dut.renderers, "renderers")
    return State(
        x=[to_signed(field_of(xs, i * XW, XW), XW) for i in range(n)],
        type=[field_of(ts, i * 3, 3) for i in range(n)],
        gap=[field_of(gs, i * XW, XW) for i in range(n)],
        active=[bool((valid >> i) & 1) for i in range(n)],
        last_idx=sig_int(dut.dbg_last_idx, "dbg_last_idx"),
        colliders=[unpack_collider(col, i) for i in range(n)],
        renderers=[unpack_renderer(ren, i) for i in range(n)],
    )


# --------------------------------------------------------------------------- #
# Reference model
#
# model.py's ObsticleGenerator uses floats, an unbounded obstacle list and nine
# obstacle types; the RTL uses Q<8.6> fixed point, five slots and eight types
# (texture_t has no third small-cactus sprite). The class below is therefore a
# re-implementation of the same algorithm in the RTL's number system rather than
# an import of model.py -- see the reply for the full list of differences.
#
# The two 16-bit random words are taken from the DUT, so the RNG is the only
# oracle input; every decision derived from them is predicted independently.
# --------------------------------------------------------------------------- #

@dataclass
class RefStep:
    spawn: bool
    free_idx: int
    free_found: bool
    sel_type: int
    max_type_idx: int
    gap_min: int
    new_gap: int


class ObsGenRef:
    def __init__(self, slots: int, screen_fx: int = None, gated: bool = None):
        self.n = slots
        self.screen_fx = SCREEN_FX if screen_fx is None else screen_fx
        self.gated = GATED if gated is None else gated
        self.reset()

    def reset(self):
        self.x = [0] * self.n
        self.type = [0] * self.n
        self.gap = [0] * self.n
        self.active = [False] * self.n
        self.last = 0

    def max_type_idx(self, speed: int) -> int:
        if not self.gated:
            return N_TYPES - 1
        return max(i for i in range(N_TYPES) if TABLE[i].min_speed <= speed)

    def draw(self, speed: int, rnd_type: int, rnd_gap: int):
        max_idx = self.max_type_idx(speed)
        sel = (rnd_type * (max_idx + 1)) >> RND_W
        gap_min = TABLE[sel].w * speed + (TABLE[sel].min_gap << FRAC)
        new_gap = gap_min + (((gap_min >> 1) * rnd_gap) >> RND_W)
        return max_idx, sel, gap_min, new_gap

    def step(self, speed: int, rnd_type: int, rnd_gap: int) -> RefStep:
        """One game tick, in the same order model.py uses: move, retire, spawn."""
        nx = list(self.x)
        na = [False] * self.n
        for i in range(self.n):
            if self.active[i]:
                nx[i] = self.x[i] - speed
                na[i] = (nx[i] + w_fx(self.type[i])) >= 0    # keep while x+w >= 0

        free_idx, free_found = 0, False
        for i in range(self.n):
            if not na[i]:
                free_idx, free_found = i, True
                break

        last_edge = nx[self.last] + w_fx(self.type[self.last]) + self.gap[self.last]
        spawn_req = (not any(na)) or (last_edge <= self.screen_fx)
        spawn = spawn_req and free_found

        max_idx, sel, gap_min, new_gap = self.draw(speed, rnd_type, rnd_gap)

        self.x, self.active = nx, na
        if spawn:
            self.x[free_idx] = self.screen_fx
            self.type[free_idx] = sel
            self.gap[free_idx] = new_gap
            self.active[free_idx] = True
            self.last = free_idx

        return RefStep(spawn, free_idx, free_found, sel, max_idx, gap_min, new_gap)


# --------------------------------------------------------------------------- #
# Stimulus helpers
# --------------------------------------------------------------------------- #

async def reset_dut(dut, *, speed: int = None, cycles: int = 4):
    """Pulse reset. Always starts on a falling edge so it is safe to call after
    a sampling phase."""
    await FallingEdge(dut.clk)
    dut.rst.value = 1
    dut.game_tick.value = 0
    if speed is not None:
        dut.speed.value = speed
    await ClockCycles(dut.clk, cycles)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)


async def setup(dut, *, seed: int = SEED):
    """Start the clock, read the geometry back from the DUT, reset it.

    The speed is left at INITIAL_SPEED; each test drives the speed it wants
    through gtick(), which happens after configure() has run and so cannot pick
    up a stale constant.
    """
    random.seed(seed)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, units="ns").start())
    dut.rst.value = 1
    dut.game_tick.value = 0
    dut.speed.value = 0
    # let the continuous assigns settle before reading the parameter echoes
    await ClockCycles(dut.clk, 2)
    await ReadOnly()
    configure(dut)
    await FallingEdge(dut.clk)
    dut.speed.value = INITIAL_SPEED
    await reset_dut(dut, speed=INITIAL_SPEED)


async def gtick(dut, speed: int = None):
    """One game tick, PIPE_SETTLE clocks after the speed was applied (and the previous tick).
    Returns (pre-edge decision, post-edge state)."""
    await FallingEdge(dut.clk)
    if speed is not None:
        dut.speed.value = speed
    await ClockCycles(dut.clk, PIPE_SETTLE)
    await FallingEdge(dut.clk)
    dut.game_tick.value = 1
    await ReadOnly()
    decision = snap_decision(dut)
    await FallingEdge(dut.clk)
    dut.game_tick.value = 0
    await ReadOnly()
    state = snap_state(dut)
    return decision, state


async def sample_state(dut) -> State:
    await ReadOnly()
    return snap_state(dut)


def check_outputs(state: State, ctx: str):
    """o_obsticles / o_renderers must be a pure function of the slot registers."""
    for i, (x, t, act) in enumerate(zip(state.x, state.type, state.active)):
        check(f"collider[{i}]", state.colliders[i], expected_collider(x, t),
              f"{ctx}, x={x}, type={t}")
        check(f"renderer[{i}]", state.renderers[i], expected_renderer(x, t, act),
              f"{ctx}, x={x}, type={t}, active={act}")


def check_geometry(state: State, ctx: str):
    """Live obstacles must have a sane, non-degenerate box in the play region."""
    for i, act in enumerate(state.active):
        if not act:
            continue
        min_x, max_x, min_y, max_y = state.colliders[i]
        t = TABLE[state.type[i]]
        assert max_y > min_y, (
            f"slot {i} degenerate y box ({ctx}): got {min_y}..{max_y}, "
            f"expected height {t.h << FRAC}")
        check(f"slot {i} height", max_y - min_y, t.h << FRAC, ctx)
        assert min_y == t.y << FRAC, (
            f"slot {i} min_y ({ctx}): got {min_y}, expected {t.y << FRAC}")
        assert state.x[i] + w_fx(state.type[i]) >= 0, (
            f"slot {i} still active past the left edge ({ctx}): "
            f"got x={state.x[i]}, width={w_fx(state.type[i])}")


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

@cocotb.test()
async def test_reset(dut):
    """After reset no obstacle is valid and every renderer slot is blank."""
    await setup(dut)
    st = await sample_state(dut)
    check("obsticles_valid", st.active, [False] * len(st.active), "after reset")
    check("last_idx", st.last_idx, 0, "after reset")
    for i in range(len(st.active)):
        check(f"obs_x[{i}]", st.x[i], 0, "after reset")
        check(f"obs_type[{i}]", st.type[i], 0, "after reset")
        check(f"obs_gap[{i}]", st.gap[i], 0, "after reset")
        check(f"renderer[{i}]", st.renderers[i], (TEX_NONE, 0, 0), "after reset")


@cocotb.test()
async def test_tick_gating(dut):
    """Without i_tick the state never changes, however many clocks pass."""
    await setup(dut)
    _, after_one = await gtick(dut)
    await ClockCycles(dut.clk, 40)
    st = await sample_state(dut)
    check("state without ticks", (st.x, st.type, st.gap, st.active),
          (after_one.x, after_one.type, after_one.gap, after_one.active),
          "40 idle clocks after a single tick")


@cocotb.test()
async def test_first_spawn(dut):
    """The first tick spawns exactly one obstacle at the right screen edge."""
    await setup(dut)
    dec, st = await gtick(dut)
    check("spawn_now", dec.spawn_now, 1, "first tick after reset")
    check("free_idx", dec.free_idx, 0, "first tick after reset")
    check("active count", sum(st.active), 1, "first tick after reset")
    check("active slot", st.active[0], True, "first tick after reset")
    check("obs_x[0]", st.x[0], SCREEN_FX, "first tick after reset")
    check("last_idx", st.last_idx, 0, "first tick after reset")
    check("collider[0].min_x", st.colliders[0][0], clamp_coord(SCREEN_FX), "first tick")
    check_outputs(st, "first tick")
    for i in range(1, len(st.active)):
        check(f"renderer[{i}]", st.renderers[i], (TEX_NONE, 0, 0), "unused slot")


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_scroll_speed(dut):
    """Every live obstacle moves left by exactly i_speed per tick."""
    await setup(dut)
    for speed in (0, 1, INITIAL_SPEED, MAX_SPEED, MAX_SPEED - 1):
        await reset_dut(dut, speed=speed)
        prev = await sample_state(dut)
        for tick_no in range(30):
            dec, st = await gtick(dut, speed)
            for i in range(len(st.active)):
                spawned = dec.spawn_now and dec.free_idx == i
                if spawned:
                    check(f"obs_x[{i}] on spawn", st.x[i], SCREEN_FX,
                          f"speed={speed}, tick={tick_no}")
                elif prev.active[i]:
                    check(f"obs_x[{i}]", st.x[i], prev.x[i] - speed,
                          f"speed={speed}, tick={tick_no}, previous x={prev.x[i]}")
                else:
                    check(f"obs_x[{i}] (idle slot)", st.x[i], prev.x[i],
                          f"speed={speed}, tick={tick_no}")
            prev = st
    dut._log.info("scroll checked for speeds 0, 1, 5.0, 13.0 and 13.0-1lsb")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_retire_boundary(dut):
    """An obstacle stays live while x + width == 0 and retires one tick later."""
    await setup(dut)          # 1 px per tick, so every x is hit exactly
    dec, st = await gtick(dut, MANT)
    slot = dec.free_idx
    type_id = st.type[slot]
    saw_exact_zero = False
    for tick_no in range(2 + SCREEN_W + TABLE[type_id].w):
        prev = st
        dec, st = await gtick(dut, MANT)
        reused = dec.spawn_now and dec.free_idx == slot
        edge_after = prev.x[slot] - MANT + w_fx(type_id)
        if reused:
            check("reuse only after retirement", edge_after < 0, True,
                  f"slot {slot} reused at tick {tick_no} with x+w={edge_after}")
            break
        if edge_after == 0:
            saw_exact_zero = True
            check(f"slot {slot} active at x+w==0", st.active[slot], True,
                  f"tick {tick_no}, x={st.x[slot]}, width={w_fx(type_id)}")
        elif edge_after < 0:
            check(f"slot {slot} retired at x+w<0", st.active[slot], False,
                  f"tick {tick_no}, x={st.x[slot]}, width={w_fx(type_id)}")
            break
        else:
            check(f"slot {slot} still active", st.active[slot], True,
                  f"tick {tick_no}, x+w={edge_after}")
    check("boundary x+width==0 exercised", saw_exact_zero, True,
          f"slot {slot}, type {type_id}")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_spawn_condition(dut):
    """A spawn happens iff the field is empty or last.x+width+gap <= SCREEN_W."""
    await setup(dut)
    speed = INITIAL_SPEED
    st = await sample_state(dut)
    for tick_no in range(600):
        pre = st
        # predict from the pre-tick registers exactly as the RTL does
        nx, na = list(pre.x), [False] * len(pre.x)
        for i in range(len(pre.x)):
            if pre.active[i]:
                nx[i] = pre.x[i] - speed
                na[i] = (nx[i] + w_fx(pre.type[i])) >= 0
        last = pre.last_idx
        last_edge = nx[last] + w_fx(pre.type[last]) + pre.gap[last]
        screen_fx = SCREEN_FX
        exp_free = next((i for i in range(len(na)) if not na[i]), None)
        exp_spawn = ((not any(na)) or (last_edge <= screen_fx)) and exp_free is not None

        dec, st = await gtick(dut, speed)
        ctx = (f"tick {tick_no}, speed={speed}, last_edge={last_edge}, "
               f"screen={screen_fx}, active={pre.active}")
        check("spawn_now", bool(dec.spawn_now), exp_spawn, ctx)
        check("free_found", bool(dec.free_found), exp_free is not None, ctx)
        if exp_free is not None:
            check("free_idx", dec.free_idx, exp_free, ctx)
        speed = min(speed + ACCELERATION, MAX_SPEED)


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_gap_and_type_formulas(dut):
    """sel_type and gap follow rand(0,max) and rand(min_gap, 1.5*min_gap)."""
    await setup(dut)
    speed = INITIAL_SPEED
    ref = ObsGenRef(len(dut.obsticles_valid))
    gated = GATED
    seen_wide = False
    for tick_no in range(500):
        dec, st = await gtick(dut, speed)
        max_idx, sel, gap_min, new_gap = ref.draw(speed, dec.rnd_type, dec.rnd_gap)
        ctx = (f"tick {tick_no}, speed={speed}, rnd_type={dec.rnd_type}, "
               f"rnd_gap={dec.rnd_gap}, seed={SEED}")
        check("max_type_idx", dec.max_type_idx, max_idx, ctx)
        check("sel_type", dec.sel_type, sel, ctx)
        check("gap_min", dec.gap_min, gap_min, ctx)
        check("new_gap", dec.new_gap, new_gap, ctx)
        assert gap_min <= dec.new_gap <= gap_min + (gap_min >> 1), (
            f"gap out of [min, 1.5*min] ({ctx}): got {dec.new_gap}, "
            f"expected within [{gap_min}, {gap_min + (gap_min >> 1)}]")
        if dec.spawn_now:
            check("stored gap", st.gap[dec.free_idx], new_gap, ctx)
            check("stored type", st.type[dec.free_idx], sel, ctx)
            if new_gap > gap_min:
                seen_wide = True
        speed = min(speed + ACCELERATION, MAX_SPEED)
    check("randomised gap ever exceeded its minimum", seen_wide, True, f"seed={SEED}")


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_speed_gating(dut):
    """Large cacti unlock at 4.0 px/tick, the 3-wide one at 4.17, pterodactyls at 5.0 when
    SPEED_GATED_TYPES is set."""
    await setup(dut)
    gated = GATED
    for speed, exp_gated_max in ((0, 1), (LARGE_MIN_SPEED - 1, 1), (LARGE_MIN_SPEED, 3),
                                 (LARGE_X3_MIN_SPEED - 1, 3), (LARGE_X3_MIN_SPEED, 4),
                                 (PTERO_MIN_SPEED - 1, 4), (PTERO_MIN_SPEED, N_TYPES - 1),
                                 (MAX_SPEED, N_TYPES - 1)):
        exp_max = exp_gated_max if gated else N_TYPES - 1
        dec, _ = await gtick(dut, speed)
        check("max_type_idx", dec.max_type_idx, exp_max,
              f"speed={speed}, gated={gated}")
        assert dec.sel_type <= exp_max, (
            f"sel_type out of range (speed={speed}, gated={gated}): "
            f"got {dec.sel_type}, expected <= {exp_max}")

    # and no pterodactyl may actually reach the field below the threshold
    slow = PTERO_MIN_SPEED - 1
    await reset_dut(dut, speed=slow)
    for tick_no in range(400):
        dec, st = await gtick(dut, slow)
        if dec.spawn_now and gated:
            assert st.type[dec.free_idx] not in PTERO_IDS, (
                f"pterodactyl spawned below its min_speed (tick {tick_no}, "
                f"speed={slow}): got type {st.type[dec.free_idx]}, "
                f"expected one of {tuple(range(5))}")
    dut._log.info("speed gating checked with SPEED_GATED_TYPES=%d", gated)


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_collider_and_renderer_encoding(dut):
    """Colliders and renderers always match the slot registers, incl. blank slots."""
    await setup(dut)
    speed = INITIAL_SPEED
    for tick_no in range(500):
        _, st = await gtick(dut, speed)
        check_outputs(st, f"tick {tick_no}, speed={speed}")
        check_geometry(st, f"tick {tick_no}, speed={speed}")
        for i, act in enumerate(st.active):
            if not act:
                check(f"renderer[{i}] blank", st.renderers[i], (TEX_NONE, 0, 0),
                      f"tick {tick_no}, slot not valid")
        speed = min(speed + ACCELERATION, MAX_SPEED)


@cocotb.test(timeout_time=500, timeout_unit="us")
async def test_coordinate_saturation(dut):
    """min_x clamps at 0 on the left, max_x saturates at COORD_MAX on the right."""
    await setup(dut)
    # the right edge can only overflow COORD_WIDTH if some sprite is wide enough
    right_reachable = any(SCREEN_FX + w_fx(t) > COORD_MAX for t in range(N_TYPES))
    saw_left_clamp = False
    saw_right_saturation = False
    ticks = 0
    for ticks in range(2000):
        _, st = await gtick(dut, MAX_SPEED)
        for i, act in enumerate(st.active):
            if not act:
                continue
            min_x, max_x, _, _ = st.colliders[i]
            x, w = st.x[i], w_fx(st.type[i])
            if x < 0:
                check(f"collider[{i}].min_x clamp", min_x, 0,
                      f"tick {ticks}, x={x}")
                check(f"collider[{i}].max_x", max_x, clamp_coord(x + w),
                      f"tick {ticks}, x={x}, width={w}")
                saw_left_clamp = True
            if x + w > COORD_MAX:
                check(f"collider[{i}].max_x saturation", max_x, COORD_MAX,
                      f"tick {ticks}, x={x}, width={w}")
                saw_right_saturation = True
        if saw_left_clamp and (saw_right_saturation or not right_reachable):
            break
    check("left clamp exercised", saw_left_clamp, True, f"{ticks} ticks at max speed")
    if right_reachable:
        check("right saturation exercised", saw_right_saturation, True,
              f"{ticks} ticks at max speed, screen={SCREEN_W}")
    else:
        dut._log.info("right saturation unreachable with SCREEN_W=%d, skipped",
                      SCREEN_W)


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_zero_speed(dut):
    """At speed 0 the single spawned obstacle neither moves nor is replaced."""
    await setup(dut)
    dec, st = await gtick(dut, 0)
    check("first spawn", dec.spawn_now, 1, "speed=0")
    first_x, first_type = st.x[0], st.type[0]
    for tick_no in range(60):
        dec, st = await gtick(dut, 0)
        check("spawn_now", dec.spawn_now, 0, f"speed=0, tick {tick_no}")
        check("active count", sum(st.active), 1, f"speed=0, tick {tick_no}")
        check("obs_x[0]", st.x[0], first_x, f"speed=0, tick {tick_no}")
        check("obs_type[0]", st.type[0], first_type, f"speed=0, tick {tick_no}")


@cocotb.test(timeout_time=300, timeout_unit="us")
async def test_back_to_back_ticks(dut):
    """Ticks at the closest legal spacing (one every PIPE_SETTLE clocks, MAX_SPEED) keep
    matching the reference model, including its random draws."""
    await setup(dut)
    ref = ObsGenRef(len(dut.obsticles_valid))

    await FallingEdge(dut.clk)
    dut.speed.value = MAX_SPEED
    await ClockCycles(dut.clk, PIPE_SETTLE)
    for n in range(400):
        await FallingEdge(dut.clk)
        dut.game_tick.value = 1
        await ReadOnly()
        st = snap_state(dut)
        dec = snap_decision(dut)
        ctx = f"tick {n}, speed={MAX_SPEED}, seed={SEED}"
        if n:
            check("obs_x", st.x, ref.x, ctx)
            check("obs_active", st.active, ref.active, ctx)
            check_outputs(st, ctx)
        exp = ref.step(MAX_SPEED, dec.rnd_type, dec.rnd_gap)
        check("spawn_now", bool(dec.spawn_now), exp.spawn, ctx)
        await FallingEdge(dut.clk)
        dut.game_tick.value = 0
        await ClockCycles(dut.clk, PIPE_SETTLE - 1)
    dut.game_tick.value = 0
    dut._log.info("400 ticks, %d clocks apart, matched the reference model", PIPE_SETTLE)


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_reset_mid_operation(dut):
    """Reset in the middle of a run clears the field and restarts cleanly."""
    await setup(dut)
    speed = INITIAL_SPEED
    for _ in range(random.randint(20, 120)):
        _, st = await gtick(dut, speed)
        speed = min(speed + ACCELERATION, MAX_SPEED)
    assert any(st.active), f"nothing on the field before reset (seed={SEED})"

    await FallingEdge(dut.clk)
    dut.rst.value = 1
    await ClockCycles(dut.clk, 3)
    st = await sample_state(dut)
    check("obsticles_valid", st.active, [False] * len(st.active), "during reset")
    check("obs_x", st.x, [0] * len(st.x), "during reset")
    check("last_idx", st.last_idx, 0, "during reset")

    await FallingEdge(dut.clk)
    dut.rst.value = 0
    dec, st = await gtick(dut, INITIAL_SPEED)
    check("spawn_now after reset", dec.spawn_now, 1, "first tick after re-reset")
    check("obs_x[0] after reset", st.x[0], SCREEN_FX, "first tick after re-reset")
    check("active count after reset", sum(st.active), 1, "first tick after re-reset")


@cocotb.test(timeout_time=500, timeout_unit="us")
async def test_slot_allocation(dut):
    """Never more live obstacles than slots, and the lowest free slot is used."""
    await setup(dut)          # slow scrolling keeps several alive
    n = len(dut.obsticles_valid)
    max_live = 0
    for tick_no in range(1500):
        dec, st = await gtick(dut, MANT)
        live = sum(st.active)
        max_live = max(max_live, live)
        assert live <= n, (
            f"more live obstacles than slots (tick {tick_no}): got {live}, "
            f"expected <= {n}")
        if dec.spawn_now:
            check("spawned slot is now active", st.active[dec.free_idx], True,
                  f"tick {tick_no}, free_idx={dec.free_idx}")
            check("last_idx follows the spawn", st.last_idx, dec.free_idx,
                  f"tick {tick_no}")
    assert max_live >= 2, (
        f"multi-slot occupancy never exercised: got max {max_live} live "
        f"obstacles, expected >= 2 at 1 px/tick")
    dut._log.info("max simultaneous obstacles at 1 px/tick: %d", max_live)


@cocotb.test(timeout_time=3000, timeout_unit="us")
async def test_type_distribution(dut):
    """Every obstacle type is reachable and no type dominates the RNG."""
    await setup(dut)
    gated = GATED
    counts = [0] * N_TYPES
    spawns = 0
    for _ in range(6000):
        dec, st = await gtick(dut, MAX_SPEED)
        if dec.spawn_now:
            counts[st.type[dec.free_idx]] += 1
            spawns += 1
    dut._log.info("spawns=%d type histogram=%s", spawns, counts)
    assert spawns >= 100, f"too few spawns to judge the RNG: got {spawns}, expected >= 100"
    expected_types = N_TYPES if gated else N_TYPES
    for t in range(expected_types):
        assert counts[t] >= spawns // 25, (
            f"type {t} under-represented (speed={MAX_SPEED}, seed={SEED}): "
            f"got {counts[t]} of {spawns} spawns, expected >= {spawns // 25}")
        assert counts[t] <= spawns // 3, (
            f"type {t} over-represented (speed={MAX_SPEED}, seed={SEED}): "
            f"got {counts[t]} of {spawns} spawns, expected <= {spawns // 3}")


@cocotb.test(timeout_time=500, timeout_unit="us")
async def test_against_reference(dut):
    """Randomised speed profile, tick-by-tick comparison with the reference model."""
    await setup(dut)
    n = len(dut.obsticles_valid)
    gated = GATED
    ref = ObsGenRef(n)
    speed = INITIAL_SPEED
    spawns = 0

    for it in range(1200):
        dec, st = await gtick(dut, speed)
        exp = ref.step(speed, dec.rnd_type, dec.rnd_gap)
        ctx = f"iteration {it}, speed={speed}, seed={SEED}"

        check("spawn_now", bool(dec.spawn_now), exp.spawn, ctx)
        check("free_found", bool(dec.free_found), exp.free_found, ctx)
        check("sel_type", dec.sel_type, exp.sel_type, ctx)
        check("new_gap", dec.new_gap, exp.new_gap, ctx)
        check("obs_x", st.x, ref.x, ctx)
        check("obs_type", st.type, ref.type, ctx)
        check("obs_gap", st.gap, ref.gap, ctx)
        check("obs_active", st.active, ref.active, ctx)
        check("last_idx", st.last_idx, ref.last, ctx)
        check_outputs(st, ctx)
        check_geometry(st, ctx)
        spawns += int(exp.spawn)

        # speed ramp with occasional jitter, all within the legal range
        if random.random() < 0.02:
            speed = random.randint(INITIAL_SPEED, MAX_SPEED)
        else:
            speed = min(speed + ACCELERATION, MAX_SPEED)

    assert spawns >= 20, (
        f"reference run produced too little activity: got {spawns} spawns, "
        f"expected >= 20 (seed={SEED})")
    dut._log.info("1200 ticks matched the reference model, %d spawns", spawns)
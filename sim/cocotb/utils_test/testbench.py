"""Combined tests for aabb_test, add_saturation, lcg_rand, delayer and num2dec.

One wrapper (``dut.sv``) instantiates all the blocks; each testcase drives only
the port group belonging to the block it is checking. The blocks are
independent, so the grouping is purely a packaging convenience.

The reference models here describe the *fixed* RTL: lcg_rand drives `value` and
gates on `next`, add_saturation caps its clamp constants at the representable
range. Run
against the original sources, the corresponding testcases fail by design.
"""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge, Timer

CLK_PERIOD_NS = 10
SETTLE_NS = 1
SEED = int(os.environ.get("SEED", 0))
RAND_ITERS = int(os.environ.get("RAND_ITERS", 600))
EXHAUSTIVE_LIMIT = 1 << 16


# --------------------------------------------------------------------------- #
# Low level helpers
# --------------------------------------------------------------------------- #

def sig_int(sig, name: str) -> int:
    """int(sig.value) with a useful message when the signal is X/Z."""
    try:
        return int(sig.value)
    except ValueError as exc:
        raise ValueError(
            f"signal {name} is not a resolvable 2-state value "
            f"(raw {sig.value!r}) -- it is probably undriven: {exc}"
        ) from exc


def check(dut, name: str, got, exp, ctx: str = ""):
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: "
        f"got {got}, expected {exp} [seed={SEED}]"
    )


async def settle():
    """Let combinational logic propagate before sampling."""
    await Timer(SETTLE_NS, units="ns")


async def setup(dut, *, seed: int = SEED):
    """Start the clock, apply reset, park every input at a known value."""
    random.seed(seed)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, units="ns").start())

    dut.rst.value = 1
    dut.i_valid.value = 0
    dut.i_first.value = 0
    dut.i_second.value = 0
    dut.i_a.value = 0
    dut.i_b.value = 0
    dut.i_a_t.value = 0
    dut.i_b_t.value = 0
    dut.next.value = 0
    dut.dl_valid.value = 0
    dut.dl_data.value = 0
    for name in N2D:
        n2d_num(dut, name).value = 0

    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)


# --------------------------------------------------------------------------- #
# Elaboration constants, read out of the wrapper
# --------------------------------------------------------------------------- #

class Cfg:
    """Widths and parameters as elaborated, so nothing is hard-coded here."""

    def __init__(self, dut):
        self.coord_w = sig_int(dut.o_coord_width, "o_coord_width")
        self.collider_w = sig_int(dut.o_collider_width, "o_collider_width")
        self.add_w = sig_int(dut.o_add_width, "o_add_width")
        self.add_min = sig_int(dut.o_add_min, "o_add_min")
        self.add_max = sig_int(dut.o_add_max, "o_add_max")
        self.lcg_mult = sig_int(dut.o_lcg_mult, "o_lcg_mult")
        self.lcg_incr = sig_int(dut.o_lcg_incr, "o_lcg_incr")
        self.lcg_init = sig_int(dut.o_lcg_init, "o_lcg_init")
        self.coord_max = (1 << self.coord_w) - 1
        self.add_mask = (1 << self.add_w) - 1
        assert self.collider_w == 4 * self.coord_w, (
            f"COLLIDER_WIDTH ({self.collider_w}) is not 4 x COORD_WIDTH "
            f"({self.coord_w}); rect_t is not four packed coordinate fields, "
            "the packing helpers in this testbench do not apply"
        )


async def get_cfg(dut) -> Cfg:
    await settle()
    return Cfg(dut)


# --------------------------------------------------------------------------- #
# rect_t packing -- field order is discovered at run time from a probe in dut.sv (a constant
# rect_t), so the testbench does not depend on the (unsupplied) package declaration.
# --------------------------------------------------------------------------- #

FIELDS = ("min_x", "min_y", "max_x", "max_y")


async def discover_layout(dut, cfg: Cfg) -> dict:
    """Return {field_name: field_index}, index 0 being the LSB field.

    dut.sv exposes a rect_t whose four fields are 1, 2, 4 and 8; the packed vector is decoded.
    """
    probe = {"x": 1, "y": 2, "w": 4, "h": 8}
    await settle()

    packed = sig_int(dut.o_rect_probe, "o_rect_probe")
    expected = {
        "min_x": probe["x"],
        "min_y": probe["y"],
        "max_x": probe["w"],
        "max_y": probe["h"],
    }
    mask = cfg.coord_max
    slices = [(packed >> (i * cfg.coord_w)) & mask for i in range(4)]

    layout = {}
    for name, value in expected.items():
        matches = [i for i, s in enumerate(slices) if s == value and i not in layout.values()]
        assert matches, (
            f"could not locate rect_t field {name} (expected {value}) in the "
            f"packed rect {slices} (fields 1, 2, 4, 8) -- "
            "rect_t is not four coordinate fields as assumed"
        )
        layout[name] = matches[0]

    assert sorted(layout.values()) == [0, 1, 2, 3], (
        f"ambiguous rect_t field layout {layout} from slices {slices}"
    )
    dut._log.info("rect_t layout (LSB field first): %s",
                  [n for n, _ in sorted(layout.items(), key=lambda kv: kv[1])])
    return layout


def pack_rect(layout: dict, cfg: Cfg, min_x, min_y, max_x, max_y) -> int:
    vals = {"min_x": min_x, "min_y": min_y, "max_x": max_x, "max_y": max_y}
    word = 0
    for name, idx in layout.items():
        word |= (vals[name] & cfg.coord_max) << (idx * cfg.coord_w)
    return word


# --------------------------------------------------------------------------- #
# Reference models (inline -- no model/ package was supplied with the RTL)
# --------------------------------------------------------------------------- #

def model_aabb(a, b) -> int:
    """a, b are (min_x, min_y, max_x, max_y). Touching edges count as a hit."""
    right = a[0] > b[2]
    left = a[2] < b[0]
    above = a[1] > b[3]
    below = a[3] < b[1]
    return 0 if (right or left or above or below) else 1


def model_box(cfg: Cfg, x, y, w, h):
    """Bottom-left + size -> rect, saturating at COORD_MAX (the way dino_controller builds its box)."""
    return (
        x & cfg.coord_max,
        y & cfg.coord_max,
        min(x + w, cfg.coord_max),
        min(y + h, cfg.coord_max),
    )


def model_add_sat(a, b, width, min_value, max_value) -> int:
    """Clamp a+b to [MIN_VALUE, MAX_VALUE], limits capped at what WIDTH holds."""
    mask = (1 << width) - 1
    eff_min = min(min_value, mask)
    eff_max = min(max_value, mask)
    full = a + b                      # WIDTH+1 bits, cannot wrap
    if full < eff_min:
        return eff_min
    if full > eff_max:
        return eff_max
    return full


def model_lcg_next(seed, cfg: Cfg) -> int:
    return (seed * cfg.lcg_mult + cfg.lcg_incr) & 0xFFFF_FFFF


# --------------------------------------------------------------------------- #
# aabb_test
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_reset(dut):
    """Every output sits at its documented reset value after reset."""
    await setup(dut)
    cfg = await get_cfg(dut)
    check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 0, "just after reset")
    check(dut, "o_lcg_seed", sig_int(dut.o_lcg_seed, "o_lcg_seed"), cfg.lcg_init,
          "just after reset")
    # combinational blocks: all-zero inputs
    check(dut, "o_sum", sig_int(dut.o_sum, "o_sum"),
          model_add_sat(0, 0, cfg.add_w, cfg.add_min, cfg.add_max), "i_a=0 i_b=0")


async def apply_pair(dut, layout, cfg, a, b, *, valid: int = 1):
    """Drive a rect pair and i_valid on the falling edge. Does not wait further."""
    await FallingEdge(dut.clk)
    dut.i_first.value = pack_rect(layout, cfg, *a)
    dut.i_second.value = pack_rect(layout, cfg, *b)
    dut.i_valid.value = valid


async def drive_pair(dut, layout, cfg, a, b):
    """Apply a rect pair with i_valid=1 and return the result one clock later."""
    await apply_pair(dut, layout, cfg, a, b)
    await RisingEdge(dut.clk)   # this edge captures the comparison
    await FallingEdge(dut.clk)
    dut.i_valid.value = 0       # one-cycle pulse; result stays parked
    await settle()
    return sig_int(dut.o_collide, "o_collide")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_aabb_directed_cases(dut):
    """Overlap, containment, identity and separation on each of the four sides."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)

    base = (100, 100, 200, 200)
    cases = [
        ("identical",        base,                     1),
        ("partial overlap",  (150, 150, 250, 250),     1),
        ("b inside a",       (120, 120, 180, 180),     1),
        ("a inside b",       (0, 0, 400, 400),         1),
        ("clear right",      (300, 100, 400, 200),     0),
        ("clear left",       (0, 100, 50, 200),        0),
        ("clear above",      (100, 300, 200, 400),     0),
        ("clear below",      (100, 0, 200, 50),        0),
        ("diagonal miss",    (300, 300, 400, 400),     0),
        ("x overlap only",   (150, 300, 250, 400),     0),
        ("y overlap only",   (300, 150, 400, 250),     0),
    ]
    for name, other, exp in cases:
        got = await drive_pair(dut, layout, cfg, base, other)
        check(dut, "o_collide", got, exp, f"{name}: first={base} second={other}")
        # the predicate is symmetric in its two operands
        got_swapped = await drive_pair(dut, layout, cfg, other, base)
        check(dut, "o_collide", got_swapped, exp, f"{name} swapped: "
              f"first={other} second={base}")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_aabb_edge_touching_boundary(dut):
    """Edges that just touch collide; one unit further apart does not (all 4 sides)."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)

    a = (100, 100, 200, 200)
    boundary = [
        ("right touch", (200, 100, 300, 200), 1),
        ("right gap",   (201, 100, 301, 200), 0),
        ("left touch",  (0, 100, 100, 200),   1),
        ("left gap",    (0, 100, 99, 200),    0),
        ("top touch",   (100, 200, 200, 300), 1),
        ("top gap",     (100, 201, 200, 301), 0),
        ("bottom touch", (100, 0, 200, 100),  1),
        ("bottom gap",  (100, 0, 200, 99),    0),
    ]
    for name, other, exp in boundary:
        got = await drive_pair(dut, layout, cfg, a, other)
        check(dut, "o_collide", got, exp, f"{name}: first={a} second={other}")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_aabb_degenerate_and_extreme_rects(dut):
    """Zero-area rects and rects at coordinate 0 / max still compare correctly."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)
    m = cfg.coord_max

    cases = [
        ("point in rect",   (5, 5, 5, 5),   (0, 0, 10, 10), 1),
        ("point on corner", (10, 10, 10, 10), (0, 0, 10, 10), 1),
        ("point outside",   (11, 10, 11, 10), (0, 0, 10, 10), 0),
        ("origin rects",    (0, 0, 0, 0),   (0, 0, 0, 0),   1),
        ("max rects",       (m, m, m, m),   (m, m, m, m),   1),
        ("origin vs max",   (0, 0, 0, 0),   (m, m, m, m),   0),
        ("full span",       (0, 0, m, m),   (m, m, m, m),   1),
    ]
    for name, a, b, exp in cases:
        got = await drive_pair(dut, layout, cfg, a, b)
        check(dut, "o_collide", got, exp, f"{name}: first={a} second={b}")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_aabb_registered_latency(dut):
    """o_collide is the registered result of the inputs of the previous clock."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)

    hit_a, hit_b = (0, 0, 10, 10), (5, 5, 15, 15)
    miss_b = (100, 100, 110, 110)

    # park on a miss so the register is known to hold 0
    await drive_pair(dut, layout, cfg, hit_a, miss_b)

    await apply_pair(dut, layout, cfg, hit_a, hit_b)
    await settle()
    check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 0,
          "same cycle the overlapping inputs are applied with i_valid=1 -- the "
          "output must not be combinational")
    await RisingEdge(dut.clk)
    await settle()
    check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 1,
          "one clock after applying overlapping inputs with i_valid=1")

    # output holds while the inputs and i_valid are held
    for i in range(3):
        await RisingEdge(dut.clk)
        await settle()
        check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 1,
              f"held overlapping inputs with i_valid=1, extra clock {i}")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_aabb_back_to_back_results(dut):
    """A new rect pair every clock produces one result per clock, in order."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)

    a = (100, 100, 200, 200)
    stream = [
        (150, 150, 250, 250),   # hit
        (300, 300, 400, 400),   # miss
        (100, 100, 200, 200),   # hit
        (0, 0, 50, 50),         # miss
        (199, 199, 201, 201),   # hit
        (201, 201, 202, 202),   # miss
    ]
    expected = [model_aabb(a, b) for b in stream]

    await apply_pair(dut, layout, cfg, a, stream[0])   # i_valid stays high throughout

    for i in range(len(stream)):
        await RisingEdge(dut.clk)      # captures pair i
        await FallingEdge(dut.clk)
        if i + 1 < len(stream):
            dut.i_second.value = pack_rect(layout, cfg, *stream[i + 1])
        else:
            dut.i_valid.value = 0
        await settle()
        check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), expected[i],
              f"back-to-back item {i}: first={a} second={stream[i]}")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_aabb_reset_mid_operation(dut):
    """Reset asserted while the inputs overlap forces o_collide low and holds it."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)

    a, b = (0, 0, 10, 10), (5, 5, 15, 15)
    got = await drive_pair(dut, layout, cfg, a, b)
    check(dut, "o_collide", got, 1, "overlapping pair before reset")

    # reset must win over i_valid
    await apply_pair(dut, layout, cfg, a, b)
    await FallingEdge(dut.clk)
    dut.rst.value = 1
    for i in range(3):
        await RisingEdge(dut.clk)
        await settle()
        check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 0,
              f"reset held with overlapping inputs and i_valid=1, clock {i}")

    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await RisingEdge(dut.clk)
    await settle()
    check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 1,
          "first clock after reset release with overlapping inputs and i_valid=1 "
          "still applied")


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_aabb_random_vs_model(dut):
    """Random rect pairs, one per clock, compared with the Python AABB model."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)
    m = cfg.coord_max

    def rand_rect():
        # biased small so overlaps actually happen, plus occasional extremes
        if random.random() < 0.1:
            lo_x, lo_y = random.choice([0, m]), random.choice([0, m])
            return (lo_x, lo_y, lo_x, lo_y)
        x = random.randint(0, 200)
        y = random.randint(0, 200)
        return (x, y, min(x + random.randint(0, 60), m), min(y + random.randint(0, 60), m))

    hits = 0
    for i in range(RAND_ITERS):
        a, b = rand_rect(), rand_rect()
        await apply_pair(dut, layout, cfg, a, b)
        await RisingEdge(dut.clk)   # this edge registers the comparison
        await settle()
        exp = model_aabb(a, b)
        hits += exp
        check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), exp,
              f"iteration {i}: first={a} second={b}, seed={SEED}")

    dut._log.info("aabb random: %d/%d overlapping pairs", hits, RAND_ITERS)


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_aabb_valid_gates_capture(dut):
    """With i_valid low the result is held, whatever the rect inputs do."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)

    hit_a, hit_b = (0, 0, 10, 10), (5, 5, 15, 15)
    miss_b = (100, 100, 110, 110)

    got = await drive_pair(dut, layout, cfg, hit_a, hit_b)
    check(dut, "o_collide", got, 1, "overlapping pair captured with i_valid=1")

    # now present a clearly non-overlapping pair with the enable low
    await apply_pair(dut, layout, cfg, hit_a, miss_b, valid=0)
    for i in range(5):
        await RisingEdge(dut.clk)
        await settle()
        check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 1,
              f"i_valid=0 for {i + 1} clocks with non-overlapping inputs "
              f"first={hit_a} second={miss_b} -- the held result must survive")

    # a single enabled clock updates it
    got = await drive_pair(dut, layout, cfg, hit_a, miss_b)
    check(dut, "o_collide", got, 0,
          f"one clock with i_valid=1, first={hit_a} second={miss_b}")

    # and the 0 is likewise held once the enable drops
    await apply_pair(dut, layout, cfg, hit_a, hit_b, valid=0)
    for i in range(5):
        await RisingEdge(dut.clk)
        await settle()
        check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 0,
              f"i_valid=0 for {i + 1} clocks with overlapping inputs "
              f"first={hit_a} second={hit_b} -- the held result must survive")


@cocotb.test(timeout_time=400, timeout_unit="us")
async def test_aabb_stalled_random_stream(dut):
    """Randomly stalled stream: o_collide tracks only the enabled clocks."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)

    def rand_rect():
        x, y = random.randint(0, 120), random.randint(0, 120)
        return (x, y, x + random.randint(0, 50), y + random.randint(0, 50))

    expected = 0          # reset value
    last_valid = None
    enabled = 0

    for i in range(RAND_ITERS):
        a, b = rand_rect(), rand_rect()
        valid = int(random.random() < 0.5)
        await apply_pair(dut, layout, cfg, a, b, valid=valid)
        if valid:
            expected = model_aabb(a, b)
            last_valid = (a, b)
            enabled += 1
        await RisingEdge(dut.clk)
        await settle()
        check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), expected,
              f"iteration {i}: i_valid={valid}, first={a} second={b}; "
              f"last enabled pair {last_valid}, seed={SEED}")

    dut._log.info("aabb stalled stream: %d/%d clocks enabled", enabled, RAND_ITERS)


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_aabb_single_cycle_valid_pulse(dut):
    """A one-clock i_valid pulse captures exactly one result, no more."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)

    a, b = (0, 0, 10, 10), (5, 5, 15, 15)

    await apply_pair(dut, layout, cfg, a, b, valid=1)
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.i_valid.value = 0
    await settle()
    check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 1,
          f"single i_valid pulse, first={a} second={b}")

    # swap to a miss but leave the enable low: nothing may change
    dut.i_second.value = pack_rect(layout, cfg, 200, 200, 210, 210)
    for i in range(4):
        await RisingEdge(dut.clk)
        await settle()
        check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"), 1,
              f"clock {i} after the pulse, inputs changed to a miss but "
              "i_valid=0")


# --------------------------------------------------------------------------- #
# aabb_test on boxes (bottom-left corner + size)
# --------------------------------------------------------------------------- #

async def drive_box(dut, layout, cfg, x, y, w, h):
    """The rect_t word of a box, packed with the discovered layout."""
    rect = model_box(cfg, x, y, w, h)
    return pack_rect(layout, cfg, *rect), rect


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_boxes_feed_aabb(dut):
    """Boxes given by corner + size (saturating at COORD_MAX) are classified like the model."""
    await setup(dut)
    cfg = await get_cfg(dut)
    layout = await discover_layout(dut, cfg)

    for i in range(200):
        ax, ay = random.randint(0, 150), random.randint(0, 150)
        aw, ah = random.randint(0, 40), random.randint(0, 40)
        bx, by = random.randint(0, 150), random.randint(0, 150)
        bw, bh = random.randint(0, 40), random.randint(0, 40)

        first, rect_a = await drive_box(dut, layout, cfg, ax, ay, aw, ah)
        second, rect_b = await drive_box(dut, layout, cfg, bx, by, bw, bh)

        await FallingEdge(dut.clk)
        dut.i_first.value = first
        dut.i_second.value = second
        dut.i_valid.value = 1
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)
        dut.i_valid.value = 0
        await settle()
        check(dut, "o_collide", sig_int(dut.o_collide, "o_collide"),
              model_aabb(rect_a, rect_b),
              f"iteration {i}: A=(x{ax},y{ay},w{aw},h{ah})->{rect_a} "
              f"B=(x{bx},y{by},w{bw},h{bh})->{rect_b}, seed={SEED}")


# --------------------------------------------------------------------------- #
# add_saturation
# --------------------------------------------------------------------------- #

async def drive_add(dut, a, b):
    dut.i_a.value = a
    dut.i_b.value = b
    await settle()
    return sig_int(dut.o_sum, "o_sum")


async def drive_add_trunc(dut, a, b):
    dut.i_a_t.value = a
    dut.i_b_t.value = b
    await settle()
    return sig_int(dut.o_sum_trunc, "o_sum_trunc")


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_add_boundaries(dut):
    """0, 1, MAX-1, MAX, MAX+1 and the all-ones input pair all clamp correctly."""
    await setup(dut)
    cfg = await get_cfg(dut)
    mx, mask = cfg.add_max, cfg.add_mask

    pairs = [(0, 0), (0, 1), (1, 0), (1, 1),
             (mx & mask, 0), ((mx - 1) & mask, 0), ((mx - 1) & mask, 1),
             ((mx & mask), 1), (mask, 0), (0, mask), (mask, mask),
             (mask, 1), (mask // 2, mask // 2 + 1)]
    for a, b in pairs:
        got = await drive_add(dut, a, b)
        exp = model_add_sat(a, b, cfg.add_w, cfg.add_min, cfg.add_max)
        check(dut, "o_sum", got, exp,
              f"i_a={a} i_b={b} (WIDTH={cfg.add_w} MIN={cfg.add_min} MAX={cfg.add_max})")


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_add_saturates_and_never_wraps(dut):
    """No input pair ever produces a result above MAX_VALUE (no silent wrap)."""
    await setup(dut)
    cfg = await get_cfg(dut)
    ceiling = min(cfg.add_max, cfg.add_mask)

    for a, b in [(cfg.add_mask, cfg.add_mask), (cfg.add_mask, 1),
                 (cfg.add_mask - 1, 2), (ceiling, ceiling)]:
        got = await drive_add(dut, a, b)
        assert got <= ceiling, (
            f"o_sum wrapped: got {got}, expected at most {ceiling} for "
            f"i_a={a} i_b={b} (WIDTH={cfg.add_w} MAX={cfg.add_max})"
        )


@cocotb.test(timeout_time=6000, timeout_unit="us")
async def test_add_exhaustive_or_random_vs_model(dut):
    """Full input sweep (<= 2^16 combinations) or random sampling, versus model."""
    await setup(dut)
    cfg = await get_cfg(dut)
    space = 1 << (2 * cfg.add_w)

    if space <= EXHAUSTIVE_LIMIT:
        dut._log.info("add_saturation: exhaustive sweep of %d combinations", space)
        stimulus = ((a, b) for a in range(cfg.add_mask + 1) for b in range(cfg.add_mask + 1))
    else:
        dut._log.info("add_saturation: %d random samples plus corners", RAND_ITERS)
        corners = [(0, 0), (0, cfg.add_mask), (cfg.add_mask, 0), (cfg.add_mask, cfg.add_mask)]
        stimulus = corners + [
            (random.randint(0, cfg.add_mask), random.randint(0, cfg.add_mask))
            for _ in range(RAND_ITERS)
        ]

    for a, b in stimulus:
        got = await drive_add(dut, a, b)
        exp = model_add_sat(a, b, cfg.add_w, cfg.add_min, cfg.add_max)
        check(dut, "o_sum", got, exp, f"i_a={a} i_b={b}")


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_add_min_value_clamp(dut):
    """With MIN_VALUE=10 a sum below 10 is lifted to 10 (u_add_trunc instance)."""
    await setup(dut)
    await get_cfg(dut)

    for a, b in [(0, 0), (0, 1), (3, 4), (5, 4), (5, 5), (6, 5)]:
        got = await drive_add_trunc(dut, a, b)
        exp = model_add_sat(a, b, 8, 10, 300)
        check(dut, "o_sum_trunc", got, exp,
              f"i_a_t={a} i_b_t={b} (WIDTH=8 MIN=10 MAX=300)")


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_add_max_value_wider_than_width(dut):
    """A MAX_VALUE wider than WIDTH clamps to the largest representable value."""
    await setup(dut)
    await get_cfg(dut)

    got = await drive_add_trunc(dut, 255, 255)
    assert got == 255, (
        f"o_sum_trunc={got} for i_a_t=255 i_b_t=255 with WIDTH=8, MAX_VALUE=300: "
        "the sum (510) exceeds MAX_VALUE=300, which itself exceeds the 8-bit "
        "range, so the clamp must land on the largest representable value "
        f"[seed={SEED}]"
    )


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_add_is_purely_combinational(dut):
    """o_sum follows i_a/i_b with no clock edge and no state between updates."""
    await setup(dut)
    cfg = await get_cfg(dut)

    seq = [(0, 0), (cfg.add_mask, cfg.add_mask), (0, 0), (1, 2), (0, 0)]
    for a, b in seq:
        dut.i_a.value = a
        dut.i_b.value = b
        await settle()   # deliberately no clock edge
        exp = model_add_sat(a, b, cfg.add_w, cfg.add_min, cfg.add_max)
        check(dut, "o_sum", sig_int(dut.o_sum, "o_sum"), exp,
              f"i_a={a} i_b={b} applied without any clock edge")


# --------------------------------------------------------------------------- #
# lcg_rand
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_lcg_reset(dut):
    """Reset returns the generator state to INIT from anywhere in the sequence."""
    await setup(dut)
    cfg = await get_cfg(dut)
    check(dut, "o_lcg_seed", sig_int(dut.o_lcg_seed, "o_lcg_seed"), cfg.lcg_init,
          "after initial reset")

    await FallingEdge(dut.clk)
    dut.next.value = 1
    await ClockCycles(dut.clk, 7)
    await settle()
    assert sig_int(dut.o_lcg_seed, "o_lcg_seed") != cfg.lcg_init, (
        f"o_lcg_seed still {cfg.lcg_init} after 7 clocks with next=1 -- the "
        "generator is not advancing at all"
    )

    await FallingEdge(dut.clk)
    dut.rst.value = 1
    await RisingEdge(dut.clk)
    await settle()
    check(dut, "o_lcg_seed", sig_int(dut.o_lcg_seed, "o_lcg_seed"), cfg.lcg_init,
          "one clock after re-asserting reset mid-sequence")


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_lcg_value_output_is_driven(dut):
    """The `value` output exposes the current generator state."""
    await setup(dut)
    cfg = await get_cfg(dut)

    await FallingEdge(dut.clk)
    dut.next.value = 1
    await ClockCycles(dut.clk, 3)
    await settle()

    seed = sig_int(dut.o_lcg_seed, "o_lcg_seed")
    try:
        value = int(dut.o_lcg_value.value)
    except ValueError:
        raise AssertionError(
            f"lcg_rand.value is X/Z (raw {dut.o_lcg_value.value!r}) after 3 clocks "
            f"with next=1, while the internal seed is {seed}: the module declares "
            "`output [31:0] value` but never assigns it -- `assign value = seed;` "
            f"is missing [seed={SEED}]"
        ) from None
    check(dut, "o_lcg_value", value, seed,
          "value must expose the current generator state after 3 clocks with next=1")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_lcg_next_gates_the_sequence(dut):
    """With next=0 the generator state holds; only next=1 advances it."""
    await setup(dut)
    await get_cfg(dut)

    dut.next.value = 0
    await FallingEdge(dut.clk)
    before = sig_int(dut.o_lcg_seed, "o_lcg_seed")
    await ClockCycles(dut.clk, 5)
    await settle()
    after = sig_int(dut.o_lcg_seed, "o_lcg_seed")
    check(dut, "o_lcg_seed", after, before,
          "5 clocks with next=0 -- the state must not advance while the enable "
          "is low")


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_lcg_sequence_vs_model(dut):
    """The state follows next = state*MULT + INCR mod 2^32 on every clock."""
    await setup(dut)
    cfg = await get_cfg(dut)

    await FallingEdge(dut.clk)
    dut.next.value = 1
    await settle()
    state = sig_int(dut.o_lcg_seed, "o_lcg_seed")
    check(dut, "o_lcg_seed", state, cfg.lcg_init, "start of sequence")

    for i in range(RAND_ITERS):
        state = model_lcg_next(state, cfg)
        await RisingEdge(dut.clk)
        await settle()
        check(dut, "o_lcg_seed", sig_int(dut.o_lcg_seed, "o_lcg_seed"), state,
              f"step {i} of the LCG recurrence (MULT={cfg.lcg_mult} "
              f"INCR={cfg.lcg_incr} INIT={cfg.lcg_init})")


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_lcg_no_short_cycle_or_stuck_state(dut):
    """The generator never repeats a value within 1000 steps and never sticks."""
    await setup(dut)
    await get_cfg(dut)

    await FallingEdge(dut.clk)
    dut.next.value = 1

    seen = set()
    prev = None
    for i in range(1000):
        await RisingEdge(dut.clk)
        await settle()
        state = sig_int(dut.o_lcg_seed, "o_lcg_seed")
        assert state != prev, (
            f"generator stuck at {state} at step {i}"
        )
        assert state not in seen, (
            f"generator repeated state {state} at step {i} -- period shorter "
            "than 1000, the multiplier/increment do not satisfy the "
            "Hull-Dobell conditions"
        )
        seen.add(state)
        prev = state


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_lcg_reset_mid_operation_restarts_sequence(dut):
    """Re-running from reset reproduces the same sequence bit for bit."""
    await setup(dut)
    cfg = await get_cfg(dut)

    async def capture(n):
        out = []
        await FallingEdge(dut.clk)
        dut.next.value = 1
        for _ in range(n):
            await RisingEdge(dut.clk)
            await settle()
            out.append(sig_int(dut.o_lcg_seed, "o_lcg_seed"))
        return out

    first = await capture(10)

    await FallingEdge(dut.clk)
    dut.rst.value = 1
    dut.next.value = 0
    await ClockCycles(dut.clk, 3)
    await settle()
    check(dut, "o_lcg_seed", sig_int(dut.o_lcg_seed, "o_lcg_seed"), cfg.lcg_init,
          "mid-sequence reset held for 3 clocks")
    await FallingEdge(dut.clk)
    dut.rst.value = 0

    second = await capture(10)
    check(dut, "lcg sequence after reset", second, first,
          "the 10 states following reset must match the 10 states following the "
          f"first reset (INIT={cfg.lcg_init})")


# --------------------------------------------------------------------------- #
# delayer: i_valid / i_data come out CLOCKS clocks later (CLOCKS = 0 is wires)
# --------------------------------------------------------------------------- #

# instance name -> CLOCKS (the "3r" one also has RESET_DATA = 0xA5)
DELAYS = {"0": 0, "1": 1, "2": 2, "5": 5, "3r": 3}


def dl_out(dut, name):
    """(valid, data) at the output of the delayer instance `name`."""
    return (sig_int(getattr(dut, f"dl_v{name}"), f"dl_v{name}"),
            sig_int(getattr(dut, f"dl_d{name}"), f"dl_d{name}"))


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_delayer_reset_values(dut):
    """Held in reset, every delayer shows valid 0 and data 0 (RESET_DATA, 0xA5, for the one that has it),
    whatever is at its input."""
    await setup(dut)
    await FallingEdge(dut.clk)
    dut.rst.value = 1
    dut.dl_valid.value = 1
    dut.dl_data.value = 0x77
    await ClockCycles(dut.clk, 8)
    await FallingEdge(dut.clk)
    for name, k in DELAYS.items():
        if k == 0:
            continue                                    # wires
        exp = (0, 0xA5 if name == "3r" else 0)
        check(dut, f"delayer {k}", dl_out(dut, name), exp, "in reset with input (1, 0x77)")
    dut.rst.value = 0


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_delayer_single_sample(dut):
    """One valid sample, sent once, shows up at every output exactly CLOCKS clocks later and nowhere else."""
    await setup(dut)
    seen = {name: [] for name in DELAYS}
    for t in range(20):
        dut.dl_valid.value = 1 if t == 3 else 0
        dut.dl_data.value = 0x3C if t == 3 else 0
        await FallingEdge(dut.clk)
        for name in DELAYS:
            if dl_out(dut, name)[0]:
                seen[name].append(t)
    # an input is set right after a falling edge and read at a later one: CLOCKS clocks later is CLOCKS - 1
    # iterations on (a wire is read in the iteration of the input itself)
    for name, k in DELAYS.items():
        check(dut, f"delayer {k}: clocks with valid", seen[name], [3 + max(k - 1, 0)], "one sample at iteration 3")


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_delayer_back_to_back_stream(dut):
    """800 random (valid, data) samples, one per clock: every output is the input CLOCKS clocks ago."""
    await setup(dut)
    rnd = random.Random(SEED)
    sent = []
    for t in range(808):
        v, d = (rnd.randint(0, 1), rnd.randint(0, 255)) if t < 800 else (0, 0)
        dut.dl_valid.value = v
        dut.dl_data.value = d
        sent.append((v, d))
        await FallingEdge(dut.clk)
        for name, k in DELAYS.items():
            if k == 0 or t - (k - 1) < 0:
                continue                                # a wire: checked in test_delayer_zero_delay_is_wires
            check(dut, f"delayer {k}", dl_out(dut, name), sent[t - (k - 1)],
                  f"clock {t}, the input of iteration {t - (k - 1)}, seed {SEED}")


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_delayer_zero_delay_is_wires(dut):
    """CLOCKS = 0 passes the input straight through, without a clock."""
    await setup(dut)
    for v, d in ((1, 0x12), (0, 0xFE), (1, 0x01)):
        dut.dl_valid.value = v
        dut.dl_data.value = d
        await settle()
        check(dut, "delayer 0", dl_out(dut, "0"), (v, d), "no clock in between")


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_delayer_reset_in_the_middle(dut):
    """A reset clears the samples in flight: nothing that was sent before it comes out after it."""
    await setup(dut)
    dut.dl_valid.value = 1
    dut.dl_data.value = 0x55
    await ClockCycles(dut.clk, 10)
    await FallingEdge(dut.clk)
    dut.rst.value = 1
    dut.dl_valid.value = 0
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    for t in range(8):
        await FallingEdge(dut.clk)
        for name, k in DELAYS.items():
            if k:
                check(dut, f"delayer {k} valid", dl_out(dut, name)[0], 0,
                      f"{t + 1} clocks after the reset: a sample from before it came out")


# --------------------------------------------------------------------------- #
# num2dec: the output is the decimal digits of the input (modulo 10**digits), WIDTH + 2 clocks later
# --------------------------------------------------------------------------- #

# instance -> (WIDTH, DEC_COUNT), as in dut.sv
N2D = {"a": (16, 5), "b": (8, 3), "c": (8, 2), "d": (1, 1)}


def n2d_num(dut, name):
    return getattr(dut, f"n2d_{name}_num")


def n2d_dec(dut, name) -> list:
    """The digits at the output of instance `name`, the least significant one first."""
    raw = sig_int(getattr(dut, f"n2d_{name}_dec"), f"n2d_{name}_dec")
    return [(raw >> (4 * i)) & 0xF for i in range(N2D[name][1])]


def n2d_model(name, value) -> list:
    """The expected digits: decimal digits of the value, the higher ones dropped, least significant first."""
    count = N2D[name][1]
    return [(value // 10 ** i) % 10 for i in range(count)]


def n2d_latency(name) -> int:
    """Falling edges, after the one at which the input was set, at which the new digits appear."""
    return N2D[name][0] + 2


async def n2d_convert(dut, name, value, old_value):
    """Set a new number and check that the output holds the digits of `old_value` for the whole conversion
    and shows the digits of `value` exactly WIDTH + 2 clocks later. Starts and ends at a falling edge."""
    n2d_num(dut, name).value = value
    for t in range(1, n2d_latency(name)):
        await FallingEdge(dut.clk)
        check(dut, f"num2dec {name}", n2d_dec(dut, name), n2d_model(name, old_value),
              f"{t} clocks after the input was set to {value}: the output must hold the old number {old_value} until the end")
    await FallingEdge(dut.clk)
    check(dut, f"num2dec {name}", n2d_dec(dut, name), n2d_model(name, value),
          f"{n2d_latency(name)} clocks after the input was set to {value}")


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_num2dec_reset_value(dut):
    """After reset every output is 0, whatever the input was before."""
    await setup(dut)
    for name in N2D:
        check(dut, f"num2dec {name}", n2d_dec(dut, name), [0] * N2D[name][1], "after reset")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_num2dec_known_numbers(dut):
    """Hand picked numbers: digit carries, zeros inside, the biggest numbers."""
    await setup(dut)
    old = 0
    for value in (1, 9, 10, 99, 100, 101, 199, 5, 50, 0, 255, 128, 64, 4, 6, 123):
        await n2d_convert(dut, "b", value, old)
        old = value
    old = 0
    for value in (65535, 0, 10000, 9999, 12345, 32768, 40000, 1, 65530):
        await n2d_convert(dut, "a", value, old)
        old = value


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_num2dec_exhaustive_8_bit(dut):
    """All 256 numbers of the 8 bit instance, in the order 0 .. 255 (every one is a change)."""
    await setup(dut)
    old = 0
    for value in range(1, 256):
        await n2d_convert(dut, "b", value, old)
        old = value


@cocotb.test(timeout_time=20000, timeout_unit="us")
async def test_num2dec_random_16_bit(dut):
    """Random 16 bit numbers, and random numbers with few digits (many zeros)."""
    await setup(dut)
    rnd = random.Random(SEED)
    old = 0
    for i in range(RAND_ITERS // 4):
        value = rnd.randint(0, 65535) if i % 2 else rnd.randint(0, 10 ** rnd.randint(1, 4))
        if value == old:
            continue
        await n2d_convert(dut, "a", value, old)
        old = value


@cocotb.test(timeout_time=2000, timeout_unit="us")
async def test_num2dec_truncates_to_the_digits(dut):
    """A number of more digits than DEC_COUNT is shown modulo 10**DEC_COUNT (2 digits here)."""
    await setup(dut)
    old = 0
    for value in (99, 100, 101, 199, 200, 255, 123, 7, 250):
        await n2d_convert(dut, "c", value, old)
        old = value


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_num2dec_one_bit(dut):
    """WIDTH = 1: the smallest instance, 0 -> 1 -> 0 -> 1."""
    await setup(dut)
    old = 0
    for value in (1, 0, 1, 0):
        await n2d_convert(dut, "d", value, old)
        old = value


@cocotb.test(timeout_time=100, timeout_unit="us")
async def test_num2dec_same_number_is_not_converted(dut):
    """The same input for many clocks gives a stable output."""
    await setup(dut)
    await n2d_convert(dut, "b", 187, 0)
    for _ in range(40):
        await FallingEdge(dut.clk)
        check(dut, "num2dec b", n2d_dec(dut, "b"), n2d_model("b", 187), "the input did not change")


@cocotb.test(timeout_time=400, timeout_unit="us")
async def test_num2dec_input_changes_during_conversion(dut):
    """A change in the middle of a conversion: the running one finishes (no mixed digits ever appear), then the
    new number is converted. Every output seen is one of 0, the first and the last number."""
    await setup(dut)
    first, last = 237, 58
    allowed = [n2d_model("b", v) for v in (0, first, last)]
    for delay in range(0, n2d_latency("b") + 2):
        n2d_num(dut, "b").value = first
        for _ in range(delay):
            await FallingEdge(dut.clk)
        n2d_num(dut, "b").value = last
        for _ in range(3 * n2d_latency("b")):
            await FallingEdge(dut.clk)
            assert n2d_dec(dut, "b") in allowed, (
                f"num2dec b shows {n2d_dec(dut, 'b')}, not one of the numbers 0, {first}, {last} "
                f"(changed after {delay} clocks) [seed={SEED}]")
        check(dut, "num2dec b", n2d_dec(dut, "b"), n2d_model("b", last), f"the end result, changed after {delay} clocks")
        # back to 0 for the next round
        n2d_num(dut, "b").value = 0
        for _ in range(2 * n2d_latency("b") + 2):
            await FallingEdge(dut.clk)
        check(dut, "num2dec b", n2d_dec(dut, "b"), [0, 0, 0], "back to 0")


@cocotb.test(timeout_time=200, timeout_unit="us")
async def test_num2dec_reset_in_the_middle(dut):
    """A reset in the middle of a conversion clears the output, and the number that is still at the input is
    converted again after the reset."""
    await setup(dut)
    n2d_num(dut, "b").value = 99
    for _ in range(4):
        await FallingEdge(dut.clk)
    dut.rst.value = 1
    for _ in range(3):
        await FallingEdge(dut.clk)
        check(dut, "num2dec b", n2d_dec(dut, "b"), [0, 0, 0], "in reset")
    dut.rst.value = 0
    for _ in range(n2d_latency("b") + 1):
        await FallingEdge(dut.clk)
    check(dut, "num2dec b", n2d_dec(dut, "b"), n2d_model("b", 99), "the number is converted again after the reset")

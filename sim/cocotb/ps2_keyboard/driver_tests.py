"""Driver part of the PS/2 test (imported by testbench.py): ps2_keyboard_driver (with sync_debouncer): frame decoding, error frames, resync after a
lost clock edge, the glitch filter, and timing that is derived from the clock frequency.

A small PS/2 device model drives ps2_clk / ps2_data: idle high, data changes while the clock is
high, the receiver samples on the falling edge, 11 bit frames
    start (0) | D0..D7 (LSB first) | odd parity | stop (1)
with a clock period of 60 .. 100 us (10 .. 16.7 kHz).

Assumed DUT (dut.sv): clk / rst, ps2_clk / ps2_data in, trcn_done / valid / id / data out, probes
dbg_bit_counter, dbg_debounce_ticks, dbg_timeout_ticks. CLOCK_FREQ, DEBOUNCE_US and TIMEOUT_US are the
parameters of the DUT; the testbench reads CLOCK_FREQ from the environment (test.json sets it).
"""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge, Timer
from cocotb.utils import get_sim_time

SEED = int(os.environ.get("SEED", 0))
CLOCK_FREQ = int(os.environ.get("CLOCK_FREQ", 10_000_000))
CLK_PERIOD_NS = 1e9 / CLOCK_FREQ
DEBOUNCE_US = 2
TIMEOUT_US = 200
ID_WIDTH = 2

PS2_PERIOD_US = 70            # a typical keyboard: 14.3 kHz
MIN_GAP_US = 50               # the clock stays high at least this long between frames


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def ticks(us: int) -> int:
    return (CLOCK_FREQ * us + 999_999) // 1_000_000


def parity_bit(byte: int) -> int:
    """Odd parity: the number of ones in data + parity is odd."""
    return 1 - (bin(byte).count("1") & 1)


def check(name: str, got, exp, ctx: str = ""):
    assert got == exp, f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: got {got}, expected {exp}"


def val(sig, name: str) -> int:
    try:
        return int(sig.value)
    except ValueError as exc:
        raise AssertionError(f"{name} is not a valid value: {sig.value}") from exc


async def setup(dut):
    """Start the clock, reset, leave both PS/2 lines idle (high)."""
    random.seed(SEED)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, unit="ns", impl="gpi").start())
    dut.rst.value = 1
    dut.ps2_clk.value = 1
    dut.ps2_data.value = 1
    dut.scan_code.value = 1                        # (only the key parser looks at it)
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)


async def reset(dut, cycles: int = 3):
    await FallingEdge(dut.clk)
    dut.rst.value = 1
    await ClockCycles(dut.clk, cycles)
    await FallingEdge(dut.clk)
    dut.rst.value = 0


def frame_bits(byte: int, *, parity_ok: bool = True, start: int = 0, stop: int = 1):
    parity = parity_bit(byte) ^ (0 if parity_ok else 1)
    return [start] + [(byte >> i) & 1 for i in range(8)] + [parity, stop]


async def send_frame(dut, byte: int, *, period_us: float = PS2_PERIOD_US, parity_ok: bool = True,
                     start: int = 0, stop: int = 1, drop_edge: int = None, glitches: bool = False,
                     bits=None):
    """One frame from the device. `drop_edge` = index of a bit whose clock pulse is missing,
    `glitches` adds 0.5 us glitches (shorter than the filter): a low pulse on the clock while it is
    high, and an inverted data pulse around every falling edge."""
    seq = bits if bits is not None else frame_bits(byte, parity_ok=parity_ok, start=start, stop=stop)
    q = period_us / 4
    g = 0.5
    for i, b in enumerate(seq):
        dut.ps2_data.value = b                     # changes while the clock is high
        if glitches:
            await us(q / 2)
            dut.ps2_clk.value = 0                  # glitch: not a real clock edge
            await us(g)
            dut.ps2_clk.value = 1
            await us(q - 0.25 - q / 2 - g)
            dut.ps2_data.value = 1 - b             # data glitch around the sampling edge
            await us(0.25)
        else:
            await us(q)
        if i != drop_edge:
            dut.ps2_clk.value = 0
        if glitches:
            await us(0.25)
            dut.ps2_data.value = b
            await us(2 * q - 0.25)
        else:
            await us(2 * q)
        dut.ps2_clk.value = 1
        await us(q)
    dut.ps2_data.value = 1


class Monitor:
    """Records every pulse of trcn_done: the data at that moment and the pulse width."""

    def __init__(self, dut):
        self.dut = dut
        self.events = []
        self._task = cocotb.start_soon(self._run())

    async def _run(self):
        d = self.dut
        while True:
            await RisingEdge(d.trcn_done)
            t0 = get_sim_time("ns")
            await ReadOnly()
            ev = {"valid": val(d.valid, "valid"), "data": val(d.data, "data"), "id": val(d.id, "id"),
                  "t": t0}
            await FallingEdge(d.trcn_done)
            ev["width_ns"] = get_sim_time("ns") - t0
            self.events.append(ev)

    def stop(self):
        self._task.cancel()


async def us(t: float):
    """Wait t microseconds (any float: rounded to whole nanoseconds)."""
    await Timer(round(t * 1000), unit="ns")


async def idle(t: float):
    await us(t)


async def after_read():
    """Leave the ReadOnly phase so that values can be driven again."""
    await Timer(1, unit="ns")


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

@cocotb.test()
async def test_driver_timing_from_clock_frequency(dut):
    """The glitch-filter and timeout lengths are the parameter times, in clocks of CLOCK_FREQ, rounded up."""
    await setup(dut)
    await ReadOnly()
    check("debounce ticks", val(dut.dbg_debounce_ticks, "dbg_debounce_ticks"), ticks(DEBOUNCE_US),
          f"CLOCK_FREQ={CLOCK_FREQ}, DEBOUNCE_US={DEBOUNCE_US}")
    check("timeout ticks", val(dut.dbg_timeout_ticks, "dbg_timeout_ticks"), ticks(TIMEOUT_US),
          f"CLOCK_FREQ={CLOCK_FREQ}, TIMEOUT_US={TIMEOUT_US}")


@cocotb.test()
async def test_driver_reset(dut):
    """After reset nothing is valid, no frame is done, the id and data are 0."""
    await setup(dut)
    await ReadOnly()
    for name in ("trcn_done", "valid", "id", "data", "dbg_bit_counter"):
        check(name, val(getattr(dut, name), name), 0, "after reset")


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_driver_frames_decode(dut):
    """Typical and corner bytes decode to the byte, id +1, done / valid exactly one clock wide."""
    await setup(dut)
    mon = Monitor(dut)
    sent = [0x1C, 0xF0, 0xE0, 0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x29]
    for i, b in enumerate(sent):
        await send_frame(dut, b)
        await idle(MIN_GAP_US)
        ctx = f"frame {i} = {b:#04x}"
        assert len(mon.events) == i + 1, f"{ctx}: {len(mon.events)} done pulses after {i + 1} frames"
        ev = mon.events[-1]
        check("valid", ev["valid"], 1, ctx)
        check("data", ev["data"], b, ctx)
        check("id", ev["id"], (i + 1) % (1 << ID_WIDTH), ctx)
        check("pulse width [ns]", round(ev["width_ns"]), round(CLK_PERIOD_NS), ctx)
    await ReadOnly()
    check("bit counter after the last frame", val(dut.dbg_bit_counter, "dbg_bit_counter"), 0)
    mon.stop()


@cocotb.test(timeout_time=400, timeout_unit="ms")
async def test_driver_every_byte(dut):
    """All 256 byte values are received correctly, one done pulse each, id counting (and wrapping)."""
    await setup(dut)
    mon = Monitor(dut)
    for b in range(256):
        await send_frame(dut, b, period_us=60)
        await idle(MIN_GAP_US)
    assert len(mon.events) == 256, f"{len(mon.events)} done pulses for 256 frames"
    for b, ev in enumerate(mon.events):
        ctx = f"byte {b:#04x}"
        check("valid", ev["valid"], 1, ctx)
        check("data", ev["data"], b, ctx)
        check("id", ev["id"], (b + 1) % (1 << ID_WIDTH), ctx)
    mon.stop()


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_driver_bad_frames_dropped(dut):
    """A wrong parity, a start bit of 1 or a stop bit of 0 finishes the frame (done) but is not
    valid: data and id do not change. The next good frame is received correctly."""
    await setup(dut)
    mon = Monitor(dut)
    await send_frame(dut, 0x3A)
    await idle(MIN_GAP_US)
    good_id = mon.events[-1]["id"]
    bad = [("parity", dict(parity_ok=False)), ("start bit", dict(start=1)), ("stop bit", dict(stop=0))]
    for k, (name, kw) in enumerate(bad):
        await send_frame(dut, 0x5C, **kw)
        await idle(MIN_GAP_US)
        ev = mon.events[-1]
        assert len(mon.events) == 2 + k, f"{name}: {len(mon.events)} done pulses, the frame did not complete"
        check("valid", ev["valid"], 0, f"bad {name}")
        check("data kept", ev["data"], 0x3A, f"bad {name}")
        check("id kept", ev["id"], good_id, f"bad {name}")
    await send_frame(dut, 0x66)
    await idle(MIN_GAP_US)
    ev = mon.events[-1]
    check("valid after errors", ev["valid"], 1)
    check("data after errors", ev["data"], 0x66)
    check("id after errors", ev["id"], (good_id + 1) % (1 << ID_WIDTH))
    mon.stop()


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_driver_back_to_back_frames(dut):
    """Frames separated by the shortest allowed gap (clock high for 50 us) are all received."""
    await setup(dut)
    mon = Monitor(dut)
    data = [random.randrange(256) for _ in range(12)]
    for b in data:
        await send_frame(dut, b, period_us=60)
        await idle(MIN_GAP_US)
    check("bytes", [e["data"] for e in mon.events], data, f"seed {SEED}")
    check("valid", [e["valid"] for e in mon.events], [1] * len(data))
    mon.stop()


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_driver_resync_after_lost_clock_edge(dut):
    """A frame with a missing clock pulse never completes; after TIMEOUT_US without a clock edge
    the bit counter is cleared and the next frame is received correctly."""
    await setup(dut)
    mon = Monitor(dut)
    await send_frame(dut, 0x21, drop_edge=4)
    await idle(MIN_GAP_US)
    await ReadOnly()
    assert len(mon.events) == 0, "a frame with 10 clock edges was reported as complete"
    count = val(dut.dbg_bit_counter, "dbg_bit_counter")
    assert count == 10, f"bit counter {count} after the 10 edges of a damaged frame, expected 10"
    await after_read()
    await idle(TIMEOUT_US + 50)
    await ReadOnly()
    check("bit counter after the timeout", val(dut.dbg_bit_counter, "dbg_bit_counter"), 0)
    await after_read()
    await send_frame(dut, 0x4B)
    await idle(MIN_GAP_US)
    assert len(mon.events) == 1, f"{len(mon.events)} done pulses after the resync frame"
    check("data", mon.events[0]["data"], 0x4B, "frame after the resync")
    check("valid", mon.events[0]["valid"], 1, "frame after the resync")
    mon.stop()


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_driver_extra_clock_edge_resync(dut):
    """Twelve clock edges in a frame make it end one bit early and leave a stray bit; after the
    timeout the receiver is back in step."""
    await setup(dut)
    mon = Monitor(dut)
    bits = frame_bits(0x13) + [1]                  # one clock pulse too many
    await send_frame(dut, 0, bits=bits)
    await idle(TIMEOUT_US + 50)
    await ReadOnly()
    check("bit counter after the timeout", val(dut.dbg_bit_counter, "dbg_bit_counter"), 0)
    n = len(mon.events)
    await after_read()
    await send_frame(dut, 0x7E)
    await idle(MIN_GAP_US)
    assert len(mon.events) == n + 1, "no frame received after the resync"
    check("data", mon.events[-1]["data"], 0x7E, "frame after the resync")
    check("valid", mon.events[-1]["valid"], 1, "frame after the resync")
    mon.stop()


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_driver_glitch_filter(dut):
    """0.5 us glitches on the clock (while high) and on the data (around the falling edge) are
    filtered: the frames decode correctly and no extra clock edges are counted."""
    await setup(dut)
    mon = Monitor(dut)
    for b in (0xA5, 0x0F, 0xC3):
        await send_frame(dut, b, glitches=True)
        await idle(MIN_GAP_US)
    check("bytes", [e["data"] for e in mon.events], [0xA5, 0x0F, 0xC3], "frames with glitches")
    check("valid", [e["valid"] for e in mon.events], [1, 1, 1], "frames with glitches")
    # glitches on the idle clock do nothing at all
    for _ in range(20):
        dut.ps2_clk.value = 0
        await us(0.5)
        dut.ps2_clk.value = 1
        await us(7)
    await ReadOnly()
    check("bit counter after idle glitches", val(dut.dbg_bit_counter, "dbg_bit_counter"), 0)
    mon.stop()


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_driver_reset_mid_frame(dut):
    """Reset in the middle of a frame clears everything; the rest of that frame is not reported;
    after the timeout the next frame is received."""
    await setup(dut)
    mon = Monitor(dut)
    await send_frame(dut, 0x11)
    await idle(MIN_GAP_US)
    task = cocotb.start_soon(send_frame(dut, 0xEE))
    await us(PS2_PERIOD_US * 5.5)
    await reset(dut)
    await ReadOnly()
    for name in ("valid", "id", "data", "dbg_bit_counter"):
        check(name, val(getattr(dut, name), name), 0, "right after a mid-frame reset")
    await task
    await idle(TIMEOUT_US + 50)
    assert len(mon.events) == 1, f"{len(mon.events)} done pulses: the half frame after the reset was reported"
    await send_frame(dut, 0x3C)
    await idle(MIN_GAP_US)
    check("data", mon.events[-1]["data"], 0x3C, "frame after the mid-frame reset")
    check("valid", mon.events[-1]["valid"], 1, "frame after the mid-frame reset")
    check("id", mon.events[-1]["id"], 1, "first good frame after the reset")
    mon.stop()


@cocotb.test(timeout_time=300, timeout_unit="ms")
async def test_driver_random_traffic(dut):
    """150 random frames (20 % with a parity error, clock periods 60 .. 100 us, gaps 50 .. 300 us)
    against the expected sequence; id counts only the good ones."""
    await setup(dut)
    mon = Monitor(dut)
    exp = []
    good = 0
    for i in range(150):
        b = random.randrange(256)
        ok = random.random() > 0.2
        await send_frame(dut, b, period_us=random.uniform(60, 100), parity_ok=ok)
        await idle(random.uniform(MIN_GAP_US, 300))
        if ok:
            good += 1
        exp.append((int(ok), b if ok else (exp[-1][1] if exp else 0), good % (1 << ID_WIDTH)))
    got = [(e["valid"], e["data"], e["id"]) for e in mon.events]
    assert len(got) == len(exp), f"{len(got)} done pulses for {len(exp)} frames (seed {SEED})"
    for i, (g, e) in enumerate(zip(got, exp)):
        assert g == e, f"frame {i}: got (valid, data, id) = {g}, expected {e} (seed {SEED})"
    mon.stop()

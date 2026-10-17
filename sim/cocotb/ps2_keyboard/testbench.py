"""Tests for the PS/2 chain: the key parser (ps2_keyboard) for both scan code sets, and the byte
receiver under it (ps2_keyboard_driver, tests test_driver_* in driver_tests.py, imported at the end).

Stimulus: a PS/2 device model sends whole key codes taken from the scan code tables of the
reference script (scan_tables.json: every row of both tables, 249 keys x press / release, with
their E0 / E1 / F0 prefixes). The expected buttons come from the key names of the rows:
    JUMP = cursor up | w | space      DUCK = cursor down | s      PAUSE = escape | p
and the state of every key is tracked separately.

Tests: reset, every bound key (checked after every byte of its code), overlapping keys, every
unbound row of each table (nothing may move, including the codes that end in the byte of a bound
key), random rows of the tables for both sets, the codes of the other set (against a Python
reference decoder written from the tables), the `pause` / `print screen` sequences, switching
the scan code set, reset, and a corrupted byte.

Assumed DUT (dut.sv): clk / rst, ps2_clk / ps2_data / scan_code in, key_jump / key_duck / key_pause
out; scan_code = 1 selects scan code 1 (SCAN_CODE_1_LEVEL = 1).
"""

import json
import os
import random
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, Timer

HERE = Path(__file__).parent
SEED = int(os.environ.get("SEED", 0))
CLOCK_FREQ = int(os.environ.get("CLOCK_FREQ", 10_000_000))
CLK_PERIOD_NS = 1e9 / CLOCK_FREQ

PS2_PERIOD_US = 60            # the fastest allowed PS/2 clock (16.7 kHz): keeps the simulation short
GAP_US = 50                   # clock high between frames
SET1, SET2 = 1, 2             # value of the port scan_code selecting it (SCAN_CODE_1_LEVEL = 1)

BINDING = {"space": "jump", "w": "jump", "cursor up": "jump",
           "s": "duck", "cursor down": "duck",
           "escape": "pause", "p": "pause"}

TABLES = {SET1: None, SET2: None}


def load_tables():
    raw = json.loads((HERE / "scan_tables.json").read_text(encoding="utf8"))
    TABLES[SET1], TABLES[SET2] = raw["set1"], raw["set2"]


load_tables()


# --------------------------------------------------------------------------- #
# Expected behaviour
# --------------------------------------------------------------------------- #

class KeyModel:
    """The buttons implied by the names of the table rows that were sent."""

    def __init__(self):
        self.held = {k: False for k in BINDING}

    def row(self, r):
        if r["key"] in BINDING:
            self.held[r["key"]] = bool(r["down"])

    def buttons(self):
        out = {"jump": 0, "duck": 0, "pause": 0}
        for k, on in self.held.items():
            if on:
                out[BINDING[k]] = 1
        return out


class RefParser:
    """A decoder of the byte stream built from the tables' own sequences: a key code is
    (E0)(F0 in set 2)code, the `pause` key (E1 ...) is skipped. It decides what any byte stream
    means for a scan code set, including the codes of the other set."""

    def __init__(self, scan_set: int):
        self.set1 = scan_set == SET1
        self.seq = {}
        for r in TABLES[scan_set]:
            if r["key"] in BINDING:
                self.seq[tuple(r["code"])] = (r["key"], bool(r["down"]))
        self.held = {k: False for k in BINDING}
        self.ext = self.brk = False
        self.skip = 0

    def feed(self, b: int):
        if self.skip:
            self.skip -= 1
            return
        if b == 0xE1:
            self.skip = 5 if self.set1 else 7
            self.ext = self.brk = False
            return
        if b == 0xE0:
            self.ext = True
            return
        if not self.set1 and b == 0xF0:
            self.brk = True
            return
        seq = ((0xE0,) if self.ext else ()) + ((0xF0,) if self.brk else ()) + (b,)
        self.ext = self.brk = False
        hit = self.seq.get(seq)
        if hit:
            self.held[hit[0]] = hit[1]

    def buttons(self):
        out = {"jump": 0, "duck": 0, "pause": 0}
        for k, on in self.held.items():
            if on:
                out[BINDING[k]] = 1
        return out


def rows_of(scan_set: int, *, bound=None):
    """Table rows; bound=True / False keeps only bound / unbound keys."""
    return [r for r in TABLES[scan_set] if bound is None or (r["key"] in BINDING) == bound]


def find(scan_set: int, key: str, down: bool):
    for r in TABLES[scan_set]:
        if r["key"] == key and r["down"] == down:
            return r
    raise KeyError(f"{key} {'down' if down else 'up'} not in table {scan_set}")


# --------------------------------------------------------------------------- #
# PS/2 device model and helpers
# --------------------------------------------------------------------------- #

async def us(t: float):
    await Timer(round(t * 1000), unit="ns")


async def after_read():
    await Timer(1, unit="ns")


async def setup(dut, scan_set: int = SET1):
    random.seed(SEED)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, unit="ns", impl="gpi").start())
    dut.rst.value = 1
    dut.ps2_clk.value = 1
    dut.ps2_data.value = 1
    dut.scan_code.value = 1 if scan_set == SET1 else 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)


async def select_set(dut, scan_set: int):
    await FallingEdge(dut.clk)
    dut.scan_code.value = 1 if scan_set == SET1 else 0
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)


def frame_bits(byte: int, parity_ok: bool = True):
    parity = (1 - (bin(byte).count("1") & 1)) ^ (0 if parity_ok else 1)
    return [0] + [(byte >> i) & 1 for i in range(8)] + [parity, 1]


async def send_byte(dut, byte: int, *, parity_ok: bool = True, period_us: float = PS2_PERIOD_US):
    """One PS/2 frame from the keyboard, then the idle gap."""
    q = period_us / 4
    for b in frame_bits(byte, parity_ok):
        dut.ps2_data.value = b
        await us(q)
        dut.ps2_clk.value = 0
        await us(2 * q)
        dut.ps2_clk.value = 1
        await us(q)
    dut.ps2_data.value = 1
    await us(GAP_US)


def read_buttons(dut):
    out = {}
    for name in ("jump", "duck", "pause"):
        sig = getattr(dut, f"key_{name}")
        try:
            out[name] = int(sig.value)
        except ValueError as exc:
            raise AssertionError(f"key_{name} is not a valid value: {sig.value}") from exc
    return out


async def buttons(dut):
    await ReadOnly()
    out = read_buttons(dut)
    await after_read()
    return out


def fmt(r):
    return f"{r['key']!r} {'down' if r['down'] else 'up'} {' '.join(f'{b:02X}' for b in r['code'])}"


async def send_row(dut, r, model_or_ref=None):
    """All bytes of a table row; the model / reference sees them as they are sent."""
    for b in r["code"]:
        await send_byte(dut, b)
        if hasattr(model_or_ref, "feed"):
            model_or_ref.feed(b)
    if model_or_ref is not None and not hasattr(model_or_ref, "feed"):
        model_or_ref.row(r)


def expect(got: dict, exp: dict, ctx: str):
    assert got == exp, f"buttons {got}, expected {exp} ({ctx}, seed {SEED})"


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

@cocotb.test()
async def test_reset_idle(dut):
    """After reset no button is pressed, in both scan code sets."""
    for s in (SET1, SET2):
        await setup(dut, s)
        expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 0}, f"after reset, set {s}")


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_each_bound_key(dut):
    """Both scan code sets: every bound key sets its button on the last byte of the press code
    (not on a prefix) and clears it on the last byte of the release code."""
    for s in (SET1, SET2):
        await setup(dut, s)
        for key, binding in BINDING.items():
            for down in (True, False):
                r = find(s, key, down)
                for i, b in enumerate(r["code"]):
                    await send_byte(dut, b)
                    last = i == len(r["code"]) - 1
                    # a press shows on its last byte; a release (the key is held before it) on its last
                    exp = {"jump": 0, "duck": 0, "pause": 0}
                    exp[binding] = int((down and last) or (not down and not last))
                    got = await buttons(dut)
                    expect(got, exp, f"set {s}, {fmt(r)}, after byte {i}")


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_overlapping_keys(dut):
    """Two keys of one button: it stays high until both are released; different buttons are independent."""
    for s in (SET1, SET2):
        await setup(dut, s)
        steps = [
            (("w", True), {"jump": 1, "duck": 0, "pause": 0}),
            (("space", True), {"jump": 1, "duck": 0, "pause": 0}),
            (("w", False), {"jump": 1, "duck": 0, "pause": 0}),          # space still held
            (("cursor down", True), {"jump": 1, "duck": 1, "pause": 0}),
            (("s", True), {"jump": 1, "duck": 1, "pause": 0}),
            (("space", False), {"jump": 0, "duck": 1, "pause": 0}),
            (("cursor down", False), {"jump": 0, "duck": 1, "pause": 0}),   # s still held
            (("escape", True), {"jump": 0, "duck": 1, "pause": 1}),
            (("s", False), {"jump": 0, "duck": 0, "pause": 1}),
            (("p", True), {"jump": 0, "duck": 0, "pause": 1}),
            (("escape", False), {"jump": 0, "duck": 0, "pause": 1}),
            (("p", False), {"jump": 0, "duck": 0, "pause": 0}),
            (("cursor up", True), {"jump": 1, "duck": 0, "pause": 0}),
            (("cursor up", False), {"jump": 0, "duck": 0, "pause": 0}),
        ]
        for (key, down), exp in steps:
            r = find(s, key, down)
            await send_row(dut, r)
            expect(await buttons(dut), exp, f"set {s}, {fmt(r)}")


@cocotb.test(timeout_time=900, timeout_unit="ms")
async def test_every_unbound_key(dut):
    """Every row of each table that is not a bound key (press and release, 1 .. 8 bytes, E0 / E1 /
    F0 prefixes, the codes ending in the byte of a bound key) leaves all buttons alone; a key held
    before stays held through them."""
    for s in (SET1, SET2):
        await setup(dut, s)
        await send_row(dut, find(s, "cursor up", True))          # a held key must survive all of it
        exp = {"jump": 1, "duck": 0, "pause": 0}
        expect(await buttons(dut), exp, f"set {s}, cursor up held")
        rows = rows_of(s, bound=False)
        bytes_sent = 0
        for r in rows:
            await send_row(dut, r)
            bytes_sent += len(r["code"])
            expect(await buttons(dut), exp, f"set {s}, unbound key {fmt(r)}")
        await send_row(dut, find(s, "cursor up", False))
        expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 0}, f"set {s}, cursor up released")
        dut._log.info("set %d: %d unbound rows, %d bytes", s, len(rows), bytes_sent)


@cocotb.test(timeout_time=900, timeout_unit="ms")
async def test_random_keys_both_sets(dut):
    """Random rows of the table of the selected set (half of them bound keys), 250 per set:
    the buttons follow the key names after every key; the reference decoder agrees."""
    for s in (SET1, SET2):
        await setup(dut, s)
        rnd = random.Random(SEED * 31 + s)
        model, ref = KeyModel(), RefParser(s)
        bound, anyrow = rows_of(s, bound=True), TABLES[s]
        changes = 0
        prev = model.buttons()
        for i in range(250):
            r = rnd.choice(bound if rnd.random() < 0.5 else anyrow)
            await send_row(dut, r, model)
            for b in r["code"]:
                ref.feed(b)
            exp = model.buttons()
            changes += exp != prev
            prev = exp
            assert ref.buttons() == exp, f"reference decoder disagrees with the table: {ref.buttons()} vs {exp} ({fmt(r)})"
            expect(await buttons(dut), exp, f"set {s}, key {i}: {fmt(r)}")
        assert changes >= 15, f"only {changes} button changes in 250 random keys -- vacuous"
        dut._log.info("set %d: 250 random keys, %d button changes", s, changes)


@cocotb.test(timeout_time=900, timeout_unit="ms")
async def test_codes_of_the_other_set(dut):
    """Table rows of the other scan code set, fed to a parser set to this one (the bytes mean
    something else: e.g. the set 2 release prefix 0xF0 followed by 0x11 presses `w` in set 1): the
    buttons follow a reference decoder, so no code is mistaken for a bound key by its last byte."""
    for s, other in ((SET1, SET2), (SET2, SET1)):
        await setup(dut, s)
        rnd = random.Random(SEED * 17 + s)
        ref = RefParser(s)
        changes = 0
        prev = ref.buttons()
        for i in range(120):
            r = rnd.choice(TABLES[other])
            await send_row(dut, r, ref)
            exp = ref.buttons()
            changes += exp != prev
            prev = exp
            expect(await buttons(dut), exp, f"set {s} fed with set {other} key {i}: {fmt(r)}")
        dut._log.info("set %d fed with set %d codes: 120 keys, %d button changes", s, other, changes)


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_pause_and_print_screen(dut):
    """The `pause` key (E1 ..., 6 / 8 bytes) and `print screen` (E0 .. E0 ..) never press a bound key
    and do not disturb a key that is held; the key codes after them are decoded in step."""
    for s in (SET1, SET2):
        await setup(dut, s)
        special = [r for r in TABLES[s] if r["code"][0] == 0xE1 or "print screen" in r["key"]]
        assert any(r["code"][0] == 0xE1 for r in special), f"set {s} has no pause rows -- vacuous"
        await send_row(dut, find(s, "w", True))
        for r in special:
            await send_row(dut, r)
            expect(await buttons(dut), {"jump": 1, "duck": 0, "pause": 0}, f"set {s}, {fmt(r)}")
            await send_row(dut, find(s, "s", True))              # decoded right after the sequence
            expect(await buttons(dut), {"jump": 1, "duck": 1, "pause": 0}, f"set {s}, `s` after {fmt(r)}")
            await send_row(dut, find(s, "s", False))
            expect(await buttons(dut), {"jump": 1, "duck": 0, "pause": 0}, f"set {s}, `s` up after {fmt(r)}")
        await send_row(dut, find(s, "w", False))
        expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 0}, f"set {s}, `w` up")


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_scan_code_switch(dut):
    """Changing the scan code selection releases every key and the new set's codes work at once."""
    await setup(dut, SET1)
    await send_row(dut, find(SET1, "w", True))
    await send_row(dut, find(SET1, "s", True))
    expect(await buttons(dut), {"jump": 1, "duck": 1, "pause": 0}, "set 1, two keys held")
    await select_set(dut, SET2)
    expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 0}, "after switching to set 2")
    await send_row(dut, find(SET2, "p", True))
    expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 1}, "set 2 `p` down")
    await select_set(dut, SET1)
    expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 0}, "after switching back to set 1")
    await send_row(dut, find(SET1, "cursor up", True))
    expect(await buttons(dut), {"jump": 1, "duck": 0, "pause": 0}, "set 1 `cursor up` down")
    # a prefix received just before the switch must not apply to the first key after it
    await send_byte(dut, 0xE0)
    await select_set(dut, SET2)
    await send_byte(dut, 0x72)                                   # set 2 `cursor down` is E0 72: no E0 any more
    expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 0}, "prefix before the switch is forgotten")


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_reset_releases_keys(dut):
    """A reset releases the held keys and forgets a half received code."""
    for s in (SET1, SET2):
        await setup(dut, s)
        await send_row(dut, find(s, "space", True))
        await send_row(dut, find(s, "cursor down", True))
        expect(await buttons(dut), {"jump": 1, "duck": 1, "pause": 0}, f"set {s}, held")
        await send_byte(dut, 0xE0)                               # half a code
        await FallingEdge(dut.clk)
        dut.rst.value = 1
        await ClockCycles(dut.clk, 3)
        await FallingEdge(dut.clk)
        dut.rst.value = 0
        await ClockCycles(dut.clk, 3)
        expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 0}, f"set {s}, after reset")
        # the half code is forgotten: the last byte of `cursor down` alone is not `cursor down`
        await send_byte(dut, find(s, "cursor down", True)["code"][-1])
        expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 0}, f"set {s}, prefix before the reset")
        r = find(s, "cursor up", True)
        await send_row(dut, r)
        expect(await buttons(dut), {"jump": 1, "duck": 0, "pause": 0}, f"set {s}, {fmt(r)} after reset")


@cocotb.test(timeout_time=100, timeout_unit="ms")
async def test_corrupted_byte_is_ignored(dut):
    """A byte with a parity error never reaches the parser: it neither presses nor releases a key."""
    for s in (SET1, SET2):
        await setup(dut, s)
        r = find(s, "w", True)
        await send_byte(dut, r["code"][-1], parity_ok=False)
        expect(await buttons(dut), {"jump": 0, "duck": 0, "pause": 0}, f"set {s}, corrupted `w` down")
        await send_row(dut, r)
        expect(await buttons(dut), {"jump": 1, "duck": 0, "pause": 0}, f"set {s}, `w` down")
        up = find(s, "w", False)
        await send_byte(dut, up["code"][-1], parity_ok=False)
        await send_byte(dut, 0x00)                               # a harmless key code to flush a prefix
        expect(await buttons(dut), {"jump": 1, "duck": 0, "pause": 0}, f"set {s}, `w` still held after a corrupted release")


# --------------------------------------------------------------------------- #
# The driver tests (driver_tests.py), run as part of this module
# --------------------------------------------------------------------------- #

from driver_tests import (  # noqa: E402,F401
    test_driver_timing_from_clock_frequency,
    test_driver_reset,
    test_driver_frames_decode,
    test_driver_every_byte,
    test_driver_bad_frames_dropped,
    test_driver_back_to_back_frames,
    test_driver_resync_after_lost_clock_edge,
    test_driver_extra_clock_edge_resync,
    test_driver_glitch_filter,
    test_driver_reset_mid_frame,
    test_driver_random_traffic,
)

"""Tests for signal_square_generator / signal_triangle_generator (64, 512, 777 Hz),
plus sound_generator and game_audio, and an interactive pygame player.

Headless tests (AU_GUI=0, or run.py --no-gui):
    reset, square / triangle against an inline model (several periods, back-to-back),
    exact 50/50 square and symmetric triangle shape, stalled (`next` low) operation,
    reset in the middle of a wave, randomised gating vs the model (3000 cycles),
    sound_generator: o_next timing / alignment and the press sound,
    game_audio: o_valid timing and a played sound.

Player (the default, AU_GUI=1; see run.py): toggle signals / sounds, press SPACE to render them
in the simulator and play them; see viewer.py for the keys.

Assumed DUT (dut.sv): `next` strobes the six raw generators (one clock = one sample);
sound_generator and game_audio have their own sample timer (CLOCK_HS / AU_SAMPLE_RATE
clocks per sample) and share the play_* pulses.
"""

import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

HERE = Path(__file__).parent
CLK_PERIOD_NS = 10
SEED = int(os.environ.get("SEED", 0))
GUI = os.environ.get("AU_GUI", "1") != "0"

# ---- constants mirroring dino_pkg ------------------------------------------ #
FS = 39062                       # AU_SAMPLE_RATE
FRAC = 12                        # AU_SAMPLE_FRACT_WIDTH
VOL = 1 << FRAC                  # amplitude of every generator
CLOCK_HS = 10 * 10**6
CLOCKS_PER_SAMPLE = CLOCK_HS // FS
FREQS = (64, 512, 777)
KINDS = ("sq", "tri")
NAMES = [f"{k}{f}" for k in KINDS for f in FREQS]
SOUNDS = ("press", "hit", "reached", "pause")
SOUND_SECONDS = {"press": 0.04, "hit": 0.15, "reached": 0.35, "pause": 0.1}   # as in sound_generator
STEP_FRAC = 16                   # triangle slope precision
# clocks from flt_i_valid to flt_o_valid: the generated filter states it (LATENCY), it is one
# register per stage (DC blocker + one per biquad)
FILTER_LATENCY = int(re.search(r"LATENCY\s*=\s*(\d+)",
                               (HERE.parents[2] / "rtl" / "audio" / "audio_band_filter.sv").read_text()).group(1))
GAME_AUDIO_EXTRA = 1             # game_audio registers sound_generator's o_next / o_sample once
FILTER_JSON = HERE.parents[2] / "model" / "filter_iir.json"

SIM_LIMIT_US = 400_000


# --------------------------------------------------------------------------- #
# Reference model (what the RTL must output for the n-th sample after reset)
# --------------------------------------------------------------------------- #

def half_period(freq: int) -> int:
    """Samples per half period: round(FS / (2 freq))."""
    return (FS + freq) // (2 * freq)


def model_sample(name: str, n: int) -> int:
    kind = "sq" if name.startswith("sq") else "tri"
    freq = int(name[len(kind):])
    h = half_period(freq)
    k = n % (2 * h)
    if kind == "sq":
        return -VOL if k < h else VOL
    step = ((2 * VOL << STEP_FRAC) + h // 2) // h
    travelled = (((k % h) * step) + (1 << (STEP_FRAC - 1))) >> STEP_FRAC
    return VOL - travelled if k < h else travelled - VOL


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def sval(sig, name: str) -> int:
    """Signed value of a vector; X/Z raise with the signal name."""
    try:
        return sig.value.to_signed()
    except ValueError as exc:
        raise AssertionError(f"{name} is not a valid value: {sig.value}") from exc


def uval(sig, name: str) -> int:
    try:
        return int(sig.value)
    except ValueError as exc:
        raise AssertionError(f"{name} is not a valid value: {sig.value}") from exc


def idle(dut) -> None:
    dut.next.value = 0
    dut.play_press.value = 0
    dut.play_hit.value = 0
    dut.play_reached.value = 0
    dut.play_pause.value = 0
    dut.flt_i_valid.value = 0
    dut.flt_i_sample.value = 0


async def setup(dut, *, seed: int = SEED):
    """Start the (native) clock, reset, return idle at a falling edge."""
    random.seed(seed)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, unit="ns", impl="gpi").start())
    dut.rst.value = 1
    idle(dut)
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)


async def reset(dut, cycles: int = 2, next_during: int = 0):
    """Hold reset for `cycles` clocks (with `next` = next_during), release it with `next`
    low, return at a falling edge."""
    await FallingEdge(dut.clk)
    dut.next.value = next_during
    dut.rst.value = 1
    await ClockCycles(dut.clk, cycles)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    dut.next.value = 0
    await FallingEdge(dut.clk)


def snap(dut) -> dict:
    return {n: sval(getattr(dut, n), n) for n in NAMES}


async def cycle(dut, en: int = 1) -> dict:
    """One clock with `next` = en; returns the generator outputs after that edge."""
    dut.next.value = en
    await FallingEdge(dut.clk)
    return snap(dut)


def check(name: str, got, exp, ctx: str = ""):
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: got {got}, expected {exp}"
    )


async def run_and_check(dut, n_samples: int, gate=None, start: int = 0):
    """Advance the generators `n_samples` times (with `gate()` -> bool deciding each clock
    if `next` is high, default always) and compare all six outputs with the model on
    every clock. Returns the sample index reached."""
    n = start
    exp = {nm: (model_sample(nm, n - 1) if n else 0) for nm in NAMES}
    clocks = 0
    while n < start + n_samples:
        en = 1 if gate is None or gate() else 0
        got = await cycle(dut, en)
        clocks += 1
        if en:
            exp = {nm: model_sample(nm, n) for nm in NAMES}
            n += 1
        for nm in NAMES:
            check(nm, got[nm], exp[nm], f"sample {n}, next={en}, clock {clocks}, seed {SEED}")
    return n


# --------------------------------------------------------------------------- #
# Generator tests
# --------------------------------------------------------------------------- #

@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_reset(dut):
    """After reset every generator outputs 0, and stays 0 while `next` is low."""
    if GUI:
        return
    await setup(dut)
    for i in range(20):
        got = await cycle(dut, 0)
        assert all(v == 0 for v in got.values()), f"outputs {got} after reset, idle clock {i}"


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_square_matches_model(dut):
    """Back-to-back samples of the 64 / 512 / 777 Hz squares equal the model over
    three full periods of the slowest wave (many wraps of the faster ones)."""
    if GUI:
        return
    await setup(dut)
    n = 3 * 2 * half_period(64) + 7
    # only the squares are the subject, but all six are compared (one pass)
    await run_and_check(dut, n)
    dut._log.info("%d samples ok (half periods: %s)", n, {f: half_period(f) for f in FREQS})


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_square_exact_50_50(dut):
    """Every high and every low level of a square lasts exactly half_period samples
    (50 / 50 duty), first low, amplitude +-VOL."""
    if GUI:
        return
    await setup(dut)
    periods = 4
    for f in FREQS:
        h = half_period(f)
        await reset(dut)
        seq = [(await cycle(dut, 1))[f"sq{f}"] for _ in range(2 * h * periods)]
        runs, last, count = [], seq[0], 0
        for v in seq:
            if v == last:
                count += 1
            else:
                runs.append((last, count))
                last, count = v, 1
        runs.append((last, count))
        assert seq[0] == -VOL, f"{f} Hz: first sample {seq[0]}, expected {-VOL} (low first)"
        assert {v for v, _ in runs} == {-VOL, VOL}, f"{f} Hz: levels {sorted({v for v, _ in runs})}"
        assert all(c == h for _, c in runs), f"{f} Hz: run lengths {[c for _, c in runs]}, expected all {h}"
        dut._log.info("%d Hz: half period %d samples -> %.2f Hz", f, h, FS / (2 * h))


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_triangle_matches_model(dut):
    """Back-to-back samples of the 64 / 512 / 777 Hz triangles equal the model."""
    if GUI:
        return
    await setup(dut)
    n = 3 * 2 * half_period(64) + 5
    await run_and_check(dut, n)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_triangle_shape(dut):
    """Starts at +VOL, reaches -VOL exactly half a period later and +VOL at the
    end, the rising slope mirrors the falling one, and no step is off by more than 1."""
    if GUI:
        return
    await setup(dut)
    for f in FREQS:
        h = half_period(f)
        await reset(dut)
        seq = [(await cycle(dut, 1))[f"tri{f}"] for _ in range(2 * h + 1)]
        assert seq[0] == VOL, f"{f} Hz: starts at {seq[0]}, expected {VOL}"
        assert seq[h] == -VOL, f"{f} Hz: sample {h} is {seq[h]}, expected {-VOL}"
        assert seq[2 * h] == VOL, f"{f} Hz: sample {2 * h} is {seq[2 * h]}, expected {VOL} (period end)"
        assert max(seq) == VOL and min(seq) == -VOL, f"{f} Hz: range {min(seq)}..{max(seq)}"
        assert all(seq[k] == -seq[k + h] for k in range(h)), f"{f} Hz: slopes are not mirror images"
        ideal = 2 * VOL / h
        steps = [abs(b - a) for a, b in zip(seq, seq[1:])]
        assert all(abs(s - ideal) <= 1 for s in steps), (
            f"{f} Hz: step sizes {min(steps)}..{max(steps)}, ideal {ideal:.2f}"
        )


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_stalled_next(dut):
    """With `next` low the outputs hold; the wave resumes where it stopped."""
    if GUI:
        return
    await setup(dut)
    n = await run_and_check(dut, 123)
    held = snap(dut)
    for i in range(60):
        got = await cycle(dut, 0)
        assert got == held, f"outputs moved with next=0 at idle clock {i}: {held} -> {got}"
    await run_and_check(dut, 400, start=n)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_single_pulse_steps_once(dut):
    """One-clock `next` pulses separated by long gaps advance each wave by one sample."""
    if GUI:
        return
    await setup(dut)
    for n in range(40):
        got = await cycle(dut, 1)
        for nm in NAMES:
            check(nm, got[nm], model_sample(nm, n), f"pulse {n}")
        for _ in range(5):
            got = await cycle(dut, 0)
            for nm in NAMES:
                check(nm, got[nm], model_sample(nm, n), f"gap after pulse {n}")


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_reset_mid_wave(dut):
    """Reset in the middle of a wave zeroes the outputs; the waves restart from sample 0."""
    if GUI:
        return
    await setup(dut)
    await run_and_check(dut, 155)
    await reset(dut, next_during=1)
    got = snap(dut)
    assert all(v == 0 for v in got.values()), f"outputs {got} after a mid-wave reset (next held high)"
    dut.next.value = 0
    await run_and_check(dut, 2 * half_period(64) + 3)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_random_gating_against_model(dut):
    """3000 clocks with `next` high at random (60 %) match the model on every clock."""
    if GUI:
        return
    await setup(dut)
    rnd = random.Random(SEED)
    n = await run_and_check(dut, 1800, gate=lambda: rnd.random() < 0.6)
    dut._log.info("%d samples in about 3000 clocks (seed %d)", n, SEED)


# --------------------------------------------------------------------------- #
# sound_generator / game_audio
# --------------------------------------------------------------------------- #

async def play(dut, *sounds: str):
    """One-clock play pulse(s); returns at a falling edge."""
    await FallingEdge(dut.clk)
    for s in sounds:
        getattr(dut, f"play_{s}").value = 1
    await FallingEdge(dut.clk)
    for s in sounds:
        getattr(dut, f"play_{s}").value = 0


async def collect(dut, strobe: str, sample: str, count: int) -> list[int]:
    """`count` samples of `sample`, one per rising edge of `strobe`."""
    out = []
    for _ in range(count):
        await RisingEdge(getattr(dut, strobe))
        await ReadOnly()
        out.append(sval(getattr(dut, sample), sample))
        await FallingEdge(dut.clk)
    return out


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sound_generator_next_timing(dut):
    """sound_generator pulses o_next every CLOCK_HS/AU_SAMPLE_RATE clocks, for one clock,
    and o_sample only changes in the clock where o_next is high."""
    if GUI:
        return
    await setup(dut)
    await play(dut, "reached")
    pulses, prev, changes_off = [], None, 0
    for clk in range(CLOCKS_PER_SAMPLE * 12):
        await FallingEdge(dut.clk)
        nxt, s = uval(dut.sg_next, "sg_next"), sval(dut.sg_sample, "sg_sample")
        if nxt:
            pulses.append(clk)
        elif prev is not None and s != prev:
            changes_off += 1
        prev = s
    gaps = {b - a for a, b in zip(pulses, pulses[1:])}
    assert gaps == {CLOCKS_PER_SAMPLE}, f"o_next spacing {sorted(gaps)}, expected {{{CLOCKS_PER_SAMPLE}}}"
    assert changes_off == 0, f"o_sample changed {changes_off} time(s) in a clock without o_next"


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sound_generator_press(dut):
    """The press sound lasts about 0.04 s, is a +-VOL triangle, then the output is silent."""
    if GUI:
        return
    await setup(dut)
    await play(dut, "press")
    n = int(0.07 * FS)
    got = await collect(dut, "sg_next", "sg_sample", n)
    active = [i for i, v in enumerate(got) if v != 0]
    expect = int(0.04 * FS)
    span = active[-1] - active[0] + 1 if active else 0
    assert active and abs(span - expect) <= 10, (
        f"the sound spans {span} samples (first to last non-zero), expected about {expect} (0.04 s at {FS} Hz)"
    )
    assert max(got) <= VOL and min(got) >= -VOL, f"range {min(got)}..{max(got)} exceeds +-{VOL}"
    assert all(v == 0 for v in got[expect + 20:]), "press sound did not stop"


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sound_generator_pause(dut):
    """The pause sound (play_pause) lasts about 0.1 s and then the output is silent."""
    if GUI:
        return
    await setup(dut)
    await play(dut, "pause")
    n = int(0.15 * FS)
    got = await collect(dut, "sg_next", "sg_sample", n)
    expect = int(0.1 * FS)
    active = [i for i, v in enumerate(got) if v != 0]
    span = active[-1] - active[0] + 1 if active else 0
    assert active and abs(span - expect) <= 20, (
        f"the sound spans {span} samples after play_pause (first to last non-zero), expected about {expect} (0.1 s)"
    )
    assert all(v == 0 for v in got[expect + 30:]), "pause sound did not stop"


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_game_audio_valid_and_sound(dut):
    """game_audio pulses o_valid every sample period and the filtered reached sound is
    audible and stays within twice the amplitude of one generator."""
    if GUI:
        return
    await setup(dut)
    await play(dut, "reached")
    n = int(0.05 * FS)
    got = await collect(dut, "ga_valid", "ga_sample", n)
    assert sum(1 for v in got if v != 0) > n // 2, "game_audio output is (almost) silent"
    assert max(abs(v) for v in got) < 2 * VOL, f"peak {max(abs(v) for v in got)} is above {2 * VOL}"
    t0 = None
    gaps = set()
    for clk in range(CLOCKS_PER_SAMPLE * 6):
        await FallingEdge(dut.clk)
        if uval(dut.ga_valid, "ga_valid"):
            if t0 is not None:
                gaps.add(clk - t0)
            t0 = clk
    assert gaps == {CLOCKS_PER_SAMPLE}, f"o_valid spacing {sorted(gaps)}, expected {{{CLOCKS_PER_SAMPLE}}}"


# --------------------------------------------------------------------------- #
# Clock / latency of the audio chain
# --------------------------------------------------------------------------- #

def filter_spec() -> dict:
    spec = json.loads(FILTER_JSON.read_text())
    assert int(spec["fs"]) == FS, f"filter_iir.json is for {spec['fs']} Hz, AU_SAMPLE_RATE is {FS}"
    return spec


def filter_model(xs: list[int]) -> list[int]:
    """What audio_band_filter outputs for each input sample: bit-exact, same as iir_fixed() in
    model/sounds.ipynb (DC blocker with guard bits, then direct-form-I biquads, every stage rounded
    and saturated to 16 bit)."""
    spec = filter_spec()
    frac, shift, guard = spec["coef_fract"], spec["hp_shift"], spec["hp_guard"]
    sat = lambda v: max(-32768, min(32767, v))
    st = [[0, 0, 0, 0] for _ in spec["sos"]]            # x[n-1], x[n-2], y[n-1], y[n-2]
    hp_x1 = hp_y = 0
    out = []
    for x in xs:
        hp_y = hp_y - (hp_y >> shift) + ((x - hp_x1) << guard)
        hp_x1 = x
        v = sat((hp_y + (1 << (guard - 1))) >> guard)
        for s_, (b0, b1, b2, a1, a2) in zip(st, spec["sos"]):
            acc = b0 * v + b1 * s_[0] + b2 * s_[1] - a1 * s_[2] - a2 * s_[3]
            y = sat((acc + (1 << (frac - 1))) >> frac)
            s_[:] = [v, s_[0], y, s_[2]]
            v = y
        out.append(v)
    return out


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_filter_latency_and_model(dut):
    """audio_band_filter: o_valid is i_valid delayed by exactly FILTER_LATENCY clocks (also
    with i_valid high on every clock and with random gaps), and every output equals the
    model (full-scale random input, so saturation is exercised)."""
    if GUI:
        return
    await setup(dut)
    rnd = random.Random(SEED)
    xs, valids = [], []
    for clk in range(900):
        # three phases: back-to-back, random gaps, sparse
        p = 1.0 if clk < 300 else (0.5 if clk < 600 else 0.1)
        v = rnd.random() < p
        valids.append(v)
        xs.append(rnd.choice((rnd.randint(-32768, 32767), 32767, -32768, 0)) if v else 0)
    sent = [x for x, v in zip(xs, valids) if v]
    exp_vals = filter_model(sent)

    got_valid, got_samples = [], []
    for clk in range(len(xs) + FILTER_LATENCY + 3):
        v = valids[clk] if clk < len(xs) else False
        dut.flt_i_valid.value = int(v)
        dut.flt_i_sample.value = xs[clk] if clk < len(xs) else 0
        await FallingEdge(dut.clk)
        got_valid.append(bool(uval(dut.flt_o_valid, "flt_o_valid")))
        got_samples.append(sval(dut.flt_o_sample, "flt_o_sample"))
    dut.flt_i_valid.value = 0

    # Input driven at one falling edge is captured at the next rising edge and sampled at the
    # falling edge after it: o_valid of stage 2 shows up FILTER_LATENCY - 1 samples later.
    shift = FILTER_LATENCY - 1
    exp_valid = [False] * shift + valids + [False] * (len(got_valid) - len(valids) - shift)
    exp_valid = exp_valid[:len(got_valid)]
    if got_valid != exp_valid:
        first = next(i for i, (a, b) in enumerate(zip(got_valid, exp_valid)) if a != b)
        raise AssertionError(
            f"o_valid is not i_valid delayed by {FILTER_LATENCY} clocks; first difference at clock {first} "
            f"(got {got_valid[first]}, expected {exp_valid[first]}, seed {SEED})")
    outs = [s for s, v in zip(got_samples, got_valid) if v]
    assert len(outs) == len(exp_vals), f"{len(outs)} outputs for {len(exp_vals)} samples"
    for i, (g, e) in enumerate(zip(outs, exp_vals)):
        assert g == e, f"sample {i}: output {g}, model {e} (input history {sent[max(0, i - 3):i + 1]}, seed {SEED})"
    dut._log.info("%d samples (300 clocks back-to-back) ok, latency %d clocks", len(sent), FILTER_LATENCY)


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_sound_generator_strobe_one_clock(dut):
    """sound_generator's o_next is exactly one clock wide, the first one is seen
    CLOCKS_PER_SAMPLE clocks after reset is released, then one every CLOCKS_PER_SAMPLE clocks."""
    if GUI:
        return
    await setup(dut)
    await FallingEdge(dut.clk)
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)
    dut.rst.value = 0                      # released at this falling edge: clock 0
    levels = []
    for _ in range(CLOCKS_PER_SAMPLE * 5 + 10):
        await FallingEdge(dut.clk)         # clock 1, 2, ...
        levels.append(uval(dut.sg_next, "sg_next"))
    rises = [i + 1 for i, v in enumerate(levels) if v]
    assert all(levels[r] == 0 for r in rises[:-1]), "o_next is wider than one clock"
    assert len(rises) >= 5, f"only {len(rises)} o_next pulses in 5 sample periods"
    assert rises[0] == CLOCKS_PER_SAMPLE, (
        f"first o_next {rises[0]} clocks after reset release, expected {CLOCKS_PER_SAMPLE}"
    )
    assert {b - a for a, b in zip(rises, rises[1:])} == {CLOCKS_PER_SAMPLE}, f"pulse clocks {rises}"


@cocotb.test(timeout_time=SIM_LIMIT_US, timeout_unit="us")
async def test_game_audio_latency_and_filtering(dut):
    """game_audio's o_valid is sound_generator's o_next delayed by GAME_AUDIO_EXTRA + FILTER_LATENCY
    clocks (both start together from reset), and each o_sample is the model filter output of the
    matching sound_generator sample."""
    if GUI:
        return
    await setup(dut)
    await reset(dut)
    await play(dut, "reached", "hit")
    nsamples = 300
    sg_clk, ga_clk, sg_s, ga_s = [], [], [], []
    for clk in range(CLOCKS_PER_SAMPLE * (nsamples + 3)):
        await FallingEdge(dut.clk)
        if uval(dut.sg_next, "sg_next"):
            sg_clk.append(clk)
            sg_s.append(sval(dut.sg_sample, "sg_sample"))
        if uval(dut.ga_valid, "ga_valid"):
            ga_clk.append(clk)
            ga_s.append(sval(dut.ga_sample, "ga_sample"))
    want = GAME_AUDIO_EXTRA + FILTER_LATENCY
    lat = {b - a for a, b in zip(sg_clk, ga_clk)}
    assert lat == {want}, f"game_audio latency from sound_generator's o_next: {sorted(lat)} clocks, expected {want}"
    n = min(len(sg_s), len(ga_s))
    exp = filter_model(sg_s[:n])
    if ga_s[:n] != exp:
        first = next(i for i, (a, b) in enumerate(zip(ga_s, exp)) if a != b)
        raise AssertionError(f"filtered sample {first}: got {ga_s[first]}, model {exp[first]}")
    assert max(abs(v) for v in sg_s) > 0, "no sound was generated -- vacuous"
    dut._log.info("latency %d clocks, %d filtered samples match the model", want, n)


# --------------------------------------------------------------------------- #
# Player: GUI subprocess link
# --------------------------------------------------------------------------- #

class GuiClosed(Exception):
    pass


def find_interpreter() -> str:
    override = os.environ.get("GUI_PYTHON")
    if override:
        return override
    exe = Path(sys.executable or "").name.lower()
    if exe.startswith("python") and sys.executable:
        return sys.executable
    for candidate in ("python3", "python"):
        found = shutil.which(candidate)
        if found:
            return found
    raise RuntimeError("no Python interpreter found for the GUI process; set GUI_PYTHON")


class GuiLink:
    """Spawn viewer.py and exchange one JSON line per message."""

    def __init__(self, log):
        self._log = log
        self.closed = False
        interpreter = find_interpreter()
        env = dict(os.environ)
        env["PYTHONUNBUFFERED"] = "1"
        for stale in ("LD_PRELOAD", "PYTHONHOME"):
            env.pop(stale, None)
        log.info("launching viewer process: %s %s", interpreter, HERE / "viewer.py")
        self._proc = subprocess.Popen(
            [interpreter, str(HERE / "viewer.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=str(HERE), env=env, text=True, bufsize=1,
        )
        self._tail: list[str] = []
        threading.Thread(target=self._pump_stderr, daemon=True).start()

    def _pump_stderr(self):
        for line in self._proc.stderr:
            line = line.rstrip()
            if line:
                self._tail.append(line)
                del self._tail[:-20]
                self._log.info(line)

    def _fail(self, what: str):
        self.close()
        tail = "\n  ".join(self._tail[-10:]) or "(no output)"
        raise GuiClosed(f"{what}. Last viewer output:\n  {tail}")

    def request(self) -> dict:
        if self.closed:
            raise GuiClosed("viewer already closed")
        if self._proc.poll() is not None:
            self._fail(f"viewer exited with code {self._proc.returncode}")
        line = self._proc.stdout.readline()
        if not line:
            self._fail("viewer stopped responding")
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            self._fail(f"unparseable message from viewer: {line!r}")

    def reply(self, obj: dict) -> None:
        try:
            self._proc.stdin.write(json.dumps(obj) + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            self._fail("viewer closed its input")

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self._proc.poll() is None:
                self._proc.terminate()
                self._proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        finally:
            if self._proc.poll() is None:
                self._proc.kill()


# --------------------------------------------------------------------------- #
# Player: what each mode renders
# --------------------------------------------------------------------------- #

MODES = [
    {"name": "signals", "items": [[n, f"{'square' if n.startswith('sq') else 'triangle'} {n.lstrip('sqtri')} Hz"]
                                   for n in NAMES]},
    {"name": "sound_generator", "items": [[s, s] for s in SOUNDS]},
    {"name": "game_audio", "items": [[s, s] for s in SOUNDS]},
]


async def render_signals(dut, names: list[str], n: int) -> list[int]:
    """The sum of the chosen generators, `n` back-to-back samples from reset."""
    await reset(dut)
    out = []
    for _ in range(n):
        got = await cycle(dut, 1)
        out.append(sum(got[nm] for nm in names))
    dut.next.value = 0
    return out


async def render_sound(dut, strobe: str, sample: str, sounds: list[str], n: int) -> list[int]:
    await reset(dut)
    await play(dut, *sounds)
    return await collect(dut, strobe, sample, n)


async def gui_render(dut, req: dict, link) -> None:
    mode, sel = req["mode"], [s for s in req["sel"]]
    seconds = float(req.get("seconds", 0.5))
    if mode != "signals":                      # a sound is only as long as the longest one chosen
        seconds = max(SOUND_SECONDS[x] for x in sel) + 0.03
    n = max(1, int(seconds * FS))
    if mode == "signals":
        samples = await render_signals(dut, sel, n)
    elif mode == "sound_generator":
        samples = await render_sound(dut, "sg_next", "sg_sample", sel, n)
    else:
        samples = await render_sound(dut, "ga_valid", "ga_sample", sel, n)
    dut._log.info("viewer: %s %s, %d samples", mode, sel, n)
    link.reply({"type": "audio", "mode": mode, "sel": sel, "fs": FS, "samples": samples})


@cocotb.test(timeout_time=1800, timeout_unit="sec")
async def test_viewer(dut):
    """Interactive pygame player (AU_GUI=1)."""
    if not GUI:
        dut._log.info("AU_GUI=0, skipping the player (the other tests run instead)")
        return
    await setup(dut)
    link = GuiLink(dut._log)
    try:
        link.reply({"type": "modes", "modes": MODES, "fs": FS, "amplitude": VOL})
        while True:
            req = link.request()
            cmd = req.get("cmd")
            if cmd == "quit":
                break
            if cmd == "render":
                await gui_render(dut, req, link)
    except GuiClosed as exc:
        dut._log.info("viewer session ended: %s", exc)
    finally:
        link.close()

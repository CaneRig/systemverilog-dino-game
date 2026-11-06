"""Texture viewer + regression for every tex_* module under
rtl/renderer/textures. Nothing about the texture set is hardcoded: gen_dut.py
(run via run.py) scans the RTL fresh each time and writes dut.sv/modules.json.

    python3 sim/cocotb/texture_visualizer/run.py            # pygame viewer
    python3 sim/cocotb/texture_visualizer/run.py --no-gui    # headless: loop
                                                              # every texture,
                                                              # run all checks

Viewer toggles (see viewer.py for the full list):
    up/down   pick a texture in the list
    enter     open the selected texture
    p         show/hide texture parts (the tex_*_parts/ leaf modules) -- off
              by default, so parts are shown unless you hide them
    v         cycle view: combined / color / transparency
    [ / ]     pan the sample window by a large step (deep out-of-bounds)
    0         reset the pan back to (0, 0)
    escape    back to the list
    q         quit

The viewer only renders -- it does not run the reset/consistency/looped/random
checks (those are headless-only, see --no-gui below), because sampling every
pixel over the DUT link per keypress would make the window sluggish to use.
"""



import json
import os
import random
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

HERE = Path(__file__).parent
CLK_PERIOD_NS = 10
SEED = int(os.environ.get("SEED", 0))
GUI = os.environ.get("TEX_GUI", "1") != "0"

# Sprite origin, in whole pixels of the fixed-point coordinate space.
# i_tx/i_ty are COORD_WIDTH (16) bits wide with FRAC (6) fractional bits, and
# texture_controller reads them as SIGNED, so the integer part only has 10
# bits of range: -512..511. BASE must stay under 512 or (BASE << FRAC) wraps
# to a huge negative tx_int, which pushes every sample "out of bounds" and
# every texture reads back fully transparent (this bit everyone once).
# SCREEN_COORD_WIDTH is 11 bits (dino_pkg) unsigned, so px/py must stay
# in [0, 2047] -- comfortably true here since BASE, FAR < 512.
BASE = 400
FRAC = 6  # dino_pkg::FRACTIONAL_PART_WIDTH
MARGIN = 3
FAR = 350  # far enough to clear every sprite's extent with room to spare

TRANSPARENT = 0  # pixel codes: 0 = transparent, else screen_color + 1


def _load_modules() -> list[dict]:
    path = HERE / "modules.json"
    if not path.exists():
        raise RuntimeError(f"{path.name} missing -- run {HERE.name}/run.py, not test.py directly")
    return json.loads(path.read_text())


MODS = _load_modules()


def nframes(m: dict) -> int:
    return 1 << m["frame_bits"] if m["frame_bits"] else 1


# --------------------------------------------------------------------------- #
# DUT helpers
# --------------------------------------------------------------------------- #

def val(sig, name: str) -> int:
    try:
        return int(sig.value)
    except ValueError as e:
        raise ValueError(f"{name} is X/Z: {sig.value}") from e


def check(name: str, got, exp, ctx: str = "") -> None:
    assert got == exp, (
        f"{name} mismatch{' (' + ctx + ')' if ctx else ''}: got {got}, expected {exp}"
    )


async def setup(dut):
    random.seed(SEED)
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, units="ns").start())
    dut.rst.value = 1
    dut.i_valid.value = 0
    dut.sel.value = 0
    dut.i_frame.value = 0
    dut.i_px.value = 0
    dut.i_py.value = 0
    dut.i_tx.value = BASE << FRAC
    dut.i_ty.value = BASE << FRAC
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)


# clocks from the inputs to the registered result: texture_controller has two stages
PIPE_LATENCY = 2


async def sample(dut, sel: int, frame: int, u: int, v: int) -> tuple[int, int, int]:
    """Sample texel (u, v), relative to the sprite's origin. Returns
    (valid, color, trnsp)."""
    await FallingEdge(dut.clk)
    dut.sel.value = sel
    dut.i_frame.value = frame
    dut.i_valid.value = 1
    dut.i_px.value = BASE + u
    dut.i_py.value = BASE + v
    for _ in range(PIPE_LATENCY):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    return (val(dut.o_valid, "o_valid"), val(dut.o_color, "o_color"),
            val(dut.o_trnsp, "o_trnsp"))


def code(color: int, trnsp: int) -> int:
    return TRANSPARENT if trnsp else color + 1


async def grab(dut, idx: int, frame: int, margin: int = MARGIN,
                pan_u: int = 0, pan_v: int = 0) -> list[list[int]]:
    """Render one frame of texture `idx` into a grid of pixel codes, panned
    by (pan_u, pan_v) so the window can be moved far out of bounds. The game
    has (0, 0) at the bottom-left with y up, so the first row is the *highest* v."""
    m = MODS[idx]
    rows = []
    for v in range(pan_v + m["height"] + margin - 1, pan_v - margin - 1, -1):
        row = [code(*(await sample(dut, idx, frame, u, v))[1:])
               for u in range(pan_u - margin, pan_u + m["width"] + margin)]
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- #
# Per-texture checks, shared by headless mode and the "open" action in the GUI
# --------------------------------------------------------------------------- #

async def check_reset(dut, idx: int) -> None:
    m = MODS[idx]
    await FallingEdge(dut.clk)
    dut.rst.value = 1
    dut.sel.value = idx
    dut.i_valid.value = 1
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)
    check("o_valid", val(dut.o_valid, "o_valid"), 0, f"{m['name']} in reset")
    check("o_trnsp", val(dut.o_trnsp, "o_trnsp"), 1, f"{m['name']} in reset")
    dut.rst.value = 0
    await ClockCycles(dut.clk, 2)


async def check_consistency(dut, idx: int) -> None:
    m = MODS[idx]
    first = await grab(dut, idx, 0, margin=1)
    again = await grab(dut, idx, 0, margin=1)
    check("frame", again, first, f"{m['name']} resampled")


async def check_out_of_bounds(dut, idx: int) -> None:
    """Coordinates far to either side of the sprite must read transparent."""
    m = MODS[idx]
    v = m["height"] // 2
    for u in (-FAR, -FAR + 5, FAR - 5, FAR):
        _, _, t = await sample(dut, idx, 0, u, v)
        check("o_trnsp", t, 1, f"{m['name']} at u={u}, v={v}")
    u = m["width"] // 2
    for v2 in (-FAR, -FAR + 5, FAR - 5, FAR):
        _, _, t = await sample(dut, idx, 0, u, v2)
        check("o_trnsp", t, 1, f"{m['name']} at u={u}, v={v2}")


async def check_frames_looped(dut, idx: int) -> None:
    m = MODS[idx]
    n = nframes(m)
    first = [await grab(dut, idx, f, margin=1) for f in range(n)]
    second = [await grab(dut, idx, f, margin=1) for f in range(n)]
    for f in range(n):
        check("frame", second[f], first[f], f"{m['name']} frame {f}, second pass")


async def check_frames_random(dut, idx: int) -> None:
    m = MODS[idx]
    n = nframes(m)
    ref = {f: await grab(dut, idx, f, margin=1) for f in range(n)}
    for _ in range(10):
        f = random.randrange(n)
        got = await grab(dut, idx, f, margin=1)
        check("frame", got, ref[f], f"{m['name']} frame {f}")


async def check_draws_something(dut, idx: int) -> None:
    """A sprite that is transparent everywhere would pass every other check
    vacuously (two all-transparent grabs are trivially equal), so this checks
    that at least one texel inside the sprite's own box is opaque -- in some
    frame, not necessarily frame 0. A twinkling star can be legitimately
    blank on its off frames (e.g. tex_star_p0: fully transparent on frames
    0 and 3, one texel lit on 1 and 2); only "blank on every frame" is a bug.
    """
    m = MODS[idx]
    for f in range(nframes(m)):
        img = await grab(dut, idx, f, margin=0)
        if any(px != TRANSPARENT for row in img for px in row):
            return
    raise AssertionError(
        f"{m['name']}: every texel is transparent on every one of its "
        f"{nframes(m)} frame(s) -- looks blank"
    )


CHECKS = (
    ("reset", check_reset),
    ("consistency", check_consistency),
    ("draws_something", check_draws_something),
    ("out_of_bounds", check_out_of_bounds),
    ("frames_looped", check_frames_looped),
    ("frames_random", check_frames_random),
)


async def run_checks(dut, idx: int, *, raise_on_fail: bool) -> bool:
    """Run every check for one texture. Headless mode raises on the first
    failure; the GUI logs pass/fail per check and keeps going."""
    m = MODS[idx]
    ok = True
    for name, fn in CHECKS:
        try:
            await fn(dut, idx)
            dut._log.info("  [%s] %-14s PASS", m["name"], name)
        except AssertionError as exc:
            ok = False
            dut._log.error("  [%s] %-14s FAIL: %s", m["name"], name, exc)
            if raise_on_fail:
                raise
    return ok


# --------------------------------------------------------------------------- #
# GUI subprocess link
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
    raise RuntimeError(
        "no Python interpreter found for the GUI process; set GUI_PYTHON "
        "to one that has pygame installed"
    )


class GuiLink:
    """Spawn viewer.py and exchange one JSON line request/response per call."""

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
# Tests
# --------------------------------------------------------------------------- #

@cocotb.test()
async def test_canary_catches_bad_bounds(dut):
    """Self-test for the testbench itself, not the RTL: proves
    check_out_of_bounds actually fails on a texture that ignores its bounds,
    instead of passing vacuously the way it would if every check only ever
    compared two equally-wrong grabs against each other.

    Only meaningful when dut.sv was generated with a canary
    (`gen_dut.py --with-canary` / TEX_CANARY=1, see canary/); a normal build
    has none and this test is a no-op.
    """
    idx = next((i for i, m in enumerate(MODS) if m.get("canary")), None)
    if idx is None:
        dut._log.info("no canary texture in this build (run gen_dut.py "
                      "--with-canary to exercise this test), skipping")
        return

    await setup(dut)
    name = MODS[idx]["name"]
    try:
        await check_out_of_bounds(dut, idx)
    except AssertionError:
        dut._log.info("canary confirmed: check_out_of_bounds correctly "
                      "failed on %s (which ignores i_px/i_py on purpose)", name)
        return
    raise AssertionError(
        f"check_out_of_bounds did NOT catch the canary texture {name}, which "
        f"is opaque everywhere -- the check has a blind spot"
    )


@cocotb.test()
async def test_headless_all(dut):
    """Loop every discovered texture and run all checks (TEX_GUI=0)."""
    if GUI:
        dut._log.info("TEX_GUI is set, skipping headless sweep (see test_viewer)")
        return
    only = {n for n in os.environ.get("TEX_ONLY", "").split(",") if n}
    indices = [i for i, m in enumerate(MODS) if not only or m["name"] in only]
    await setup(dut)
    dut._log.info("headless sweep: %d texture(s)", len(indices))
    failures = []
    for idx in indices:
        m = MODS[idx]
        dut._log.info("texture %s (%dx%d, %d frame(s))",
                      m["name"], m["width"], m["height"], nframes(m))
        if not await run_checks(dut, idx, raise_on_fail=False):
            failures.append(m["name"])
    assert not failures, f"{len(failures)} texture(s) failed: {failures}"
    dut._log.info("headless sweep: all %d texture(s) passed", len(indices))


@cocotb.test(timeout_time=1800, timeout_unit="sec")
async def test_viewer(dut):
    """Interactive pygame viewer (default; TEX_GUI=1)."""
    if not GUI:
        dut._log.info("TEX_GUI=0, skipping viewer (see test_headless_all)")
        return

    await setup(dut)
    link = GuiLink(dut._log)

    try:
        link.reply({"type": "modules", "mods": MODS})
        while True:
            req = link.request()
            cmd = req.get("cmd")
            if cmd == "quit":
                break
            if cmd != "open":
                continue

            idx, frame = req["idx"], req.get("frame", 0)
            pan_u, pan_v = req.get("pan_u", 0), req.get("pan_v", 0)
            m = MODS[idx]

            # The GUI is just the image viewer -- checks run in headless mode
            # (run.py --no-gui), where sampling every pixel isn't a wait.
            image = await grab(dut, idx, frame, pan_u=pan_u, pan_v=pan_v)
            link.reply({"type": "image", "idx": idx, "name": m["name"],
                       "frame": frame, "margin": MARGIN, "pan_u": pan_u,
                       "pan_v": pan_v, "pixels": image})
    except GuiClosed as exc:
        dut._log.info("viewer session ended: %s", exc)
    finally:
        link.close()

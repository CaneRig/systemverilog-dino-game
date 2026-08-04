"""Interactive view of dino_controller: keys in, dino rectangle out.

This test is a *viewer*, not a checker. It drives the controller from a live
keyboard and draws the dino at the y position the RTL reports. Nothing outside
the dino controller is modelled: no obstacles, no score, no collisions, no
game-state FSM.

The window itself lives in a separate process (viewer.py). A GUI window must be
owned by a process with a real main thread, which the simulator process running
the cocotb coroutine is not - creating one in-process gets you a window handle
that is never mapped on macOS and some Linux WMs. The two processes exchange one
JSON line per frame, so the simulation advances exactly one `i_tick` per drawn
frame.

Controls
    UP / SPACE   hold to jump
    DOWN         hold to duck (and to fast-drop while airborne)
    R            pulse reset
    ESC / close  quit

Run with:  python test.py dino_controller_interactive
Check pygame on its own with:  python sim/cocotb/dino_controller_interactive/viewer.py --selftest
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

# --------------------------------------------------------------------------- #
# Configuration (override through test.json "env" or the shell)
# --------------------------------------------------------------------------- #

CLK_PERIOD_NS = 10

REF_FPS = int(os.environ.get("DINO_FPS", 60))        # reference / target FPS
SCALE = int(os.environ.get("DINO_SCALE", 3))         # pixel zoom of the view
MAX_FRAMES = int(os.environ.get("DINO_MAX_FRAMES", 200_000))

# Playfield geometry, mirrored from the reference model's draw(). Logical px.
VIEW_W, VIEW_H = 320, 240
DRAW_REGION_BEGIN = 80
DRAW_REGION_HEIGHT = 80
GROUND_Y = DRAW_REGION_BEGIN + DRAW_REGION_HEIGHT    # baseline, y=0 of the DUT

VIEWER = Path(__file__).resolve().parent / "viewer.py"


# --------------------------------------------------------------------------- #
# Signal helpers
# --------------------------------------------------------------------------- #

def _raw(sig, name: str) -> int:
    """int() of a signal, with the signal name in the error on X/Z."""
    try:
        return int(sig.value)
    except ValueError as exc:
        raise ValueError(f"{name} is not resolvable: {sig.value!r}") from exc


def _signed(sig, name: str) -> int:
    """Two's-complement value of a signal declared as a plain vector."""
    val = _raw(sig, name)
    width = len(sig)
    return val - (1 << width) if val & (1 << (width - 1)) else val


async def setup(dut):
    """Start the clock, apply reset, leave the DUT idle on the ground."""
    cocotb.start_soon(Clock(dut.i_clk, CLK_PERIOD_NS, unit="ns").start())
    dut.i_jump.value = 0
    dut.i_duck.value = 0
    dut.i_tick.value = 0
    dut.i_rst.value = 1
    await ClockCycles(dut.i_clk, 5)
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 0
    await ClockCycles(dut.i_clk, 2)


async def pulse_reset(dut, cycles: int = 3):
    """Assert i_rst for a few clocks without stopping the clock."""
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 1
    await ClockCycles(dut.i_clk, cycles)
    await FallingEdge(dut.i_clk)
    dut.i_rst.value = 0


async def tick(dut):
    """One game tick: i_tick high across exactly one rising edge."""
    await FallingEdge(dut.i_clk)
    dut.i_tick.value = 1
    await FallingEdge(dut.i_clk)
    dut.i_tick.value = 0
    # Registers took their new value at the posedge in between, so the DUT
    # outputs are safe to sample as soon as this returns.


def read_config(dut) -> dict:
    """Sample the static dino_pkg constants published by the wrapper."""
    frac = _raw(dut.o_cfg_frac_bits, "o_cfg_frac_bits")
    one = float(1 << frac)
    return {
        "frac": frac,
        "one": one,
        "dino_x": _raw(dut.o_cfg_dino_x, "o_cfg_dino_x"),
        "dino_w": _raw(dut.o_cfg_dino_w, "o_cfg_dino_w"),
        "h_stand": _raw(dut.o_cfg_dino_h_stand, "o_cfg_dino_h_stand"),
        "h_duck": _raw(dut.o_cfg_dino_h_duck, "o_cfg_dino_h_duck"),
        "min_jump": _signed(dut.o_cfg_min_jump_height, "o_cfg_min_jump_height") / one,
        "max_jump": _signed(dut.o_cfg_max_jump_height, "o_cfg_max_jump_height") / one,
        "max_speed": _signed(dut.o_cfg_max_speed, "o_cfg_max_speed") / one,
    }


# --------------------------------------------------------------------------- #
# Viewer process
# --------------------------------------------------------------------------- #

_DESKTOP_KEYS = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR",
                 "XDG_SESSION_TYPE", "HOME", "USER")


def _viewer_env(log) -> dict:
    """Environment for the child: ours, plus the desktop vars cocotb dropped.

    cocotb's runner builds the simulator's environment from test.py's extra_env,
    so DISPLAY & friends never reach us. Recover them from an ancestor process.
    PYTHONHOME/PYTHONPATH are dropped so the child starts as a plain interpreter.
    """
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTHONHOME", "PYTHONPATH")}
    env.pop("SDL_VIDEODRIVER", None)          # never inherit "dummy"
    env["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"   # keeps the pipe clean
    env["PYTHONUNBUFFERED"] = "1"

    if os.environ.get("DINO_DISPLAY"):
        env["DISPLAY"] = os.environ["DINO_DISPLAY"]
    if not sys.platform.startswith("linux"):
        return env
    if env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"):
        return env

    pid = os.getpid()
    for _ in range(12):
        try:
            status = Path(f"/proc/{pid}/status").read_text()
            pid = next(int(l.split()[1]) for l in status.splitlines()
                       if l.startswith("PPid:"))
            if pid <= 1:
                break
            raw = Path(f"/proc/{pid}/environ").read_bytes().decode("utf-8", "replace")
            parent = dict(kv.split("=", 1) for kv in raw.split("\0") if "=" in kv)
        except (OSError, StopIteration, ValueError):
            break
        if parent.get("DISPLAY") or parent.get("WAYLAND_DISPLAY"):
            copied = [k for k in _DESKTOP_KEYS if k in parent and k not in env]
            env.update({k: parent[k] for k in copied})
            log.info("recovered %s from pid %d", ", ".join(copied), pid)
            return env

    log.warning('no DISPLAY found up the process tree; set it explicitly in '
                'test.json: "env": {"DISPLAY": ":0"}')
    return env


def start_viewer(cfg: dict, log) -> subprocess.Popen:
    if not VIEWER.is_file():
        raise RuntimeError(f"viewer.py is missing next to the testbench ({VIEWER})")

    proc = subprocess.Popen(
        [sys.executable, str(VIEWER)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=None,                      # straight into run.log
        text=True, bufsize=1, env=_viewer_env(log),
    )
    payload = {"cfg": {
        "scale": SCALE, "view_w": VIEW_W, "view_h": VIEW_H,
        "ground_y": GROUND_Y, "field_h": DRAW_REGION_HEIGHT, "fps": REF_FPS,
        "dino_x": cfg["dino_x"], "dino_w": cfg["dino_w"],
        "h_stand": cfg["h_stand"], "h_duck": cfg["h_duck"],
        "min_jump": cfg["min_jump"], "max_jump": cfg["max_jump"],
        "max_speed": cfg["max_speed"],
    }}
    proc.stdin.write(json.dumps(payload) + "\n")
    proc.stdin.flush()
    log.info("viewer started (pid %d) with %s", proc.pid, sys.executable)
    return proc


# --------------------------------------------------------------------------- #
# The interactive test
# --------------------------------------------------------------------------- #

@cocotb.test()
async def test_interactive(dut):
    """Manual play-through: keyboard drives the FSM, the viewer draws o_ypos."""
    log = dut._log

    await setup(dut)
    cfg = read_config(dut)
    log.info("fixed-point Q%d, dino %dx%d at x=%d, jump window %.2f..%.2f px",
             cfg["frac"], cfg["dino_w"], cfg["h_stand"], cfg["dino_x"],
             cfg["min_jump"], cfg["max_jump"])

    viewer = start_viewer(cfg, log)
    frames = 0
    try:
        for frames in range(1, MAX_FRAMES + 1):
            # ---- keys for this frame (blocks until the viewer drew one) ---- #
            line = viewer.stdout.readline()
            if not line:
                rc = viewer.wait()
                if rc not in (0, None) and frames == 1:
                    raise RuntimeError(
                        f"the viewer process exited with {rc} before drawing "
                        "anything - see the [viewer] lines above. Try it "
                        f"standalone: {sys.executable} {VIEWER} --selftest"
                    )
                break
            line = line.strip()
            if not line.startswith("{"):
                # Anything the child printed to stdout that is not protocol
                # (pygame's import greeting is the usual offender).
                log.warning("ignoring non-protocol line from viewer: %r", line[:120])
                continue
            keys = json.loads(line)
            if keys.get("quit"):
                break

            # ---- drive one game tick -------------------------------------- #
            if keys.get("reset"):
                dut.i_jump.value = 0
                dut.i_duck.value = 0
                await pulse_reset(dut)

            dut.i_jump.value = int(keys["jump"])
            dut.i_duck.value = int(keys["duck"])
            await tick(dut)

            # ---- sample and hand back to the viewer ----------------------- #
            state = {
                "y": _signed(dut.o_ypos, "o_ypos") / cfg["one"],
                "v": _signed(dut.o_yvel, "o_yvel") / cfg["one"],
                "debug": _raw(dut.o_debug, "o_debug"),
                "speed": _raw(dut.o_speed, "o_speed") / cfg["one"],
                "state": _raw(dut.o_state, "o_state"),
                "ducking": bool(_raw(dut.o_ducking, "o_ducking")),
            }
            viewer.stdin.write(json.dumps(state) + "\n")
            viewer.stdin.flush()

            if frames == 1:
                log.info("first frame drawn - click the window for keyboard focus")
    except BrokenPipeError:
        log.info("viewer window was closed")
    finally:
        for stream in (viewer.stdin, viewer.stdout):
            try:
                stream.close()
            except OSError:
                pass
        try:
            viewer.wait(timeout=5)
        except subprocess.TimeoutExpired:
            viewer.kill()

    log.info("interactive session ended after %d frames", frames)
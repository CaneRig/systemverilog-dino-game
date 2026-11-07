#!/usr/bin/env python3
"""Refresh test.json's source list from the RTL tree, then run the test.

    python3 sim/cocotb/rd_visualizer/run.py             # pygame viewer
    python3 sim/cocotb/rd_visualizer/run.py --no-gui     # headless: all tests
    python3 sim/cocotb/rd_visualizer/run.py --no-gui -k test_sky_cycle_model
    python3 sim/cocotb/rd_visualizer/run.py -w

Any other argument goes to test.py. The source list is rewritten (only when it
changed) so newly regenerated textures are picked up; test.json also holds the
rd_sky parameters, which testbench.py reads back from the environment.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
NAME = HERE.name

# One definition of the sky cycle for the DUT parameters and the Python model.
SKY = {"DAY_TICKS": 600, "NIGHT_TICKS": 400, "STEP_TICKS": 2}


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def sources() -> list[str]:
    rtl = ROOT / "rtl"
    pkgs = [rtl / "pkgs" / "dino_pkg.sv"]
    pkgs += sorted(p for p in (rtl / "pkgs").glob("*.sv") if p not in pkgs)
    files = pkgs + [rtl / "util" / "lcg_rand.sv", rtl / "renderer" / "texture_controller.sv",
                      rtl / "renderer" / "texture_multiplexer.sv", rtl / "renderer" / "texture_band_multiplexer.sv"]
    files += sorted((rtl / "renderer" / "textures").rglob("*.sv"))
    files += sorted((rtl / "renderer").glob("rd_*.sv"))
    return [rel(f) for f in files]


def write_config() -> None:
    cfg = {
        "description": "Viewer and regression for the rd_* renderers (dino, obstacles, horizon, sky, score, overlay)",
        "sources": sources(),
        "parameters": {f"SKY_{k}": v for k, v in SKY.items()},
        "env": {f"RD_SKY_{k}": str(v) for k, v in SKY.items()},
    }
    text = json.dumps(cfg, indent=2) + "\n"
    path = HERE / "test.json"
    if not path.exists() or path.read_text() != text:
        path.write_text(text)
        print(f"[run] wrote {rel(path)} ({len(cfg['sources'])} sources)")


def main() -> int:
    args = sys.argv[1:]
    env = dict(os.environ)
    if "--no-gui" in args:
        args.remove("--no-gui")
        env["RD_GUI"] = "0"
    else:
        env.setdefault("RD_GUI", "1")

    write_config()
    cmd = [sys.executable, str(ROOT / "test.py"), NAME, *args]
    print(f"[run] {' '.join(cmd)}")
    return subprocess.call(cmd, cwd=ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main())

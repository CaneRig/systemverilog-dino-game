#!/usr/bin/env python3
"""Regenerate dut.sv / modules.json / test.json from the current RTL, then run
the test. Use this instead of calling test.py directly -- the texture set is
never pre-added, it's (re)discovered every time.

    python3 sim/cocotb/texture_visualizer/run.py            # pygame viewer
    python3 sim/cocotb/texture_visualizer/run.py --no-gui    # headless: loop
                                                              # every texture,
                                                              # run all checks
    python3 sim/cocotb/texture_visualizer/run.py -w
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
NAME = HERE.name


def main() -> int:
    args = sys.argv[1:]
    env = dict(os.environ)
    if "--no-gui" in args:
        args.remove("--no-gui")
        env["TEX_GUI"] = "0"
    else:
        env.setdefault("TEX_GUI", "1")

    print(f"[run] regenerating {NAME} from RTL")
    rc = subprocess.call([sys.executable, str(HERE / "gen_dut.py")], cwd=ROOT)
    if rc != 0:
        return rc

    cmd = [sys.executable, str(ROOT / "test.py"), NAME, *args]
    print(f"[run] {' '.join(cmd)}")
    return subprocess.call(cmd, cwd=ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main())

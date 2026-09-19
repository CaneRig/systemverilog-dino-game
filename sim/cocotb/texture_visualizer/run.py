#!/usr/bin/env python3
"""Regenerate dut.sv / test.json / modules.json from the current RTL, then run
the test. Use this instead of calling test.py directly and you never have to
remember gen_dut.py.

    python3 sim/cocotb/texture_visualizer/run.py            # headless
    python3 sim/cocotb/texture_visualizer/run.py --gui      # pygame viewer
    python3 sim/cocotb/texture_visualizer/run.py -k test_reset -w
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
    if "--gui" in args:
        args.remove("--gui")
        env["TEX_GUI"] = "1"

    print(f"[run] regenerating {NAME} from RTL")
    if subprocess.call([sys.executable, str(HERE / "gen_dut.py")], cwd=ROOT) != 0:
        return 1

    cmd = [sys.executable, str(ROOT / "test.py"), NAME, *args]
    print(f"[run] {' '.join(cmd)}")
    return subprocess.call(cmd, cwd=ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main())
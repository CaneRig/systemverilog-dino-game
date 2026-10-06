#!/usr/bin/env python3
"""Run the audio test.

    python sim/cocotb/audio_visualizer/run.py             # pygame player
    python sim/cocotb/audio_visualizer/run.py --no-gui     # headless regression
    python sim/cocotb/audio_visualizer/run.py --no-gui -k test_square_matches_model

Any other argument goes to test.py. `python test.py audio_visualizer` opens the player too;
AU_GUI=0 (or run.py --no-gui) runs the headless tests instead.
"""

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[2]


def main() -> int:
    args = sys.argv[1:]
    env = dict(os.environ)
    if "--no-gui" in args:
        args.remove("--no-gui")
        env["AU_GUI"] = "0"
    else:
        env.setdefault("AU_GUI", "1")
    cmd = [sys.executable, str(ROOT / "test.py"), HERE.name, *args]
    print(f"[run] {' '.join(cmd)}")
    return subprocess.call(cmd, cwd=ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main())

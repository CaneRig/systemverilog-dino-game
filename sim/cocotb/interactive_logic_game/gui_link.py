"""Parent-side handle for the GUI child process.

The simulator's embedded Python cannot host a window (wrong thread, and often a
different interpreter build than the one with pygame installed), so the GUI runs
as a real subprocess and we exchange one JSON line per frame.
"""

import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).parent


def find_interpreter() -> str:
    """Locate a real CPython to run the GUI with.

    Inside a simulator, sys.executable often points at `vvp` or the Verilator
    model binary rather than an interpreter, so it cannot be trusted. GUI_PYTHON
    overrides everything, which is the escape hatch when pygame lives in a
    virtualenv the simulator did not inherit.
    """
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
        "no Python interpreter found to run the GUI process. sys.executable is "
        f"{sys.executable!r} (the simulator binary, not an interpreter). Set "
        "GUI_PYTHON to the interpreter that has pygame installed."
    )


class GuiClosed(Exception):
    """Raised when the GUI process has gone away or the user asked to quit."""


class GuiLink:
    """Spawn gui_proc.py and exchange a frame per call to `exchange`."""

    def __init__(self, log=None, timeout: float = 30.0):
        self._log = log
        self._timeout = timeout
        self.closed = False
        self.frames = 0

        interpreter = find_interpreter()
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            [str(HERE), env.get("PYTHONPATH", "")]
        ).rstrip(os.pathsep)
        env["PYTHONUNBUFFERED"] = "1"
        # cocotb sets these for the embedded interpreter; they would drag the
        # child back into the simulator's world.
        for stale in ("LD_PRELOAD", "PYTHONHOME"):
            env.pop(stale, None)

        if log:
            log.info("launching GUI process: %s %s", interpreter, HERE / "gui_proc.py")

        self._proc = subprocess.Popen(
            [interpreter, str(HERE / "gui_proc.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(HERE),
            env=env,
            text=True,
            bufsize=1,
        )

        # Forward the child's stderr into the simulation log as it arrives, so
        # a pygame failure shows up in run.log instead of vanishing.
        self._stderr_tail = []
        threading.Thread(target=self._pump_stderr, daemon=True).start()

    def _pump_stderr(self):
        for line in self._proc.stderr:
            line = line.rstrip()
            if not line:
                continue
            self._stderr_tail.append(line)
            del self._stderr_tail[:-20]
            if self._log:
                self._log.info(line)

    def _fail(self, what: str):
        self.close()
        tail = "\n  ".join(self._stderr_tail[-10:]) or "(no output)"
        raise GuiClosed(f"{what}. Last output from the GUI process:\n  {tail}")

    def exchange(self, raw_frame: dict) -> dict:
        """Send one frame, block until the GUI replies with its key state."""
        if self.closed:
            raise GuiClosed("GUI process already closed")

        if self._proc.poll() is not None:
            self._fail(f"GUI process exited with code {self._proc.returncode}")

        try:
            self._proc.stdin.write(json.dumps({"frame": raw_frame}) + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            self._fail("GUI process closed its input")

        line = self._proc.stdout.readline()
        if not line:
            self._fail("GUI process stopped responding")

        try:
            reply = json.loads(line)
        except json.JSONDecodeError:
            self._fail(f"unparseable reply from the GUI process: {line!r}")

        self.frames += 1
        if reply.get("quit"):
            raise GuiClosed("window closed by the user")
        return reply

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self._proc.poll() is None:
                self._proc.stdin.write(json.dumps({"bye": 1}) + "\n")
                self._proc.stdin.flush()
                self._proc.wait(timeout=5)
        except Exception:                       # noqa: BLE001
            pass
        finally:
            if self._proc.poll() is None:
                self._proc.kill()
            for stream in (self._proc.stdin, self._proc.stdout, self._proc.stderr):
                try:
                    stream.close()
                except Exception:               # noqa: BLE001
                    pass

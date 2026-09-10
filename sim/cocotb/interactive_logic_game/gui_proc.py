"""GUI child process for the game_logic interactive testbench.

Runs as its own OS process, launched by gui_link.GuiLink. It owns pygame
completely: the window is created on this process's main thread, which is what
SDL (and Cocoa on macOS) requires and what the simulator's embedded Python
cannot offer, since cocotb runs testcases on the scheduler thread.

Protocol -- newline-delimited JSON, strict request/response lockstep:

    parent -> child   {"frame": <raw_snapshot dict>}      draw this
                      {"bye": 1}                          shut down
    child  -> parent  {"jump":0/1, "duck":0/1, "pause":0/1,
                       "reset":0/1, "quit":0/1}

Protocol lines go out on a private duplicate of fd 1 taken before pygame is
imported; fd 1 itself is redirected to stderr so a library banner or a stray
print() cannot corrupt the stream. Everything human-readable lands on stderr,
which the parent forwards into run.log.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

# pygame prints a banner to stdout on import, and any stray print() in a
# library would corrupt the protocol the same way. Take a private duplicate of
# fd 1 for the protocol, then point fd 1 at stderr so nothing else can reach
# the parent's reader.
_PROTOCOL = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)
sys.stdout = sys.stderr

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")


def log(msg):
    print(f"[gui] {msg}", file=sys.stderr, flush=True)


def send(obj):
    _PROTOCOL.write(json.dumps(obj) + "\n")
    _PROTOCOL.flush()


def main() -> int:
    try:
        from decode import decode_snapshot
        from gui import GameView
    except Exception as exc:                    # noqa: BLE001
        log(f"import failed: {exc!r}")
        return 2

    try:
        view = GameView()
    except Exception as exc:                    # noqa: BLE001
        log(f"could not open the window: {exc}")
        return 3

    log("window is up")
    fps = 60
    status = 0

    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                log(f"bad message from the simulator: {exc}")
                status = 4
                break

            if "bye" in msg:
                break

            alive = view.poll()
            try:
                view.draw(decode_snapshot(msg["frame"]))
            except Exception as exc:            # noqa: BLE001
                import traceback
                log(f"draw failed: {exc!r} {'\n'.join(traceback.format_exception(exc))}")
                log(f'Frame: {decode_snapshot(msg["frame"])}')
                for slot, obs in enumerate(decode_snapshot(msg["frame"])["obstacles"]):
                    w, h = obs.size
                    log(f'{obs.x_px}, {obs.y_px}, {w}, {h}')

                status = 5
                break
            view.tick_realtime(fps)

            reply = {
                "jump": int(view.jump),
                "duck": int(view.duck),
                "pause": int(view.pause),
                "reset": int(view.reset),
                "quit": int(not alive),
            }
            send(reply)

            if not alive:
                break
    except (BrokenPipeError, KeyboardInterrupt):
        pass
    finally:
        view.close()
        _PROTOCOL.close()

    log(f"exiting after {view.frame} frames")
    return status


if __name__ == "__main__":
    sys.exit(main())

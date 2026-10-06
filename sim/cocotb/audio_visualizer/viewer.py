"""pygame player for the audio test (spawned by testbench.py, talks JSON lines on stdin/stdout).

Pick a mode, toggle the sounds / signals you want, press SPACE: the testbench renders them
in the simulator (the signal generators or the sound_generator / game_audio blocks), and
the result is played and drawn (waveform and amplitude spectrum up to MAX_FREQ_SHOW).

  Tab / F1 F2 F3   mode: signals | sound_generator | game_audio  (or click the tab)
  1 .. 6           toggle the buttons (or click them)
  space            render the selection and play it
  r                replay the last rendering
  up / down        duration of a signals rendering, +-0.1 s (sounds use their own length)
  - / =            playback gain
  q / Esc          quit

  protocol  in : {"type":"modes","modes":[{name,items:[[key,label]]}],"fs":Hz,"amplitude":int}
                 {"type":"audio","mode":m,"sel":[keys],"fs":Hz,"samples":[int]}
            out: {"cmd":"render","mode":m,"sel":[keys],"seconds":s}   {"cmd":"quit"}
"""

import json
import os
import sys

# pygame writes to stdout on import, which would corrupt the protocol: keep a private
# duplicate of fd 1 for it and point fd 1 at stderr.
_PROTOCOL = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)
sys.stdout = sys.stderr

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np  # noqa: E402
import pygame  # noqa: E402

MAX_FREQ_SHOW = 5000
W, H = 1100, 720
BG, PANEL = (24, 24, 28), (34, 34, 40)
TEXT, DIM = (225, 225, 230), (140, 140, 150)
ACCENT, ON, OFF = (90, 170, 255), (60, 160, 90), (60, 60, 70)
WAVE, SPEC = (120, 220, 140), (255, 190, 90)


def recv():
    line = sys.stdin.readline()
    return json.loads(line) if line else None


def send(obj: dict) -> None:
    _PROTOCOL.write(json.dumps(obj) + "\n")
    _PROTOCOL.flush()


def main() -> None:
    first = recv()
    if not first or first.get("type") != "modes":
        return
    modes, fs, amp = first["modes"], first["fs"], first["amplitude"]

    pygame.init()
    scr = pygame.display.set_mode((W, H))
    pygame.display.set_caption("audio player")
    font = pygame.font.SysFont("consolas,dejavusansmono,monospace", 14)
    big = pygame.font.SysFont("consolas,dejavusansmono,monospace", 16, bold=True)
    clock = pygame.time.Clock()

    try:
        pygame.mixer.init(frequency=fs, size=-16, channels=1)
        mixer_ok = True
        print(f"audio device: {pygame.mixer.get_init()} (samples are {fs} Hz, resampled if different)")
    except pygame.error as exc:
        print(f"no audio output: {exc}")
        mixer_ok = False

    mode = 0
    sel = [set() for _ in modes]                 # toggled item keys per mode
    seconds, gain = 0.5, 2.0
    result = None                                # last {"mode", "sel", "samples"}
    status = "toggle something, then press space"
    buttons: list[tuple[pygame.Rect, int]] = []  # (rect, item index)
    tabs: list[pygame.Rect] = []

    def text(s, x, y, color=TEXT, f=font):
        scr.blit(f.render(s, True, color), (x, y))

    def play(samples):
        if not mixer_ok or not len(samples):
            return
        # The device may not run at `fs` (SDL picks e.g. 44100 / 48000 and does not convert a
        # raw buffer), which would play it too fast and too high: resample to the real rate.
        rate, _, channels = pygame.mixer.get_init()
        x = np.asarray(samples, dtype=np.float64) * gain
        if rate != fs:
            n = int(round(len(x) * rate / fs))
            x = np.interp(np.arange(n) * fs / rate, np.arange(len(x)), x)
        x = np.clip(x, -32768, 32767).astype(np.int16)
        if channels > 1:
            x = np.repeat(x[:, None], channels, axis=1)
        pygame.mixer.stop()
        pygame.mixer.Sound(buffer=x.tobytes()).play()

    def render():
        nonlocal result, status
        items = modes[mode]["items"]
        keys = [k for k, _ in items if k in sel[mode]]
        if not keys:
            status = "nothing selected"
            return
        status = f"rendering {', '.join(keys)} ... (the simulator is running)"
        draw()
        pygame.display.flip()
        send({"cmd": "render", "mode": modes[mode]["name"], "sel": keys, "seconds": round(seconds, 3)})
        while True:
            msg = recv()
            if msg is None:
                raise SystemExit
            if msg.get("type") == "audio":
                break
        result = msg
        status = f"played {', '.join(keys)}"
        play(msg["samples"])

    def draw_plots(rect, samples):
        pygame.draw.rect(scr, PANEL, rect)
        x = np.asarray(samples, dtype=np.float64)
        top = pygame.Rect(rect.x, rect.y, rect.w, rect.h // 2 - 4)
        bot = pygame.Rect(rect.x, rect.y + rect.h // 2 + 4, rect.w, rect.h // 2 - 4)
        if not len(x):
            return
        # waveform: min / max per pixel column
        text("waveform", top.x + 6, top.y + 4, DIM)
        peak = max(float(np.abs(x).max()), float(amp))
        mid = top.centery
        cols = np.array_split(x, top.w)
        for i, c in enumerate(cols):
            if len(c):
                y0 = mid - int(c.max() / peak * (top.h / 2 - 8))
                y1 = mid - int(c.min() / peak * (top.h / 2 - 8))
                pygame.draw.line(scr, WAVE, (top.x + i, y0), (top.x + i, max(y0, y1)))
        pygame.draw.line(scr, DIM, (top.x, mid), (top.right, mid))
        text(f"{len(x) / fs:.2f} s", top.right - 70, top.y + 4, DIM)
        # amplitude spectrum, 0 .. MAX_FREQ_SHOW
        text(f"amplitude spectrum, 0 .. {MAX_FREQ_SHOW} Hz", bot.x + 6, bot.y + 4, DIM)
        spec = np.abs(np.fft.rfft(x)) / len(x)
        freq = np.fft.rfftfreq(len(x), 1 / fs)
        m = freq <= MAX_FREQ_SHOW
        spec, freq = spec[m], freq[m]
        smax = max(float(spec.max()), 1e-9)
        base = bot.bottom - 18
        pts = [(bot.x + int(f / MAX_FREQ_SHOW * (bot.w - 1)), base - int(s / smax * (bot.h - 40)))
               for f, s in zip(freq, spec)]
        if len(pts) > 1:
            pygame.draw.lines(scr, SPEC, False, pts)
        for hz in range(0, MAX_FREQ_SHOW + 1, 500):
            px = bot.x + int(hz / MAX_FREQ_SHOW * (bot.w - 1))
            pygame.draw.line(scr, DIM, (px, base), (px, base + 4))
            if hz % 1000 == 0:
                text(str(hz), px - 12, base + 5, DIM)
        pk = int(freq[int(np.argmax(spec[1:])) + 1]) if len(spec) > 1 else 0
        text(f"strongest: {pk} Hz   peak sample {int(np.abs(x).max())}", bot.right - 330, bot.y + 4, DIM)

    def draw():
        nonlocal buttons, tabs
        scr.fill(BG)
        tabs, buttons = [], []
        x = 10
        for i, m in enumerate(modes):
            label = f"F{i + 1} {m['name']}"
            r = pygame.Rect(x, 10, 190, 28)
            pygame.draw.rect(scr, ACCENT if i == mode else OFF, r, border_radius=4)
            text(label, r.x + 10, r.y + 6, (10, 10, 14) if i == mode else TEXT, big)
            tabs.append(r)
            x += 200
        items = modes[mode]["items"]
        for i, (key, label) in enumerate(items):
            r = pygame.Rect(10 + (i % 6) * 175, 50 + (i // 6) * 40, 165, 32)
            on = key in sel[mode]
            pygame.draw.rect(scr, ON if on else OFF, r, border_radius=4)
            text(f"{i + 1}  {'[x]' if on else '[ ]'} {label}", r.x + 8, r.y + 8)
            buttons.append((r, i))
        info_y = 50 + ((len(items) - 1) // 6 + 1) * 40 + 4
        text(f"signals duration {seconds:.1f} s (up/down; sounds play their own length)    gain x{gain:g} (- / =)    fs {fs} Hz    "
             f"{'audio on' if mixer_ok else 'NO AUDIO DEVICE'}", 10, info_y, DIM)
        text(status, 10, info_y + 20, TEXT)
        area = pygame.Rect(10, info_y + 50, W - 20, H - info_y - 110)
        if result is not None:
            draw_plots(area, result["samples"])
            text(f"last: {result['mode']}  [{', '.join(result['sel'])}]", 10, area.bottom + 6, DIM)
        else:
            pygame.draw.rect(scr, PANEL, area)
        text("space play   r replay   tab/F1-F3 mode   1-6 toggle   q quit", 10, H - 24, DIM)

    running = True
    while running:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for i, r in enumerate(tabs):
                    if r.collidepoint(ev.pos):
                        mode = i
                for r, i in buttons:
                    if r.collidepoint(ev.pos):
                        k = modes[mode]["items"][i][0]
                        sel[mode] ^= {k}
            elif ev.type == pygame.KEYDOWN:
                k = ev.key
                if k in (pygame.K_q, pygame.K_ESCAPE):
                    running = False
                elif k == pygame.K_TAB:
                    mode = (mode + 1) % len(modes)
                elif pygame.K_F1 <= k < pygame.K_F1 + len(modes):
                    mode = k - pygame.K_F1
                elif pygame.K_1 <= k <= pygame.K_9:
                    i = k - pygame.K_1
                    items = modes[mode]["items"]
                    if i < len(items):
                        sel[mode] ^= {items[i][0]}
                elif k == pygame.K_SPACE:
                    render()
                elif k == pygame.K_r and result is not None:
                    play(result["samples"])
                    status = "replayed"
                elif k == pygame.K_UP:
                    seconds = min(2.0, round(seconds + 0.1, 1))
                elif k == pygame.K_DOWN:
                    seconds = max(0.1, round(seconds - 0.1, 1))
                elif k == pygame.K_MINUS:
                    gain = max(0.25, gain / 1.25)
                elif k in (pygame.K_EQUALS, pygame.K_PLUS):
                    gain = min(16.0, gain * 1.25)
        draw()
        pygame.display.flip()
        clock.tick(30)

    send({"cmd": "quit"})
    pygame.quit()


if __name__ == "__main__":
    main()

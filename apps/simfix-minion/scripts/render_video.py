"""Render a `script` terminal recording (typescript + timing) into an MP4, no screen recorder needed.

    python3 render_video.py typescript.txt timing.txt demo.mp4 [--max-seconds 280]

Long waits (model calls) are shortened so the video stays under the 5 minute limit; lines that
start with "## " are kept as a caption bar at the top. Needs Pillow and ffmpeg.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1280, 720, 8
FONT_PATHS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
              "/usr/share/fonts/TTF/DejaVuSansMono.ttf", "DejaVuSansMono.ttf", "consola.ttf", "Menlo.ttc"]
COLORS = {None: (220, 220, 220), "32": (110, 220, 120), "36": (90, 200, 230), "31": (240, 110, 110),
          "33": (230, 200, 90)}
BG, BAR = (18, 20, 26), (36, 40, 52)
CSI = re.compile(rb"\x1b\[([0-9;?]*)([A-Za-z])")


def load_font(size):
    for p in FONT_PATHS:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def read_events(ts_path, timing_path):
    data = open(ts_path, "rb").read()
    events = []
    for line in open(timing_path, encoding="utf-8", errors="replace"):
        parts = line.split()
        if not parts:
            continue
        if parts[0].isalpha():          # advanced format: "O 0.5 12"
            if parts[0] != "O" or len(parts) < 3:
                continue
            delay, n = float(parts[1]), int(parts[2])
        else:                            # classic format: "0.5 12"
            delay, n = float(parts[0]), int(parts[1])
        events.append((delay, n))
    total = sum(n for _, n in events)
    start = 0
    if data.startswith(b"Script started") and len(data) - total > 0:
        start = data.index(b"\n") + 1
    out, pos = [], start
    for delay, n in events:
        out.append((delay, data[pos:pos + n]))
        pos += n
    return out


class Term:
    def __init__(self, cols):
        self.cols = cols
        self.lines = [[]]          # list of [char, color]
        self.col = 0
        self.color = None
        self.caption = ""

    def feed(self, chunk: bytes):
        i = 0
        text = chunk
        while i < len(text):
            m = CSI.match(text, i)
            if m:
                args, cmd = m.group(1).decode(), m.group(2).decode()
                if cmd == "m":
                    codes = [c for c in args.split(";") if c]
                    if not codes or "0" in codes:
                        self.color = None
                    for c in codes:
                        if c in COLORS:
                            self.color = c
                elif cmd == "K":
                    del self.lines[-1][self.col:]
                i = m.end()
                continue
            b = text[i:i + 1]
            if b == b"\x1b":
                i += 2
                continue
            ch = b.decode("latin-1")
            # decode UTF-8 multibyte properly
            if text[i] >= 0x80:
                for ln in (4, 3, 2):
                    try:
                        ch = text[i:i + ln].decode("utf-8")
                        b = text[i:i + ln]
                        break
                    except UnicodeDecodeError:
                        continue
            i += len(b)
            if ch == "\n":
                self._end_line()
            elif ch == "\r":
                self.col = 0
            elif ch == "\b":
                self.col = max(0, self.col - 1)
            elif ch == "\t":
                for _ in range(4 - self.col % 4):
                    self._put(" ")
            elif ch >= " ":
                self._put(ch)

    def _put(self, ch):
        line = self.lines[-1]
        if self.col >= self.cols:
            self._end_line(wrap=True)
            line = self.lines[-1]
        if self.col < len(line):
            line[self.col] = [ch, self.color]
        else:
            line.append([ch, self.color])
        self.col += 1

    def _end_line(self, wrap=False):
        line = self.lines[-1]
        s = "".join(c for c, _ in line)
        if not wrap and s.startswith("## ") and line[0][1] == "36":   # demo.sh captions are cyan
            self.caption = s[3:]
        self.lines.append([])
        self.col = 0
        if len(self.lines) > 400:
            self.lines = self.lines[-200:]


def render(term, font, rows, cw, lh, cap_font):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    top = 0
    if term.caption:
        d.rectangle([0, 0, W, 52], fill=BAR)
        d.text((20, 14), term.caption[:110], font=cap_font, fill=(255, 255, 255))
        top = 60
    y = top + 4
    for line in term.lines[-rows:]:
        x = 16
        for ch, col in line:
            d.text((x, y), ch, font=font, fill=COLORS.get(col, COLORS[None]))
            x += cw
        y += lh
    return img.tobytes()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("typescript")
    ap.add_argument("timing")
    ap.add_argument("out")
    ap.add_argument("--max-seconds", type=float, default=280)
    ap.add_argument("--cap-delay", type=float, default=1.5, help="longest single pause kept, seconds")
    a = ap.parse_args(argv)
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found (sudo apt install ffmpeg)")
    events = read_events(a.typescript, a.timing)
    delays = [min(d, a.cap_delay) for d, _ in events]
    total = sum(delays) + 4
    scale = min(1.0, a.max_seconds / total)
    font, cap_font = load_font(17), load_font(20)
    cw = int(round(font.getlength("M")))
    lh = 22
    cols = (W - 32) // cw
    term = Term(cols)
    rows = (H - 70) // lh
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
                           "-pix_fmt", "yuv420p", "-crf", "23", a.out], stdin=subprocess.PIPE)
    t, frame_t, frames = 0.0, 0.0, 0
    cur = render(term, font, rows, cw, lh, cap_font)
    for (_, chunk), dl in zip(events, delays):
        t += dl * scale
        while frame_t < t:
            ff.stdin.write(cur)
            frame_t += 1 / FPS
            frames += 1
        term.feed(chunk)
        cur = render(term, font, rows, cw, lh, cap_font)
    for _ in range(FPS * 4):
        ff.stdin.write(cur)
        frames += 1
    ff.stdin.close()
    ff.wait()
    print(f"wrote {a.out}: {frames / FPS:.0f} s")


if __name__ == "__main__":
    main()

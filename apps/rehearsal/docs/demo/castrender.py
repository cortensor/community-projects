"""Render terminal recordings (from castrec.py) and title cards into an MP4, with captions.

    python docs/demo/castrender.py docs/demo/storyboard.json docs/demo/rehearsal-demo.mp4

Only the waits are shortened: a pause longer than the scene's `max_idle` seconds (model calls take minutes
on a free tier) is cut to `max_idle`. A clock in the corner shows the recording's real elapsed time, so the
cut is visible. Captions are added on top; a caption with `hold` pauses the recording while it is read.
Needs Pillow and ffmpeg. The terminal emulation is minimal: enough for Rich's append-only colour output.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
FPS = 15
BG, FG, PANEL, ACCENT = (13, 17, 23), (230, 237, 243), (22, 27, 34), (88, 166, 255)
ANSI = {30: (72, 79, 88), 31: (255, 123, 114), 32: (63, 185, 80), 33: (210, 153, 34), 34: (88, 166, 255),
        35: (188, 140, 255), 36: (57, 197, 207), 37: (177, 186, 196),
        90: (110, 118, 129), 91: (255, 161, 152), 92: (86, 211, 100), 93: (227, 179, 65), 94: (121, 192, 255),
        95: (210, 168, 255), 96: (86, 212, 221), 97: (240, 246, 252)}
MENLO = "/System/Library/Fonts/Menlo.ttc"
FALLBACKS = ["/System/Library/Fonts/SFNSMono.ttf", "/System/Library/Fonts/Apple Symbols.ttf",
             "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"]
SANS = "/System/Library/Fonts/Helvetica.ttc"
PLAIN = (None, False, False)


def _xterm256(n: int) -> tuple[int, int, int]:
    if n < 16:
        return ANSI[(30 + n) if n < 8 else (90 + n - 8)]
    if n < 232:
        n -= 16
        steps = [0, 95, 135, 175, 215, 255]
        return steps[n // 36], steps[(n // 6) % 6], steps[n % 6]
    v = 8 + (n - 232) * 10
    return v, v, v


class Term:
    """Just enough of a terminal for Rich output: text, colours, bold/dim, CR/LF, erase-line, wrapping."""

    def __init__(self, cols: int, rows: int) -> None:
        self.cols, self.rows = cols, rows
        self.lines: list[list[tuple[str, tuple]]] = [[]]
        self.col = 0
        self.style = PLAIN
        self.pending = ""

    def feed(self, data: str) -> None:
        data = self.pending + data
        self.pending = ""
        i = 0
        while i < len(data):
            ch = data[i]
            if ch == "\x1b":
                m = re.match(r"\x1b\[([0-9;?]*)([A-Za-z])", data[i:])
                if not m:
                    if len(data) - i < 16:
                        self.pending = data[i:]
                        return
                    i += 1
                    continue
                self._csi(m.group(1), m.group(2))
                i += m.end()
                continue
            if ch == "\r":
                self.col = 0
            elif ch == "\n":
                self.lines.append([])
                self.col = 0
            elif ch == "\b":
                self.col = max(0, self.col - 1)
            elif ch >= " ":
                if self.col >= self.cols:
                    self.lines.append([])
                    self.col = 0
                line = self.lines[-1]
                while len(line) < self.col:
                    line.append((" ", PLAIN))
                cell = (ch, self.style)
                if self.col < len(line):
                    line[self.col] = cell
                else:
                    line.append(cell)
                self.col += 1
            i += 1

    def _csi(self, params: str, final: str) -> None:
        if final == "m":
            nums = [int(p) if p else 0 for p in params.split(";")] if params else [0]
            colour, bold, dim = self.style
            k = 0
            while k < len(nums):
                n = nums[k]
                if n == 0:
                    colour, bold, dim = None, False, False
                elif n == 1:
                    bold = True
                elif n == 2:
                    dim = True
                elif n == 22:
                    bold = dim = False
                elif n == 39:
                    colour = None
                elif 30 <= n <= 37 or 90 <= n <= 97:
                    colour = ANSI[n]
                elif n == 38 and k + 2 < len(nums) and nums[k + 1] == 5:
                    colour = _xterm256(nums[k + 2])
                    k += 2
                elif n == 38 and k + 4 < len(nums) and nums[k + 1] == 2:
                    colour = tuple(nums[k + 2:k + 5])
                    k += 4
                k += 1
            self.style = (colour, bold, dim)
        elif final == "K":
            del self.lines[-1][self.col:]
        elif final == "G":
            self.col = max(0, int(params or 1) - 1)

    def screen(self) -> tuple[tuple[tuple[str, tuple], ...], ...]:
        return tuple(tuple(line) for line in self.lines[-self.rows:])


class Fonts:
    def __init__(self, size: int) -> None:
        self.reg = ImageFont.truetype(MENLO, size, index=0)
        self.bold = ImageFont.truetype(MENLO, size, index=1)
        self.fallbacks = [ImageFont.truetype(f, size) for f in FALLBACKS if Path(f).exists()]
        self.cw = self.reg.getlength("M")
        self._cache: dict[tuple[str, bool], ImageFont.FreeTypeFont] = {}

    @staticmethod
    def _glyph(font: ImageFont.FreeTypeFont, ch: str) -> bytes:
        im = Image.new("L", (96, 96), 0)
        ImageDraw.Draw(im).text((8, 8), ch, font=font, fill=255)
        return im.tobytes()

    @classmethod
    def _has(cls, font: ImageFont.FreeTypeFont, ch: str) -> bool:
        """Does the font draw this character, rather than its 'missing glyph' box?"""
        return cls._glyph(font, ch) != cls._glyph(font, "\U000F0000")

    def for_char(self, ch: str, bold: bool) -> ImageFont.FreeTypeFont:
        key = (ch, bold)
        if key not in self._cache:
            base = self.bold if bold else self.reg
            font = base
            if ord(ch) > 0x7F and not self._has(base, ch):
                font = next((f for f in self.fallbacks if self._has(f, ch)), base)
            self._cache[key] = font
        return self._cache[key]


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> list[str]:
    out: list[str] = []
    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            trial = (line + " " + word).strip()
            if draw.textlength(trial, font=font) <= width:
                line = trial
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


def draw_terminal(screen, fonts: Fonts, line_height: int, caption: str, clock: str, title: str) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 44], fill=PANEL)
    for k, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
        d.ellipse([20 + k * 26, 14, 36 + k * 26, 30], fill=c)
    small = ImageFont.truetype(SANS, 22)
    d.text((110, 10), title, font=small, fill=(139, 148, 158))
    if clock:
        tw = d.textlength(clock, font=small)
        d.text((W - tw - 24, 10), clock, font=small, fill=(227, 179, 65))
    x0, y0 = 28, 58
    for r, line in enumerate(screen):
        y = y0 + r * line_height
        for c, (ch, (colour, bold, dim)) in enumerate(line):
            if ch == " ":
                continue
            fill = colour or FG
            if dim:
                fill = tuple(int(a * 0.55 + b * 0.45) for a, b in zip(fill, BG))
            d.text((x0 + c * fonts.cw, y), ch, font=fonts.for_char(ch, bold), fill=fill)
    if caption:
        cap = ImageFont.truetype(SANS, 36)
        lines = _wrap(d, caption, cap, W - 200)
        top = H - 34 - 48 * len(lines)
        d.rectangle([0, top - 24, W, H], fill=(6, 8, 12))
        d.line([0, top - 24, W, top - 24], fill=ACCENT, width=3)
        for k, text in enumerate(lines):
            tw = d.textlength(text, font=cap)
            d.text(((W - tw) / 2, top + k * 48), text, font=cap, fill=FG)
    return img


def draw_card(title: str, lines: list[str], footer: str = "") -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    big = ImageFont.truetype(SANS, 76, index=1)
    mid = ImageFont.truetype(SANS, 40)
    small = ImageFont.truetype(SANS, 30)
    body = [ln for text in lines for ln in (_wrap(d, text, mid, W - 300) if text else [""])]
    total = 140 + len(body) * 60
    y = (H - total) / 2 - 30
    tw = d.textlength(title, font=big)
    d.text(((W - tw) / 2, y), title, font=big, fill=FG)
    d.line([(W - 220) / 2, y + 104, (W + 220) / 2, y + 104], fill=ACCENT, width=4)
    for k, text in enumerate(body):
        tw = d.textlength(text, font=mid)
        d.text(((W - tw) / 2, y + 140 + k * 60), text, font=mid, fill=(201, 209, 217))
    if footer:
        tw = d.textlength(footer, font=small)
        d.text(((W - tw) / 2, H - 90), footer, font=small, fill=(139, 148, 158))
    return img


def load_cast(path: Path) -> tuple[dict, list[tuple[float, str]]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    header = json.loads(lines[0])
    events = [(float(e[0]), e[2]) for e in (json.loads(x) for x in lines[1:]) if e[1] == "o"]
    return header, events


def _clock(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"real time {m:02d}:{s:02d}"


def plan_scene(scene: dict, base: Path) -> list[tuple[tuple, float]]:
    """(frame state, seconds) pairs for one recorded scene; frames are drawn later, after merging."""
    header, events = load_cast(base / scene["file"])
    term = Term(header["width"], scene.get("rows", header["height"]))
    max_idle = scene.get("max_idle", 1.0)
    title = scene.get("title", header.get("title", ""))
    clock_on = scene.get("clock", True)
    moments = [(t, 0, "event", data) for t, data in events]
    moments += [(c["at"], 1, "caption", c) for c in scene.get("captions", [])]
    moments.sort(key=lambda m: (m[0], m[1]))
    caption = ""
    out: list[tuple[tuple, float]] = []

    def state(t: float) -> tuple:
        return ("term", term.screen(), caption, _clock(t) if clock_on else "", title)

    cur, cur_t = None, 0.0
    for t, _, kind, payload in moments:
        if cur is not None:
            out.append((cur, min(t - cur_t, max_idle)))
        if kind == "event":
            term.feed(payload)
        else:
            caption = payload["text"]
            if payload.get("hold"):
                out.append((state(t), payload["hold"]))
        cur, cur_t = state(t), t
    if cur is not None:
        if scene.get("end_caption"):
            caption = scene["end_caption"]
            cur = state(cur_t)
        out.append((cur, scene.get("hold", 4)))
    return out


def render(storyboard: Path, out: Path) -> None:
    board = json.loads(storyboard.read_text(encoding="utf-8"))
    base = storyboard.parent
    timeline: list[tuple[tuple, float, dict]] = []
    for scene in board["scenes"]:
        if scene["type"] == "card":
            st = ("card", scene["title"], tuple(scene.get("lines", [])), scene.get("footer", ""))
            timeline.append((st, scene.get("seconds", 5), scene))
        else:
            timeline += [(st, secs, scene) for st, secs in plan_scene(scene, base) if secs > 0]

    # Drop frames shorter than one video frame (their time goes to the next) and join identical neighbours.
    merged: list[list] = []
    carry = 0.0
    for st, secs, scene in timeline:
        secs += carry
        carry = 0.0
        if secs < 1 / FPS:
            carry = secs
            continue
        if merged and merged[-1][0] == st:
            merged[-1][1] += secs
        else:
            merged.append([st, secs, scene])
    if carry and merged:
        merged[-1][1] += carry

    frames_dir = Path(tempfile.mkdtemp(prefix="castrender-"))
    fonts_cache: dict[int, Fonts] = {}
    listing = frames_dir / "list.txt"
    with listing.open("w") as f:
        for n, (st, secs, scene) in enumerate(merged):
            if st[0] == "card":
                img = draw_card(st[1], list(st[2]), st[3])
            else:
                size = scene.get("font_size", 22)
                fonts = fonts_cache.setdefault(size, Fonts(size))
                img = draw_terminal(st[1], fonts, scene.get("line_height", 25), st[2], st[3], st[4])
            path = frames_dir / f"f{n:06d}.png"
            img.save(path, compress_level=1)
            f.write(f"file '{path}'\nduration {secs:.4f}\n")
        f.write(f"file '{frames_dir / f'f{len(merged) - 1:06d}.png'}'\n")
    total = sum(s for _, s, _ in merged)
    # `-t`: the concat list must name the last frame twice, and ffmpeg then holds that frame for its duration
    # again; without the cap, the closing card stayed on screen twice as long as the storyboard says.
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                    "-tune", "stillimage", "-movflags", "+faststart", "-t", f"{total:.3f}", str(out)], check=True)
    shutil.rmtree(frames_dir, ignore_errors=True)
    print(f"wrote {out}: {total:.0f} s, {len(merged)} distinct frames", file=sys.stderr)


if __name__ == "__main__":
    render(Path(sys.argv[1]), Path(sys.argv[2]))

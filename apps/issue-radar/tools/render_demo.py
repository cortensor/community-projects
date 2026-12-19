#!/usr/bin/env python3
"""Render the captured issue-radar demo into a clean 720p MP4.

Every terminal line comes from a real capture:
  - the run log (each line prefixed with the elapsed second it appeared)
  - the triage report the run wrote
  - the probe suite output
Model waits are compressed and labelled as such on screen; nothing else is
changed. Lines that arrived in one burst are revealed in reading order.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
FPS = 20
BG = (13, 17, 23)
BAR = (22, 27, 34)
FG = (201, 209, 217)
DIM = (110, 118, 129)
GREEN = (63, 185, 80)
BLUE = (88, 166, 255)
YELLOW = (210, 168, 70)
PURPLE = (188, 140, 255)
RED = (248, 81, 73)

MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _font_path(name: str) -> str:
    """DejaVu ships with the OS on Debian/Ubuntu, with matplotlib elsewhere.

    The recording host used the system copy; a reviewer running the same renderer
    on a machine without `fonts-dejavu-core` gets matplotlib's copy instead of an
    `OSError: cannot open resource`.
    """
    system = Path(MONO).parent / name
    if system.is_file():
        return str(system)
    try:
        import matplotlib
        mpl = Path(matplotlib.__file__).parent / "mpl-data" / "fonts" / "ttf" / name
        if mpl.is_file():
            return str(mpl)
    except ImportError:
        pass
    return str(system)

F_CODE = ImageFont.truetype(_font_path("DejaVuSansMono.ttf"), 17)
F_CODE_B = ImageFont.truetype(_font_path("DejaVuSansMono-Bold.ttf"), 17)
F_TITLE = ImageFont.truetype(_font_path("DejaVuSans-Bold.ttf"), 62)
F_H2 = ImageFont.truetype(_font_path("DejaVuSans-Bold.ttf"), 30)
F_SUB = ImageFont.truetype(_font_path("DejaVuSans.ttf"), 26)
F_SMALL = ImageFont.truetype(_font_path("DejaVuSansMono.ttf"), 15)
F_BADGE = ImageFont.truetype(_font_path("DejaVuSans-Bold.ttf"), 17)
F_WAIT = ImageFont.truetype(_font_path("DejaVuSans.ttf"), 17)


def wrap(text: str, cols: int) -> list[str]:
    text = text.rstrip("\n")
    if len(text) <= cols:
        return [text]
    out = []
    while len(text) > cols:
        cut = text.rfind(" ", 0, cols)
        if cut < cols // 2:
            cut = cols
        out.append(text[:cut])
        text = "    " + text[cut:].lstrip()
    out.append(text)
    return out


def wrap_block(text: str, cols: int) -> list[str]:
    return [piece for line in text.splitlines() for piece in wrap(line, cols)]


def color_for(line: str) -> tuple[int, int, int]:
    s = line.strip()
    if "HTTP 413" in s or s.startswith("Traceback"):
        return RED
    if s.startswith("==") or s.startswith("# "):
        return PURPLE
    if s.startswith("[issue-radar]") or s.startswith("[artifacts]"):
        return BLUE
    if s.startswith("|"):
        return YELLOW
    if s.startswith(">"):
        return GREEN
    if s.startswith("[P"):
        return GREEN
    return FG


class Screen:
    def __init__(self, title: str, prompt: str | None, badge: str | None):
        self.img = Image.new("RGB", (W, H), BG)
        self.d = ImageDraw.Draw(self.img)
        self.d.rectangle([0, 0, W, 44], fill=BAR)
        for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            self.d.ellipse([16 + i * 22, 16, 28 + i * 22, 28], fill=c)
        self.d.text((86, 13), title, font=F_SMALL, fill=DIM)
        if badge:
            tw = self.d.textlength(badge, font=F_BADGE)
            self.d.rounded_rectangle([W - tw - 40, 10, W - 12, 34], 6, fill=(33, 38, 45))
            self.d.text((W - tw - 26, 13), badge, font=F_BADGE, fill=GREEN)
        self.y = 66
        if prompt:
            self.d.text((34, self.y), prompt, font=F_CODE_B, fill=GREEN)
            self.y += 28
        self.max_lines = (H - self.y - 34) // 24

    def lines(self, lines):
        y = self.y
        for text, color in lines[-self.max_lines:]:
            self.d.text((34, y), text, font=F_CODE, fill=color)
            y += 24
        return y

    def cursor(self, y):
        self.d.rectangle([34, y + 3, 44, y + 21], fill=FG)

    def note(self, text: str):
        tw = self.d.textlength(text, font=F_WAIT)
        self.d.rounded_rectangle([W - tw - 52, H - 42, W - 20, H - 12], 6, fill=(30, 36, 44))
        self.d.text((W - tw - 36, H - 38), text, font=F_WAIT, fill=YELLOW)


def card(blocks) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    fonts = {"title": F_TITLE, "h0": F_H2, "sub": F_SUB, "mono": F_CODE}
    heights = [d.textbbox((0, 0), t, font=fonts[k])[3] for t, k, _ in blocks]
    total = sum(heights) + 18 * (len(blocks) - 1)
    y = (H - total) // 2
    for (text, kind, col), h in zip(blocks, heights):
        f = fonts[kind]
        w = d.textlength(text, font=f)
        d.text(((W - w) / 2, y), text, font=f, fill=col)
        y += h + 18
    return img


def main() -> int:
    log_path, report_path, probes_path, out_path, run_id = sys.argv[1:6]

    events: list[tuple[float, str]] = []
    for raw in Path(log_path).read_text(errors="replace").splitlines():
        m = re.match(r"^\s*([0-9.]+)\|\s?(.*)$", raw)
        if m:
            events.append((float(m.group(1)), m.group(2)))
    if not events:
        print("no timestamped lines", file=sys.stderr)
        return 2

    # compress the long model waits, keep the order, label the compression
    speed = 6.0
    cap_gap = 6.0
    flat: list[tuple[float, str]] = []
    prev_v = 0.0
    cursor = 0.0
    for i, (rt, text) in enumerate(events):
        if i:
            gap = (rt - events[i - 1][0]) / speed
            prev_v += min(gap, cap_gap)
        for piece in wrap(text, 106):
            line_v = max(prev_v, cursor)
            flat.append((line_v, piece))
            cursor = line_v + 0.55
    real_total = events[-1][0]

    title_s = 6.0
    run_s = flat[-1][0] + 3.5

    report_lines = [(ln, color_for(ln)) for ln in wrap_block(Path(report_path).read_text(), 104)]
    probe_lines = [(ln, color_for(ln)) for ln in wrap_block(Path(probes_path).read_text(), 104)]
    report_s = 24.0
    probes_s = 14.0
    end_s = 9.0

    t_run = title_s
    t_report = t_run + run_s
    t_probes = t_report + report_s
    t_end = t_probes + probes_s
    total_s = t_end + end_s
    frames = int(total_s * FPS)

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "-", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    shown: list[tuple[str, tuple[int, int, int]]] = []
    idx = 0
    for f in range(frames):
        t = f / FPS
        if t < t_run:
            img = card([
                ("Issue Radar", "title", FG),
                ("issue triage and release notes on the OpenMinion 0.1 SDK", "sub", BLUE),
                ("", "sub", FG),
                ("Cortensor Hackathon #5  ·  real run, recorded 2026-12-02, no API key", "sub", DIM),
                ("probes re-run 2026-12-19 on openminion 0.1.27  ·  38 tests, 3 open defects", "sub", DIM),
                ("unedited capture, including the free tier's 16k prompt cap", "sub", DIM),
            ])
        elif t < t_report:
            rt = t - t_run
            while idx < len(flat) and flat[idx][0] <= rt:
                shown.append((flat[idx][1], color_for(flat[idx][1])))
                idx += 1
            sc = Screen("user@hk:~/issue-radar", "$ ./scripts/demo.sh --limit 1",
                        "real run · model waits compressed")
            y = sc.lines(shown)
            sc.cursor(y)
            if idx < len(flat) and (flat[idx][0] - rt) > 0.9:
                sc.note("model turn in flight · free tier: one reply / 45 s")
            img = sc.img
        elif t < t_probes:
            rt = (t - t_report) / report_s
            budget = int(4 + rt * (len(report_lines) + 4))
            sc = Screen(f"artifacts/triage-{run_id}.md", "less artifacts/triage-*.md", "the report")
            sc.lines(report_lines[:budget])
            img = sc.img
        elif t < t_end:
            rt = (t - t_probes) / probes_s
            budget = int(2 + rt * (len(probe_lines) + 2))
            sc = Screen("probes/run_probes.py", "$ make probes", "10 probes · openminion 0.1.27 · 2026-12-19")
            sc.lines(probe_lines[:budget])
            img = sc.img
        else:
            img = card([
                ("Everything here is reproducible", "h0", FG),
                ("", "sub", FG),
                ("github.com/hhddyhiid/issue-radar", "mono", BLUE),
                ("pytest: 38 offline tests      probes: 3 open defects on 0.1.27", "mono", DIM),
                ("docs/BUILDING_BLOCKS_TESTED.md  ·  docs/WHAT_WE_LEARNED.md", "mono", DIM),
                ("make demo   (no API key, no account)", "mono", GREEN),
            ])
        proc.stdin.write(img.tobytes())

    proc.stdin.close()
    proc.wait()
    print(f"wrote {out_path} {total_s:.1f}s {frames}f real={real_total:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

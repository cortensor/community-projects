#!/usr/bin/env python3
"""Render a recorded terminal log into a demo MP4.

Input: a plain-text log whose lines are prefixed with elapsed seconds,
e.g. ``[12.3] [brief-agent] ...`` (produced while the real run executed).
Output: 1280x720 H.264 MP4 replaying the lines on a terminal-style screen.
Long waits are compressed; a caption on every frame says so honestly.
This renders the actual recorded output — nothing is re-typed or invented.
"""

from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
BG = (13, 17, 23)
FG = (201, 209, 217)
ACCENT = (88, 166, 255)
GREEN = (63, 185, 80)
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT = ImageFont.truetype(FONT_PATH, 19)
FONT_SMALL = ImageFont.truetype(FONT_PATH, 16)
LINE_H = 26
MAX_LINES = 22
WRAP = 104


def parse_log(path: Path) -> list[tuple[float, str]]:
    entries = []
    for raw in path.read_text(errors="replace").splitlines():
        m = re.match(r"\[(\d+(?:\.\d+)?)\]\s?(.*)", raw)
        if m:
            entries.append((float(m.group(1)), m.group(2)))
        elif entries:
            entries.append((entries[-1][0] + 2.0, raw))
        else:
            entries.append((0.0, raw))
    return entries


def wrap_lines(text: str) -> list[str]:
    if not text.strip():
        return [""]
    return textwrap.wrap(
        text, width=WRAP, subsequent_indent="    ",
        break_long_words=False, break_on_hyphens=False,
    ) or [""]


def frame(visible: list[str], caption: str) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 44], fill=(22, 27, 34))
    d.text((20, 12), "Research Brief Agent — live run (Ollama qwen3:1.7b, local VM)",
           font=FONT_SMALL, fill=ACCENT)
    y = 64
    for line in visible[-MAX_LINES:]:
        color = GREEN if "PASSED" in line or line.startswith("#") else FG
        d.text((20, y), line, font=FONT, fill=color)
        y += LINE_H
    d.rectangle([0, H - 40, W, H], fill=(22, 27, 34))
    d.text((20, H - 30), caption, font=FONT_SMALL, fill=(139, 148, 158))
    return img


def main() -> int:
    log_path, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    title = sys.argv[3] if len(sys.argv) > 3 else "Venus"
    entries = parse_log(log_path)
    if not entries:
        print("empty log", file=sys.stderr)
        return 1
    total_real = float(sys.argv[4]) if len(sys.argv) > 4 else entries[-1][0]

    # Build (duration_seconds, visible_lines) segments: each new line gets
    # a beat; real gaps are compressed to at most 1.2s.
    segments: list[tuple[float, list[str]]] = []
    visible: list[str] = [f"$ python demo/support/run_stream_brief.py {title!r}"]
    segments.append((1.6, list(visible)))
    prev_t = 0.0
    for t, text in entries:
        gap = min(max(t - prev_t, 0.0), 1.2)
        if gap > 0.25:
            segments.append((gap, list(visible)))
        visible.extend(wrap_lines(text))
        segments.append((0.55, list(visible)))
        prev_t = t
    segments.append((4.0, list(visible)))  # hold final brief on screen

    caption = (
        f"Real terminal capture of the actual run ({total_real:.0f}s); "
        "waiting time trimmed for the demo. Backend: local Ollama, not Cortensor Network."
    )
    fps = 10
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "image2pipe", "-framerate", str(fps),
         "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-r", "30", str(out_path)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert proc.stdin is not None
    for duration, lines in segments:
        img = frame(lines, caption)
        import io
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        data = buf.getvalue()
        for _ in range(max(1, round(duration * fps))):
            proc.stdin.write(data)
    proc.stdin.close()
    proc.wait()
    print(f"wrote {out_path} rc={proc.returncode}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())

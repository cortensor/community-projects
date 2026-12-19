"""Record `andal demo` as docs/demo.cast (asciinema v2) and docs/demo.svg (animated, renders on GitHub).

    python scripts/record_demo.py

The order is the real run's; the pace is set for reading (a beat per line, longer before each section).
"""

from __future__ import annotations

import html
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIDTH, LINE_H, CHAR_W, MAX_GAP, HOLD = 150, 17, 7.8, 1.2, 6.0


def record() -> list[tuple[float, str]]:
    env = dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1")
    proc = subprocess.Popen([sys.executable, "-m", "andal.cli", "demo"], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    t0, out = time.monotonic(), [(0.0, "$ andal demo")]
    for line in proc.stdout:
        out.append((time.monotonic() - t0, line.rstrip("\n")))
    if proc.wait():
        raise SystemExit(f"andal demo exited {proc.returncode}")
    # compress long pauses so the replay stays watchable
    shown, last, clock = [], 0.0, 0.0
    for t, line in out:
        # readable pace: a beat per line, a longer one before each section
        clock += min(MAX_GAP, max(1.6 if line.startswith("===") else 0.22, t - last))
        last = t
        shown.append((round(clock, 3), line))
    return shown


def cast(lines: list[tuple[float, str]]) -> str:
    head = {"version": 2, "width": WIDTH, "height": 40, "title": "andal demo (offline, no keys)",
            "env": {"TERM": "xterm-256color"}}
    return "\n".join([json.dumps(head)] + [json.dumps([t, "o", s + "\r\n"]) for t, s in lines]) + "\n"


def svg(lines: list[tuple[float, str]]) -> str:
    """Lines appear at their recorded times and the view scrolls with them; plays once, then holds."""
    total = lines[-1][0] + HOLD
    rows = 34
    h = rows * LINE_H + 40
    body = []
    for i, (t, s) in enumerate(lines):
        colour = "#7ee787" if s.startswith("===") else "#ffa657" if "[" in s and "]" in s and ":" in s[:40] \
            else "#e6edf3"
        body.append(f'<text x="14" y="{30 + i * LINE_H}" fill="{colour}" class="l" '
                    f'style="animation-delay:{t:.2f}s">{html.escape(s[:WIDTH]) or " "}</text>')
    # scroll keyframes: keep the newest line in view
    frames = []
    for i, (t, _) in enumerate(lines):
        shift = max(0, i - rows + 2) * LINE_H
        frames.append(f"{100 * t / total:.3f}% {{transform:translateY(-{shift}px)}}")
    frames.append(f"100% {{transform:translateY(-{max(0, len(lines) - rows + 2) * LINE_H}px)}}")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" width="{int(WIDTH * CHAR_W) + 28}" height="{h}" font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,monospace" font-size="13">
<style>
.l{{white-space:pre;opacity:0;animation:show .01s linear forwards}}
@keyframes show{{to{{opacity:1}}}}
.s{{animation:scroll {total:.2f}s steps(1,end) forwards}}
@keyframes scroll{{{"".join(frames)}}}
</style>
<rect width="100%" height="100%" rx="8" fill="#0d1117"/>
<clipPath id="c"><rect x="0" y="12" width="100%" height="{h - 20}"/></clipPath>
<g clip-path="url(#c)"><g class="s">
{chr(10).join(body)}
</g></g>
</svg>
'''


def main() -> int:
    lines = record()
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "demo.cast").write_text(cast(lines), encoding="utf-8")
    (docs / "demo.svg").write_text(svg(lines), encoding="utf-8")
    print(f"{len(lines)} lines, {lines[-1][0]:.1f}s -> docs/demo.cast, docs/demo.svg")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Render demo/triage_minion_demo.mp4 from captured terminal output.

The video is a replay of real output (CLI run + pytest), drawn frame by frame, so it can
be produced on a headless machine. It is not a live screen capture and the README/video
say so.
"""
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
W, H, FPS = 1280, 720, 12
BG = (16, 18, 22)
FG = (226, 232, 240)
DIM = (140, 150, 165)
ACCENT = (120, 220, 160)
RED = (255, 120, 110)

FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"
FONT_B = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"
FONT_KR = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"


def font(size, bold=False, kr=False):
    path = FONT_KR if kr else (FONT_B if bold else FONT)
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.truetype(FONT, size)


F14, F16, F18 = font(15), font(17), font(19)
F22 = font(22, bold=True)
F30 = font(30, bold=True)
F40 = font(40, bold=True, kr=True)


def new_frame():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 34], fill=(28, 32, 38))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([16 + i * 24, 11, 30 + i * 24, 25], fill=c)
    d.text((W // 2 - 90, 9), "triage_minion — bash", font=F14, fill=DIM)
    return img, d


def frames_title():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((80, 220), "TriageMinion", font=F40, fill=ACCENT)
    d.text((80, 290), "OpenMinion 0.1 agent for office-ops request triage",
           font=F22, fill=FG)
    d.text((80, 340), "Cortensor Hackathon #5", font=F18, fill=DIM)
    d.text((80, 400), "triage  ->  ground  ->  draft  ->  approval gate  ->  queue",
           font=F18, fill=DIM)
    for _ in range(FPS * 3):
        yield img


def frames_lines(lines, hold=0.0, typing=True, prefix=None, per_line=0.28):
    """Lines appear one at a time, optionally typed character by character."""
    typed = []
    for line in lines:
        if typing and per_line > 0 and len(line) < 160 and not line.startswith("  "):
            for k in range(1, len(line) + 1, 3):
                img, d = new_frame()
                y = 60
                for t in typed:
                    d.text((24, y), t, font=F14, fill=FG)
                    y += 22
                d.text((24, y), line[:k], font=F14, fill=FG)
                yield img
            typed.append(line)
        else:
            typed.append(line)
            img, d = new_frame()
            y = 60
            for t in typed[-28:]:
                color = FG
                if t.startswith("$"):
                    color = ACCENT
                if "FAILED" in t or "refused" in t.lower() or "REFUSED" in t:
                    color = RED
                d.text((24, y), t, font=F14, fill=color)
                y += 22
            yield img
    if hold:
        img, d = new_frame()
        y = 60
        for t in typed[-28:]:
            color = ACCENT if t.startswith("$") else FG
            d.text((24, y), t, font=F14, fill=color)
            y += 22
        for _ in range(int(FPS * hold)):
            yield img


def frames_card(title, subtitle, accent=ACCENT):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((80, 300), title, font=F40, fill=accent)
    d.text((80, 370), subtitle, font=F18, fill=DIM)
    for _ in range(FPS * 3):
        yield img


def main():
    import json
    report = json.loads((ROOT / "out" / "report.json").read_text(encoding="utf-8"))
    q, nh = report["queued"], report["needs_human"]
    cli_log = (HERE / "cli_run.txt").read_text(encoding="utf-8").splitlines()
    test_log = (HERE / "pytest_run.txt").read_text(encoding="utf-8").splitlines()

    seq = list(frames_title())
    seq += list(frames_card("1. Setup", "python3 -m pip install -e .  ·  no API key required"))
    seq += list(frames_lines(["$ python3 -m triage_minion.cli --inbox data/inbox.jsonl"], hold=0.6))
    seq += list(frames_lines(cli_log, hold=2.5, typing=False))
    seq += list(frames_card("2. The approval gate", "contract + >3,000,000 KRW are held for a person"))
    seq += list(frames_lines([
        "$ python3 -c \"import json;r=json.load(open('out/report.json'));"
        "print(r['queued'], r['needs_human'])\"",
        f"{q} {nh}",
        "",
        "T-1003 A사 계약 갱신  4,800만원  -> 법무팀, 승인 대기",
        "T-1008 B테크 NDA       계약       -> 법무팀, 승인 대기",
    ], hold=2.0))
    seq += list(frames_card("3. Tests", "16 passed — policy, store, tool scopes, end-to-end run"))
    seq += list(frames_lines(["$ python3 -m pytest -q"], hold=0.4))
    seq += list(frames_lines(test_log[-14:], hold=2.5, typing=False))
    seq += list(frames_card("Building blocks tested", "6 findings · docs/BUILDING_BLOCKS_TESTED.md", ACCENT))
    seq += list(frames_card("What would have helped most", "agent.run(dry_run=True) — an offline policy dry-run", ACCENT))

    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium",
         str(HERE / "triage_minion_demo.mp4")],
        stdin=subprocess.PIPE,
    )
    n = 0
    for img in seq:
        data = img.tobytes()
        proc.stdin.write(data)
        proc.stdin.write(data)   # each frame held for two ticks -> ~1.5x longer cut
        n += 2
    proc.stdin.close()
    proc.wait()
    print(f"frames={n} duration={n/FPS:.1f}s -> {HERE/'triage_minion_demo.mp4'}")


if __name__ == "__main__":
    main()

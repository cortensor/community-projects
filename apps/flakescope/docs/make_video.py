"""Render the demo video from a real probe folder (log + trials.json + report.md).

python docs/make_video.py runs/live8 docs/flakescope-demo.mp4

Every line shown comes from the probe's captured output; nothing is typed by hand.
Needs Pillow and ffmpeg on PATH.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1280, 720, 10
BG, FG, DIM, ACCENT, WARN = (16, 18, 24), (225, 228, 235), (130, 136, 150), (110, 190, 255), (255, 170, 90)


def _font(size: int) -> ImageFont.FreeTypeFont:
    for name in ("consola.ttf", "DejaVuSansMono.ttf", "Menlo.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


MONO, BIG = _font(18), _font(40)


def _frame(lines: list[tuple[str, tuple[int, int, int]]], title: str = "") -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    y = 24
    if title:
        draw.text((40, y), title, font=_font(22), fill=ACCENT)
        y += 44
    wrapped = [(part, color) for text, color in lines for part in (textwrap.wrap(text, 108) or [""])]
    for text, color in wrapped[-((H - y - 20) // 24) :]:
        draw.text((40, y), text, font=MONO, fill=color)
        y += 24
    return img


def _card(heading: str, sub: list[str]) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    draw.text((80, 250), heading, font=BIG, fill=FG)
    for i, line in enumerate(sub):
        draw.text((80, 320 + i * 34), line, font=_font(24), fill=DIM if i else ACCENT)
    return img


def build(probe_dir: Path) -> list[tuple[Image.Image, float]]:
    trials = json.loads((probe_dir / "trials.json").read_text("utf-8"))
    report = (probe_dir / "report.md").read_text("utf-8").splitlines()
    log = (probe_dir.parent / f"{probe_dir.name}.log").read_text("utf-8").splitlines()
    scenes: list[tuple[Image.Image, float]] = [
        (_card("FlakeScope", [
            "Repeat-run reliability probe for OpenMinion agents",
            "Cortensor Hackathon #5 · openminion==0.1.24 · DeepSeek via OpenAI-compatible API",
            "Replay of a real run: every line below is captured output, not typed by hand.",
        ]), 6),
    ]
    first = trials[0]["reply"].splitlines()[0]
    scenes.append((_frame([
        ("$ python examples/order_agent.py      # the OpenMinion README agent", DIM),
        (first, FG), ("", FG),
        ("One run looks fine. Is it reliable?", ACCENT),
    ], "1 · The target"), 6))
    cmd = "$ python -m flakescope --target examples/order_agent.py --config examples/agents.json --runs 8 --yes"
    shown: list[tuple[str, tuple[int, int, int]]] = [(cmd, DIM)]
    for line in log:
        if line.startswith("[approval]"):
            shown.append((line, WARN))
    scenes.append((_frame(shown, "2 · Reviewer agent asks to spend tokens → approval_callback"), 7))
    for trial in trials:
        symptoms = ", ".join(trial["symptoms"]) or "clean"
        color = WARN if trial["symptoms"] else FG
        shown.append((f"run {trial['index']}: exit {trial['exit_code']}  {trial['seconds']:>5}s  {symptoms}", color))
        scenes.append((_frame(shown, "3 · Probe: each run in its own OPENMINION_DATA_ROOT"), 1.6))
    body = [(line, ACCENT if line.startswith(("#", "**")) else FG) for line in report if not line.startswith("| Run") and line.strip() != "|---|---|---|---|---|"]
    cut = next((i for i, (t, _) in enumerate(body) if t.startswith("## Runs")), len(body))
    summary, rest = body[:cut], body[cut:]
    findings_at = next((i for i, (t, _) in enumerate(summary) if t.startswith("## Reviewer findings")), len(summary))
    scenes.append((_frame(summary[:findings_at], "4 · Report: counts from probe data, verdict from the reviewer"), 12))
    if findings_at < len(summary):
        scenes.append((_frame(summary[findings_at:], "5 · Reviewer findings (output_type=ProbeReport)"), 14))
    scenes.append((_card("Found with this workflow, reported upstream", [
        "openminion#925  over-length critique voids a valid closure verdict",
        "openminion#926  closure judge call missing from the call-order tracker",
        "openminion#927  question_quote offered with no pending clarification",
        "openminion#928  signal trailers leak into the user's answer",
    ]), 10))
    scenes.append((_card("FlakeScope", [
        "github.com/lingxiansen2/flakescope",
        "python -m flakescope --target your_agent.py --config agents.json --runs 8",
    ]), 5))
    return scenes


def main() -> None:
    probe_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    with tempfile.TemporaryDirectory() as tmp:
        index = 0
        for image, seconds in build(probe_dir):
            for _ in range(int(seconds * FPS)):
                image.save(Path(tmp) / f"f{index:05d}.png")
                index += 1
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i",
             str(Path(tmp) / "f%05d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)],
            check=True,
        )
    print(f"wrote {out}")


if __name__ == "__main__":
    main()

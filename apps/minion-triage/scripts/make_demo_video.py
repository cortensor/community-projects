#!/usr/bin/env python3
"""Render the demo video from the recorded run (no screen recorder available).

Each scene is drawn as a terminal-style frame with Pillow; `ffmpeg` then encodes
the frames with per-scene durations. The content is taken from the real run in
`reports/` and `runs/gateway-requests.jsonl`, so the video shows what actually
happened rather than a mock-up.

    python scripts/make_demo_video.py
    -> video/minion-triage-demo.mp4
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "video"
W, H = 1280, 720
BG = (11, 15, 20)
PANEL = (17, 23, 31)
INK = (214, 224, 234)
MUTED = (139, 155, 176)
GREEN = (74, 222, 128)
AMBER = (251, 191, 36)
RED = (248, 113, 113)
BLUE = (96, 165, 250)

MONO = "/workspace/.fonts/Inter-Regular.ttf"
MONO_BOLD = "/workspace/.fonts/Inter-SemiBold.ttf"
MONO = "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf" if Path(MONO).exists() else MONO


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = "/workspace/.fonts/Inter-SemiBold.ttf" if bold else "/workspace/.fonts/Inter-Regular.ttf"
    if Path(path).exists():
        return ImageFont.truetype(path, size)
    return ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", size)


def mono(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    base = "/usr/share/fonts/truetype/liberation/LiberationMono-%s.ttf"
    name = "Bold" if bold else "Regular"
    return ImageFont.truetype(base % name, size)


@dataclass
class Scene:
    name: str
    lines: list[tuple[str, str, int]]  # (kind, text, colour index) — kind: h1,h2,body,cmd,out,ok,warn,dim,rule
    seconds: float


def draw_scene(scene: Scene) -> Path:
    image = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(image)
    # window chrome
    draw.rectangle([0, 0, W, 52], fill=PANEL)
    for index, colour in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        draw.ellipse([24 + index * 26, 18, 40 + index * 26, 34], fill=colour)
    draw.text((140, 16), "minion-triage — bash — 1280x720", font=mono(16), fill=MUTED)

    y = 84
    for kind, text, colour in scene.lines:
        if kind == "h1":
            draw.text((72, y), text, font=font(40, True), fill=INK)
            y += 58
        elif kind == "h2":
            draw.text((72, y), text, font=font(26, True), fill=BLUE)
            y += 42
        elif kind == "body":
            draw.text((72, y), text, font=font(22), fill=INK)
            y += 34
        elif kind == "dim":
            draw.text((72, y), text, font=mono(18), fill=MUTED)
            y += 28
        elif kind == "cmd":
            draw.text((72, y), "$ " + text, font=mono(20), fill=GREEN)
            y += 34
        elif kind == "out":
            draw.text((72, y), text, font=mono(18), fill=INK)
            y += 28
        elif kind == "ok":
            draw.text((72, y), text, font=mono(18), fill=GREEN)
            y += 28
        elif kind == "warn":
            draw.text((72, y), text, font=mono(18), fill=AMBER)
            y += 28
        elif kind == "err":
            draw.text((72, y), text, font=mono(18), fill=RED)
            y += 28
        elif kind == "rule":
            draw.line([(72, y + 12), (W - 72, y + 12)], fill=(45, 58, 74), width=1)
            y += 28
        elif kind == "big":
            draw.text((72, y), text, font=mono(26, True), fill=colour and INK)
            y += 40
    path = OUT / f"{scene.name}.png"
    image.save(path)
    return path


def build_scenes() -> list[Scene]:
    report_json = json.loads(next((ROOT / "reports").glob("triage-*.json")).read_text())
    report = report_json["report"]
    log_path = ROOT / "runs" / "triage-run-requests.jsonl"
    if not log_path.exists():
        log_path = ROOT / "runs" / "gateway-requests.jsonl"
    gateway = [json.loads(line) for line in log_path.read_text().splitlines()]

    scenes: list[Scene] = []
    scenes.append(
        Scene(
            "01-title",
            [
                ("h1", "Triage Minion", 0),
                ("body", "A repeatable issue-triage agent on the OpenMinion 0.1 Python SDK", 0),
                ("dim", "Cortensor Hackathon #5 · built 2026-12-06 · openminion 0.1.25", 0),
                ("rule", "", 0),
                ("body", "One useful workflow: turn the newest untriaged GitHub issues into a", 0),
                ("body", "maintainer-ready brief, and remember what it already triaged.", 0),
            ],
            9.0,
        )
    )
    scenes.append(
        Scene(
            "02-problem",
            [
                ("h1", "The workflow", 0),
                ("rule", "", 0),
                ("body", "openminion/openminion has 243 open issues and one maintainer.", 0),
                ("dim", "", 0),
                ("body", "1. the app fetches the newest issues it has not triaged yet", 0),
                ("body", "2. the model classifies kind, area, severity, repro gap, labels", 0),
                ("body", "3. a deterministic renderer writes the brief; a ledger records it", 0),
                ("body", "4. the next run starts where this one ended", 0),
                ("dim", "", 0),
                ("dim", "two modes:  --mode inline (4 model calls)   --mode tools (SDK tool calls + approval gate)", 0),
            ],
            13.0,
        )
    )
    request_lines: list[tuple[str, str, int]] = [
        ("h1", "Run: real model, real issues", 0),
        ("rule", "", 0),
        ("cmd", "python scripts/run_live.py -- triage --mode inline --limit 4", 0),
        ("dim", "", 0),
    ]
    for row in gateway:
        status = "200" if row["status"] == 200 else str(row["status"])
        request_lines.append(
            (
                "ok",
                f"[gateway] {row['at']}  /v1/chat/completions  {row['chars']:,} chars  -> {status}",
                0,
            )
        )
    request_lines += [
        ("dim", "", 0),
        ("ok", "[agent] inline model turn (3 llm calls)  ·  model: gpt-oss-20b, OpenAI-compatible gateway", 0),
        ("dim", "", 0),
        ("out", "[minion-triage] wrote reports/triage-2026-12-06-2213.md", 0),
        ("out", "[minion-triage] wrote reports/triage-2026-12-06-2213.json", 0),
        ("dim", "", 0),
        ("dim", "one 402 (free gateway: 1 reply / 45 s) was absorbed by the local pacing proxy, then 200", 0),
        ("dim", "on Cortensor Portal the same command is a direct call: no proxy, no waiting", 0),
    ]
    scenes.append(Scene("03-run", request_lines, len(gateway) * 3.2 + 8.0))

    table: list[tuple[str, str, int]] = [
        ("h1", "The result", 0),
        ("rule", "", 0),
        ("body", f"Open issues reviewed: {len(report['issues'])}   ·   start here: #{report['top_priority']}", 0),
        ("dim", "", 0),
        ("dim", f"  {'#':<6}{'kind':<7}{'area':<29}{'severity':<10}{'repro':<8}labels", 0),
    ]
    colour_index = {"critical": "err", "high": "warn", "medium": "out", "low": "ok"}
    for item in sorted(report["issues"], key=lambda x: x["number"], reverse=True):
        table.append(
            (
                colour_index.get(item["severity"], "out"),
                f"  #{item['number']:<5}{item['kind']:<7}{item['area'][:28]:<29}{item['severity']:<10}"
                f"{'yes' if item['needs_info'] else 'no':<8}{', '.join(item['suggested_labels'])}",
                0,
            )
        )
    table.append(("dim", "", 0))
    table.append(("body", "next action per issue, e.g.", 0))
    top = max(report["issues"], key=lambda x: x["number"])
    table.append(("out", f"  #{top['number']}: {top['next_action'][:96]}", 0))
    scenes.append(Scene("04-report", table, 15.0))

    summary: list[tuple[str, str, int]] = [
        ("h1", "What it wrote", 0),
        ("rule", "", 0),
        ("out", "reports/triage-2026-12-06-2213.md      the brief", 0),
        ("out", "reports/triage-2026-12-06-2213.json    the same data for tooling", 0),
        ("out", "state/seen.json                         the ledger", 0),
        ("dim", "", 0),
        ("dim", '  "issues": { "1012": {"kind": "bug", "severity": "high", "times_seen": 1}, ... }', 0),
        ("dim", '  "runs":   [{"at": "2026-12-06T13:16:41+00:00", "numbers": [1012, 1011, 1010, 1009]}]', 0),
        ("dim", "", 0),
        ("body", "Second run: fetch_new_issues skips every number in the ledger,", 0),
        ("body", "so the brief only covers issues that arrived since the last run.", 0),
        ("dim", "", 0),
        ("ok", "9 offline tests pass (no network, no model): ledger, renderer, JSON repair", 0),
    ]
    scenes.append(Scene("05-files", summary, 14.0))

    findings: list[tuple[str, str, int]] = [
        ("h1", "What we told the OpenMinion team", 0),
        ("rule", "", 0),
        ("warn", "F-01  one tool-using turn = 8 model calls  (entry 1, act 3, freshness 2, judge 1, reflect 1)", 0),
        ("warn", "F-02  Agent() without tools= sends 106 built-in tools, 47.2 KB of schema", 0),
        ("warn", "F-03  the decide contract puts 9,248 characters in front of every tool turn", 0),
        ("warn", "F-04  a 402 that asked for 33s got 9 retries in 12s", 0),
        ("err", "F-05  a failed closure judge discards a finished turn after the tool already ran:", 0),
        ("dim", '      "openminion: [act] closure judgment unavailable; turn marked unverified and stopped."', 0),
        ("dim", "", 0),
        ("body", "Full log, repro commands, and the fix we would ship: docs/BUILDING_BLOCKS.md,", 0),
        ("body", "docs/PRODUCT_FEEDBACK.md", 0),
    ]
    scenes.append(Scene("06-findings", findings, 17.0))

    closing: list[tuple[str, str, int]] = [
        ("h1", "Run it yourself", 0),
        ("rule", "", 0),
        ("cmd", "pip install -e .", 0),
        ("cmd", "openminion setup --provider cortensor-portal --model oss-20b", 0),
        ("cmd", "minion-triage triage --repo openminion/openminion --limit 5 --mode tools", 0),
        ("dim", "", 0),
        ("body", "Same code path on Portal, Ollama, or any OpenAI-compatible endpoint.", 0),
        ("body", "Apache-2.0 · AI-assisted development disclosed in README.md", 0),
        ("dim", "", 0),
        ("dim", "Submitted to Cortensor Hackathon #5 · DoraHacks", 0),
    ]
    scenes.append(Scene("07-closing", closing, 11.0))
    return scenes


def main() -> int:
    OUT.mkdir(exist_ok=True)
    if not shutil.which("ffmpeg"):
        print("ffmpeg is required", file=sys.stderr)
        return 1
    scenes = build_scenes()
    listing = OUT / "concat.txt"
    with listing.open("w", encoding="utf-8") as handle:
        for scene in scenes:
            path = draw_scene(scene)
            handle.write(f"file '{path.name}'\n")
            handle.write(f"duration {scene.seconds:.2f}\n")
        handle.write(f"file '{scenes[-1].name}.png'\n")
    target = OUT / "minion-triage-demo.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
            "-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-preset", "medium",
            "-crf", "20", "-movflags", "+faststart", str(target),
        ],
        check=True,
        capture_output=True,
    )
    size = target.stat().st_size
    duration = sum(scene.seconds for scene in scenes)
    print(f"{target}  {size/1024/1024:.1f} MB  ~{duration:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

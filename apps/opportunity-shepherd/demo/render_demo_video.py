#!/usr/bin/env python3
"""Render a caption-style demo video from committed sample report artifacts.

Requires Pillow and ffmpeg. This is optional demo tooling; the agent itself only
requires the packages in requirements.txt.
"""
from __future__ import annotations

import json
import os
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "video_frames"
VIDEO = ROOT / "opportunity-shepherd-demo.mp4"
W, H = 1280, 720
BG = "#0b1020"
FG = "#dbe7ff"
MUTED = "#94a3b8"
CYAN = "#67e8f9"
GREEN = "#86efac"
YELLOW = "#fde68a"
RED = "#fca5a5"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/cour.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]
    if bold:
        candidates.insert(0, "C:/Windows/Fonts/consolab.ttf")
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def read_json(name: str) -> dict:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def short(value: object, limit: int = 170) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def wrap_lines(lines: list[str], width: int = 82) -> list[str]:
    output: list[str] = []
    for line in lines:
        if not line:
            output.append("")
        else:
            output.extend(textwrap.wrap(line, width=width, replace_whitespace=False) or [""])
    return output


def slide(path: Path, title: str, lines: list[str], footer: str, accent: str = CYAN) -> None:
    im = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(im)
    title_font = font(42, True)
    body_font = font(27)
    small_font = font(21)
    draw.rectangle((0, 0, W, 8), fill=accent)
    draw.text((54, 42), title, font=title_font, fill=accent)
    y = 116
    for line in wrap_lines(lines):
        if y > H - 82:
            draw.text((70, y), "...", font=body_font, fill=MUTED)
            break
        color = FG
        if line.startswith(("+", "OK", "PASS", "true", "approved")):
            color = GREEN
        elif line.startswith(("!", "closure", "rough", "fallback")):
            color = RED
        elif line.startswith(("-", ">", "$")):
            color = YELLOW
        draw.text((70, y), line, font=body_font, fill=color)
        y += 36 if line else 22
    draw.text((54, H - 45), footer, font=small_font, fill=MUTED)
    im.save(path)


def main() -> None:
    report1 = read_json("sample-report-run-1.json")
    report2 = read_json("sample-report-run-2.json")
    queue_lines = [
        json.loads(line)
        for line in (ROOT / "sample-action-queue.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    OUT.mkdir(exist_ok=True)
    frames: list[tuple[Path, float]] = []

    def add(title: str, lines: list[str], footer: str, duration: float = 9.0, accent: str = CYAN) -> None:
        path = OUT / f"slide{len(frames) + 1:02d}.png"
        slide(path, title, lines, footer, accent)
        frames.append((path, duration))

    add(
        "Opportunity Shepherd",
        [
            "Persistent bounty / freelance / microtask watchlist triage",
            "Cortensor Hackathon #5 - OpenMinion 0.1.25",
            "",
            "A small working agent whose value appears across process restarts:",
            "remember the last scan, prove what changed, and queue the next action",
            "only after operator approval.",
        ],
        "openminion==0.1.25 | Python 3.12 | Ollama qwen2.5:7b | MIT",
        10.0,
    )
    add(
        "OpenMinion SDK workflow",
        [
            "1. Evidence actor: forced read-only @tool calls load + diff the feed",
            "2. Continuity analyst: resumes the persisted session thread",
            "3. Action actor: forced queue_human_action write behind approval_callback",
            "4. Formatter: Agent(output_type=ShepherdReport) typed JSON validation",
            "",
            "One application-owned APIRuntime is shared by all four agent turns.",
            "Application code recomputes the deterministic diff and reattaches arrays.",
        ],
        "Blocks: APIRuntime, Agent, session/thread memory, @tool, forced_tools, approvals, typed output",
    )
    add(
        "Verification before the demo",
        [
            "$ PYTHONPATH=src pytest -q",
            "OK 4 passed - diff behavior and snake/camel-case report schema validation",
            "",
            "$ openminion doctor --check-turn",
            "OK development environment previously reported ok=23 warn=3 fail=0",
            "",
            "Then two separate Python processes run scan 1 and scan 2",
            "with the same logical session and a persisted thread id.",
        ],
        "The demo is model-backed; no canned agent answer is substituted.",
    )
    add(
        "Run 1 - baseline scan",
        [
            f"new_items: {len(report1['new_items'])} | changed_items: {len(report1['changed_items'])}",
            f"top_opportunity_id: {report1['top_opportunity_id']}",
            f"thread_continued: {report1['thread_continued']}",
            f"approved_actions_written: {report1['approved_actions_written']}",
            f"formatter_fallback: {report1.get('formatter_fallback')}",
            "",
            "memory: " + short(report1["memory_recall"], 220),
        ],
        "The first process creates the snapshot and continuity thread.",
        10.0,
        GREEN,
    )
    add(
        "Run 2 - memory resumes",
        [
            f"thread_continued: {report2['thread_continued']} | thread_id: {report2['thread_id']}",
            "new item: " + short(report2["new_items"][0]["summary"], 150),
            "changed item: " + short(report2["changed_items"][0]["summary"], 150),
            f"approved_actions_written: {report2['approved_actions_written']}",
            f"formatter_fallback: {report2.get('formatter_fallback')}",
            "",
            "memory: " + short(report2["memory_recall"], 220),
        ],
        "The second process recalls the first scan and reports the deterministic delta.",
        11.0,
        GREEN,
    )
    add(
        "Approval-gated action receipts",
        [
            "queue_human_action is a write tool. The callback approves it in the demo;",
            "without --auto-approve the operator receives an interactive prompt.",
            "",
            "receipt 1: " + short(queue_lines[0]["action_draft"], 170),
            "receipt 2: " + short(queue_lines[-1]["action_draft"], 170),
            "",
            "The app verifies the JSONL receipt instead of trusting the act-lane narrative.",
        ],
        "Local side-effect evidence: demo/sample-action-queue.jsonl",
        10.0,
        YELLOW,
    )
    add(
        "What broke / what we learned",
        [
            "! OpenMinion closure judge issue #1119 can invalidate act-lane final text",
            "  after a tool side effect has already executed.",
            "! Same session_id is not enough across processes; explicit thread_id is required",
            "  in practice (related upstream issue #941).",
            "! Small local models need exact JSON key examples for output_type reliability.",
            "",
            "Design response: deterministic diff + compact memory input + queue receipts.",
        ],
        "Details: BUILDING_BLOCKS_TESTED.md and WHAT_WE_LEARNED.md",
        11.0,
        RED,
    )
    add(
        "Result",
        [
            "A repeatable persistent-memory workflow, not a one-shot prompt demo.",
            "",
            "- read-only evidence tools execute through OpenMinion",
            "- durable thread recall survives separate CLI processes",
            "- human approval gates local writes",
            "- typed ShepherdReport output is validated",
            "- upstream alpha failure modes are documented with actionable feedback",
        ],
        "apps/opportunity-shepherd | @magnesium037-dev | MIT",
        19.0,
    )

    concat = OUT / "concat.txt"
    with concat.open("w", encoding="utf-8") as handle:
        for path, duration in frames:
            handle.write(f"file '{path.name}'\n")
            handle.write(f"duration {duration}\n")
        handle.write(f"file '{frames[-1][0].name}'\n")
    ffmpeg = os.environ.get("FFMPEG", "ffmpeg")
    audio = os.environ.get("DEMO_AUDIO", "")
    command = [
        ffmpeg,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat),
    ]
    if audio:
        command.extend(["-i", audio])
    command.extend(
        [
            "-vf",
            "format=yuv420p",
            "-c:v",
            "libx264",
        ]
    )
    if audio:
        command.extend(["-c:a", "aac", "-b:a", "128k", "-shortest"])
    command.extend(
        [
            "-movflags",
            "+faststart",
            str(VIDEO),
        ]
    )
    subprocess.run(command, check=True, cwd=OUT)
    print(VIDEO)


if __name__ == "__main__":
    main()

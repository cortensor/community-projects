"""Render the recorded VerdictGate demonstration from its saved logs and archive."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from textwrap import wrap

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
FRAMES = ROOT / ".local" / "video"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
SIZE = (1600, 900)
BG, PANEL, EDGE = "#0d161e", "#111f29", "#29404c"
TEXT, MUTED, PALE = "#eef4f7", "#a9bdc9", "#d3e1e8"
MINT, AMBER, SKY = "#92e5bf", "#ffc478", "#a0c9f4"


@dataclass(frozen=True)
class Scene:
    duration: int
    source: str
    title: str
    lead: str
    panel_title: str
    lines: list[str]
    footer: str
    accent: str = MINT
    console_size: int = 22


def font(name: str, size: int):
    return ImageFont.truetype(str(FONT_DIR / f"DejaVu{name}.ttf"), size)


def read_lines(name: str) -> list[str]:
    return (EVIDENCE / name).read_text(encoding="utf-8").splitlines()


def with_prefix(lines: list[str], *starts: str) -> list[str]:
    return [line for line in lines if line.startswith(starts)]


def scenes() -> list[Scene]:
    public_agent = read_lines("model-agent-fixture-match.txt")
    live = read_lines("model-live.txt")
    hold = read_lines("model-agent-fixture-price-mismatch.txt")
    tests = read_lines("unit-tests-facade.txt")
    replay = read_lines("replay-facade.txt")
    fixture = json.loads((EVIDENCE / "runs/model-agent-fixture-match.json").read_text())["payload"]
    assert fixture["execution"]["sdk_interface"] == "Agent"
    assert fixture["execution"]["sdk_run_state"] == "completed" and fixture["record"]["outcome"] == "clear"
    archive = json.loads((EVIDENCE / "runs/model-live.json").read_text())
    run = archive["payload"]
    record = run["record"]
    assert run["execution"]["state"] == "completed" and run["inputs"]["source"] == "live"
    assert record["outcome"] == "clear"
    mismatch = json.loads((EVIDENCE / "runs/model-agent-fixture-price-mismatch.json").read_text())["payload"]
    assert mismatch["execution"]["sdk_interface"] == "Agent"
    assert mismatch["execution"]["sdk_run_state"] == "completed" and mismatch["record"]["reason"] == "terms_mismatch"
    duration = run["duration_ms"] / 1000
    expected = record["catalog"]
    observed = record["challenge"]
    quote_rows = [
        f"  {'Field':<17}{'Catalog':<45}HTTP 402",
        f"  {'Atomic USDC':<17}{expected['amount_atomic']:<45}{observed['amount_atomic']}",
        f"  {'Chain':<17}{expected['network']:<45}{observed['network']}",
        f"  {'Asset':<17}{expected['asset']:<45}{observed['asset']}",
        f"  {'Recipient':<17}{expected['pay_to']:<45}{observed['pay_to']}",
        f"  {'Scheme':<17}{expected['scheme']:<45}{observed['scheme']}",
        "",
        f"  Budget {record['budget_atomic']} atomic USDC  |  {record['outcome'].upper()}  |  Payment sent: false",
    ]
    count_line = next(line for line in tests if re.fullmatch(r"Ran \d+ tests? in .*", line))
    agent_replay_index = next(
        i for i, line in enumerate(replay) if line.startswith("REPLAY VERIFIED  |  fixture/match")
    )
    return [
        Scene(9, "CORTENSOR HACKATHON #5", "VerdictGate",
              "Check the price of an x402 verdict before committing to a payment.",
              "Public Agent fixture · December 17, 2026 UTC",
              with_prefix(public_agent, "VerdictGate", "Target ", "Provider "),
              "Demo uses recorded command output and verified archives. Edited for length."),
        Scene(18, "PUBLIC OPENMINION PYTHON API", "Complete the Agent workflow",
              "Local Qwen executes the precheck and records CLEAR using the OpenMinion Agent.",
              "Terminal · real model inference with fixture HTTP observations",
              with_prefix(public_agent, "  check_", "  fetch_", "  probe_", "  record_",
                          "Model judgment", "SDK run", "Verified by read-back"),
              f"Four native tool results and a completed SDK run in {fixture['duration_ms'] / 1000:.2f}s.",
              console_size=21),
        Scene(12, "EARLIER LIVE VERDICT API · LLMCTL", "Start an unpaid precheck",
              "The archived live session checks the public target Monad.",
              "Terminal · recorded command and output",
              with_prefix(live, "$ ", "VerdictGate", "Target ", "Provider ", "  check_", "  fetch_"),
              "The next step is the single unpaid quote probe."),
        Scene(15, "EARLIER LIVE VERDICT API · LLMCTL", "Model calls the quote tool",
              "The unpaid POST returns HTTP 402. The model files its one-field judgment.",
              "Terminal · same live run",
              with_prefix(live, "  check_", "  fetch_", "  probe_", "  record_", "Gate ",
                          "402 quote", "Model judgment", "Payment sent"),
              f"The live run finished in {duration:.2f}s on four CPU cores."),
        Scene(17, "VERIFIED LIVE RECORD", "Check both receipts",
              "The gate checks the budget before requesting and comparing the 402 quote.",
              "Typed archive · fields shown from the live run",
              quote_rows,
              "CLEAR means the quote passed precheck. The record contains zero payment activity.",
              console_size=21),
        Scene(13, "PUBLIC AGENT · MISMATCH FIXTURE", "Change the quote amount",
              "A repeatable fixture returns the same catalog and a more expensive 402 quote.",
              "Terminal · recorded command and output",
              with_prefix(hold, "$ ", "VerdictGate", "Target ", "Provider ", "  check_", "  fetch_"),
              "Qwen inference is real. The fixture supplies the HTTP observations.", AMBER),
        Scene(17, "PUBLIC AGENT · MISMATCH FIXTURE", "Reject the price mismatch",
              "HTTP 402 arrived successfully. Its amount still has to match the catalog.",
              "Terminal · same mismatch run",
              with_prefix(hold, "  probe_", "  record_", "Gate ", "Catalog quote", "402 quote",
                          "Model judgment", "SDK run ", "Exit "),
              "The gate accepted HOLD and rejected a later CLEAR from the same model.", AMBER,
              console_size=21),
        Scene(15, "OFFLINE VERIFICATION", "Replay the public Agent result",
              "Recompute the gate from the archived HTTP observations and check its SHA-256.",
              "Terminal · recorded offline replay",
              replay[agent_replay_index - 1:agent_replay_index + 3],
              "The archive also carries the completed Agent session and native tool result IDs.", SKY),
        Scene(10, "PUBLIC REPO MATERIALS", "Run the checks yourself",
              "The README covers setup, the fixture workflow, and archive replay.",
              "Terminal · clean Python 3.13 environment",
              with_prefix(tests, "$ .venv-facade-check/bin/python -m unittest ", "Ran ", "OK", "Exit "),
              f"{count_line.split(' in ')[0]}. See the SDK workflow and findings in the repository.", SKY),
    ]


def draw_scene(scene: Scene, path: Path) -> None:
    canvas = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(canvas)
    draw.line((72, 58, 1528, 58), fill=EDGE, width=2)
    draw.text((74, 80), scene.source, font=font("Sans-Bold", 22), fill=scene.accent)
    draw.text((69, 118), scene.title, font=font("Sans-Bold", 62), fill=TEXT)
    draw.text((74, 200), scene.lead, font=font("Sans", 28), fill=PALE)
    draw.rounded_rectangle((72, 273, 1528, 762), radius=15, fill=PANEL, outline=EDGE, width=2)
    draw.text((108, 298), scene.panel_title, font=font("Sans-Bold", 24), fill=scene.accent)
    draw.line((105, 343, 1497, 343), fill=EDGE, width=2)
    console = font("SansMono", scene.console_size)
    max_chars = int(1380 // console.getlength("x"))
    y = 363
    for line in scene.lines:
        color = TEXT
        if line.startswith("$ "):
            color = SKY
        elif "HOLD" in line or "terms_mismatch" in line:
            color = AMBER
        elif "CLEAR" in line or "VERIFIED" in line or line == "OK":
            color = MINT
        screen_lines = (
            [line] if len(line) <= max_chars else
            wrap(line, width=max_chars, subsequent_indent="    ", break_on_hyphens=False)
        )
        for screen_line in screen_lines:
            if y > 718 or console.getlength(screen_line) > 1380:
                raise ValueError(f"Log exceeds console viewport in {scene.title}: {screen_line}")
            draw.text((109, y), screen_line, font=console, fill=color)
            y += 38
    draw.text((74, 813), scene.footer, font=font("Sans", 23), fill=MUTED)
    canvas.save(path)


def main() -> None:
    FRAMES.mkdir(parents=True, exist_ok=True)
    clips = scenes()
    with TemporaryDirectory(prefix="render-", dir=FRAMES) as directory:
        work = Path(directory)
        stream = ["ffconcat version 1.0"]
        for index, scene in enumerate(clips):
            frame = f"frame-{index:02}.png"
            draw_scene(scene, work / frame)
            stream.extend([f"file '{frame}'", f"duration {scene.duration}"])
        stream.append(f"file 'frame-{len(clips) - 1:02}.png'")
        (work / "timeline.ffconcat").write_text("\n".join(stream) + "\n", encoding="utf-8")
        rendered = work / "verdictgate.mp4"
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
            "-i", "timeline.ffconcat", "-t", str(sum(scene.duration for scene in clips)),
            "-vf", "fps=24,format=yuv420p", "-c:v", "libx264", "-threads", "4",
            "-preset", "veryfast", "-crf", "18", "-movflags", "+faststart", str(rendered),
        ], cwd=work, check=True)
        rendered.replace(ROOT / "demo" / "verdictgate.mp4")


if __name__ == "__main__":
    main()

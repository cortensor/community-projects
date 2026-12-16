"""Narrated, subtitled, real-time 1920x1080 Demo Recorder for Cortensor Hackathon #5."""

from __future__ import annotations

import asyncio
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from playwright.sync_api import sync_playwright

from web import TriageHandler

NARRATION_SCRIPT = (
    "Would you spend hours solving a GitHub bounty, only to discover that a dozen other developers and bots are already working on it? "
    "Meet the Cortensor Bounty and PR Triage Agent, built with the OpenMinion zero-point-one Python SDK for Cortensor Hackathon Five. "
    "First, we run our local pytest suite—three unit tests pass immediately with zero GPU required. "
    "Next, let's triage a real open bounty: markdown-oxide issue two seventy-four. "
    "Our read-only GitHub tool fetches live metadata and detects twenty-seven comments with sixteen active competition signals, including attempt and claim submissions. "
    "OpenMinion boots its local SQLite memory and runs a live model turn. "
    "While inference runs, let's execute our live SDK bug reproduction script. "
    "While building this agent on OpenMinion zero-point-one-point-twenty-seven, we discovered two actionable SDK findings. "
    "First, setting the model name under agents-dot-default is silently ignored and falls back to gpt-four-point-one-mini; placing it under providers-dot-openai fixes it. "
    "Second, APIRuntime-dot-from-config requires keyword-only arguments and uses run-turn rather than an async context manager. "
    "Back on the live triage panel, our real model response completes—explicitly labeled Verdict Source: LLM Parsed JSON, with the raw model output and validated Pydantic report visible on screen. "
    "Because sixteen competition signals exceed our threshold, the agent returns SKIP and advises routing contributors to an uncontested issue. "
    "Now let's test a second real open issue in the exact same repository: markdown-oxide issue five forty-one. "
    "It has zero competition signals, so the live OpenMinion agent returns Verdict GO, confirming it is safe for a builder to claim immediately. "
    "A small, reproducible agent, verified real model inference, inspectable decisions, and practical SDK feedback to improve OpenMinion for the Cortensor ecosystem."
)


async def generate_narration(mp3_path: Path, srt_path: Path) -> None:
    """Generate crisp English neural voiceover + synchronized SRT subtitles."""
    communicate = edge_tts.Communicate(NARRATION_SCRIPT, voice="en-US-AndrewNeural", rate="+3%")
    submaker = edge_tts.SubMaker()
    with open(mp3_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                submaker.feed(chunk)
    srt_path.write_text(submaker.get_srt(), encoding="utf-8")


def smooth_scroll(page, target_y: int, steps: int = 18, step_ms: int = 35) -> None:
    current_y = page.evaluate("window.scrollY")
    for i in range(1, steps + 1):
        y = int(current_y + (target_y - current_y) * (i / steps))
        page.evaluate(f"window.scrollTo(0, {y})")
        page.wait_for_timeout(step_ms)


def main() -> None:
    out_dir = Path("demo_video")
    out_dir.mkdir(exist_ok=True)
    for old in out_dir.glob("*.webm"):
        old.unlink()

    mp3_path = out_dir / "narration.mp3"
    srt_path = out_dir / "narration.srt"
    print("Generating English AI voiceover + subtitles...")
    asyncio.run(generate_narration(mp3_path, srt_path))

    server = ThreadingHTTPServer(("127.0.0.1", 0), TriageHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.5)

    raw_webm: Path | None = None
    t_start = time.perf_counter()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-proxy-server"])
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(out_dir),
                record_video_size={"width": 1920, "height": 1080},
            )
            page = context.new_page()
            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
            page.wait_for_selector("#testBtn", timeout=15000)

            # 0:00 - 0:08: Intro
            page.wait_for_timeout(6000)

            # 0:08 - 0:15: Run live pytest suite
            page.click("#testBtn")
            page.wait_for_selector("#pytestPanel:not(.hidden)", timeout=30000)
            page.wait_for_timeout(4500)

            # 0:15 - 0:22: Run Case 1 (markdown-oxide #274 -> SKIP)
            page.click("#presetContested")
            page.wait_for_timeout(600)
            page.click("#runBtn")
            page.wait_for_timeout(7000)

            # 0:22 - 0:44: While Case 1 runs live, scroll down and run live SDK bug repro!
            smooth_scroll(page, 620, steps=20, step_ms=35)
            page.wait_for_timeout(1500)
            page.click("#reproBtn")
            page.wait_for_timeout(14000)

            # 0:44 - 0:48: Scroll back up for Case 1 completion (SKIP + LLM Parsed JSON + 16 signals)
            smooth_scroll(page, 0, steps=20, step_ms=35)
            page.wait_for_selector("#resultPanel:not(.hidden)", timeout=180000)
            page.wait_for_timeout(6000)
            smooth_scroll(page, 340, steps=18, step_ms=35)
            page.wait_for_timeout(6500)

            # Case 2: markdown-oxide #541 (Uncontested -> GO!)
            smooth_scroll(page, 0, steps=18, step_ms=35)
            page.click("#presetGo")
            page.wait_for_timeout(800)
            page.click("#runBtn")
            page.wait_for_selector("#resultPanel:not(.hidden)", timeout=180000)
            page.wait_for_timeout(8000)

            raw_webm = Path(page.video.path())
            context.close()
            browser.close()
    finally:
        server.shutdown()

    if not raw_webm or not raw_webm.exists():
        raise RuntimeError("Playwright failed to save raw video.")

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    out_mp4 = out_dir / "cortensor-bounty-triage-narrated-1080p.mp4"
    if out_mp4.exists():
        out_mp4.unlink()

    # Burn sleek, compact English subtitles at the bottom edge + mux English narration without cutting video
    srt_escaped = str(srt_path.resolve()).replace("\\", "/").replace(":", "\\:")
    vf = (
        f"subtitles='{srt_escaped}':force_style="
        "'FontName=Segoe UI,FontSize=11,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,BackColour=&H99000000,BorderStyle=4,Outline=1,MarginV=10'"
    )

    cmd = [
        ffmpeg,
        "-y",
        "-i", str(raw_webm),
        "-i", str(mp3_path),
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "16",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    raw_webm.unlink(missing_ok=True)
    total_dur = round(time.perf_counter() - t_start, 1)
    print(f"NARRATED_1080P_MP4_SAVED: {out_mp4.resolve()} ({out_mp4.stat().st_size} bytes, recorded ~{total_dur}s)")


if __name__ == "__main__":
    main()
